"""Fills the ACTIVE cycle with Earning-index demo data for every cosmonaut, through the same rules the app uses (starapp/earning_index.py):

  RI  - the BU Head's target + a monthly value for months 1..N of each person with a Revenue Index (B2-B6);
  QI  - one submission per period (a few periods left empty = null), rated 1-10 by the reporting manager (the newest ones left unrated);
  PI  - a timesheet for most working days of the cycle so far, and the manager's one rating (the last month of the cycle).

The cycle's dates are in the future of "today" in the demo database, so the script works as if today were SIM_TODAY (default: 10 days before the cycle's end,
inside the PI rating window). Deterministic (fixed random seed); safe to run again (it replaces what it wrote).
    python scripts/seed_earning_demo.py [YYYY-MM-DD] [--ri-values]    (--ri-values also fills the six monthly RI blocks; by default only the targets are set)
Stop the running app first when you write into data/starapp.db (WAL), then commit the DB if the owner wants the data shared.
"""
import datetime as dt
import os
import random
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)

from starapp import earning_index as ei            # noqa: E402
from starapp.storage import store                  # noqa: E402

NOTES = ["Delivered the sprint scope and demoed it to the client", "Closed the open defects and wrote the regression tests", "Documented the data pipeline and handed it over",
         "Automated the weekly report; saved about 3 hours a week", "Reviewed two pull requests and fixed the review comments", "Shipped the dashboard changes after QA sign-off",
         "Ran the knowledge-transfer session for the new joiners", "Reduced the batch job time from 40 to 25 minutes"]
WORK = [("Development", ["Feature work", "Bug fixing", "Code review", "Unit tests"]), ("POC", ["LLM prototype", "Evaluating a new library"]), ("Meeting", ["Stand-up and planning", "Client call", "Design review"]),
        ("Upskilling", ["Course module", "Reading the docs"]), ("Idle", ["Waiting for access / builds"])]


WITH_RI_VALUES = "--ri-values" in sys.argv


def main(sim_today: str = "") -> None:
    conn = store.db.conn
    cid = store.get_active_cycle_id()
    cyc = store.get_cycle(cid)
    start, end = ei._d(cyc.start_date), ei._d(cyc.end_date)
    today = dt.date.fromisoformat(sim_today) if sim_today else end - dt.timedelta(days=10)
    t = ei.effective_today(start, end, today)
    rnd = random.Random(2027)
    people = [u for u in store.get_all_cosmonauts() if getattr(u, "band", "") in ei.INDEX_WEIGHTS]
    print(f"cycle {cyc.name} ({start} .. {end}), simulated today {t}, {len(people)} people")
    # start clean for this cycle
    for tbl in ("ri_targets", "ri_values", "qi_submissions", "pi_ratings", "pi_month_ratings"):
        conn.execute(f"DELETE FROM {tbl} WHERE cycle_id = ?", (cid,))
    conn.execute("DELETE FROM timesheet_entries WHERE work_date BETWEEN ? AND ?", (start.isoformat(), end.isoformat()))
    conn.commit()
    periods = ei.qi_periods(start, end)
    months = ei.cycle_months(start, end)
    n_ri = n_qi = n_pi = n_days = 0
    for u in sorted(people, key=lambda x: x.id):
        w = ei.weights(u.band)
        quality = rnd.uniform(0.55, 0.98)                           # how good this person is, so the ratings of one person are alike
        head = ei.bu_head_of(conn, u.id)
        mgr = store.resolve_goal_manager(u.id) or "guardian_1"
        if w["RI"] and head:
            target = round(rnd.choice([1.5, 1.6, 1.7, 1.8, 1.9, 2.0]), 2)
            ei.set_ri_target(conn, cid, u.id, target, head)
            for m in (months if WITH_RI_VALUES else []):          # the monthly RI comes from the BU Head's Calculate window: not pre-filled unless --ri-values
                if m["start"] <= t:
                    ei.set_ri_value(conn, cid, u.id, m["no"], round(min(ei.RI_MAX, max(ei.RI_MIN, target * rnd.uniform(0.7, 1.1) * quality + 0.25)), 2), head, start, end, t)
            n_ri += 1
        if w["QI"]:
            for p in periods:
                if p["opens"] > t or rnd.random() < 0.1:            # not started yet / left out: null
                    continue
                sid = ei.qi_submit(conn, cid, u.id, p["no"], rnd.choice(NOTES), "", "", start, end, t)
                if rnd.random() < 0.2:
                    ei.qi_submit(conn, cid, u.id, p["no"], rnd.choice(NOTES) + " (attached the report)", f"report-{p['no']}.txt",
                                 "data:text/plain;base64,UXVhbGl0eSByZXBvcnQ=", start, end, t)
                late = rnd.random() < 0.15
                day = p["end"] + dt.timedelta(days=rnd.randint(1, 5)) if late else p["start"] + dt.timedelta(days=rnd.randint(0, max(0, (p["end"] - p["start"]).days)))
                conn.execute("UPDATE qi_submissions SET submitted_at = ?, is_late = ? WHERE id = ?", (day.isoformat() + "T10:00:00+00:00", 1 if late else 0, sid))
                if p["end"] < t - dt.timedelta(days=10):            # the newest ones still wait for the manager
                    ei.qi_rate(conn, sid, max(1, min(10, round(quality * 10 + rnd.uniform(-1.6, 1.4)))), mgr, "")
            n_qi += 1
        if w["PI"]:
            d = start
            while d <= t:
                if d.weekday() < 5 and rnd.random() < 0.88:
                    rows, left = [], 8 * 60
                    for cat, notes in rnd.sample(WORK, rnd.randint(2, 3)):
                        mins = min(left, rnd.choice([60, 90, 120, 180, 240, 300]))
                        left -= mins
                        if mins > 0:
                            rows.append({"category": cat, "hours": mins // 60, "minutes": mins % 60, "note": rnd.choice(notes)})
                    if rows:
                        ei.pi_save_day(conn, cid, u.id, d, rows, start, end, t, force=True)
                        n_days += 1
                d += dt.timedelta(days=1)
            for m in months:                                           # the manager's rating of every month that has started
                if m["start"] <= t:
                    ei.pi_rate_month(conn, cid, u.id, m["no"], max(1, min(10, round(quality * 10 + rnd.uniform(-1.4, 1.2)))), mgr)
            if any(m["start"] <= t for m in months):
                n_pi += 1
    store.mark_dirty()
    print(f"RI for {n_ri} people, QI for {n_qi}, PI ratings {n_pi}, timesheet days {n_days}")
    for uid in ("m_b2_4", "m_b4_1", "m_b1_2"):                     # the owner's four BU1 people (+ one B1)
        u = store.get_user_by_id(uid)
        bd = ei.earning_breakdown(conn, u.band, cid, uid, start, end, t)
        print(f"  {u.name} ({u.band}): " + ", ".join(f"{i['key']} {i['pts']:.1f}/{i['weight']}" for i in bd["items"]) + f" = {bd['pts']:.1f}/{bd['weight']} ({bd['pct']}%)")


if __name__ == "__main__":
    main(next((a for a in sys.argv[1:] if not a.startswith("--")), ""))
