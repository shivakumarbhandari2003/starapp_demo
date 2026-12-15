"""Fills the Productivity Index timesheets of every cosmonaut with natural-looking synthetic data, from the first day of the active cycle up to a simulated "today".

  python scripts/seed_timesheets_demo.py [--end YYYY-MM-DD] [--db path/to/starapp.db] [--dry-run]
  python scripts/seed_timesheets_demo.py --complete 2027-05-01:2027-05-24 [--db ...]    (adds ONLY the missing working days of that range, deletes nothing)

* who:    the 36 cosmonauts of the BU map (everybody with a Productivity Index), each with an own work mix and an own habit of filling the sheet;
* when:   every working day (Mon-Fri) of the cycle up to --end (default 2027-07-14); an occasional Saturday; a few days are simply not filled (more on Fridays, now and then two
          in a row, and many people have not yet filled "today");
* what:   2-4 rows a day - work type (Development / POC / Meeting / Upskilling / Idle), hours in 0.25 / 0.5 steps (a normal day is about 8 h) and a note that fits the work;
* rules:  every day goes through `earning_index.pi_save_day`, so the real rules apply (no future day, max 24 h, the five work types);
* safe:   it DELETES the timesheet rows of these people for the cycle first, so run it only on demo data - real entries of the reporting managers' people would be replaced.
          It only touches `timesheet_entries` (no ratings, no Quality Index, no Revenue Index). Deterministic (fixed random seed).
The cycle is in the future of the machine's date: to see the data in the running app start the server with STARAPP_FAKE_TODAY=<the --end date>."""
import argparse
import datetime as dt
import os
import random
import sqlite3
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)

from starapp import earning_index as ei            # noqa: E402

CATS = list(ei.TS_CATEGORIES)                       # Development, POC, Meeting, Upskilling, Idle
# work-mix archetypes (weights of Development, POC, Meeting, Upskilling, Idle)
ARCHETYPES = {
    "builder": (0.60, 0.08, 0.12, 0.13, 0.07),
    "researcher": (0.28, 0.42, 0.10, 0.16, 0.04),
    "collaborator": (0.32, 0.08, 0.38, 0.14, 0.08),
    "learner": (0.33, 0.14, 0.12, 0.35, 0.06),
    "balanced": (0.40, 0.20, 0.20, 0.15, 0.05),
    "firefighter": (0.42, 0.05, 0.25, 0.08, 0.20),
}
NOTES = {
    "Development": ["Feature work on the revenue calculator", "Bug fixes from the last release", "Code review for the team", "Unit and integration tests", "API changes for the timesheet module",
                    "Refactoring the data access layer", "Database query tuning", "Pairing with a teammate on a tricky defect", "Implementing the new report export", "Fixing the build pipeline",
                    "Writing the migration scripts", "Handling review comments", "Adding validation to the forms", "Performance profiling", "Documenting the service endpoints"],
    "POC": ["LLM summarisation prototype for the BU report", "Evaluating a vector database for search", "Trying a new forecasting model", "Prototype of the approval workflow",
            "Benchmarking two embedding models", "Spike on single sign-on options", "Proof of concept for automated QA scoring", "Testing a lightweight rules engine",
            "Dashboard prototype with real data", "Comparing build tools for the front end"],
    "Meeting": ["Daily stand-up and sprint planning", "Client status call", "Design review with the BU lead", "Retrospective", "One-to-one with the reporting manager", "Release readiness meeting",
                "Architecture discussion", "Backlog grooming", "Demo to the stakeholders", "Interview panel", "Team sync with the BU", "Requirement workshop with the client"],
    "Upskilling": ["MLOps course, next module", "Reading the framework documentation", "Cloud certification practice questions", "Internal tech talk and notes", "Hands-on lab: containers",
                   "Watching the system design series", "Studying for the badge assessment", "Workshop on prompt engineering", "Reading a research paper on retrieval", "Practising SQL window functions"],
    "Idle": ["Waiting for the staging environment access", "Waiting for the client to answer", "Build queue was blocked", "No task assigned yet", "VPN and laptop issues",
             "Waiting for a code review", "Power cut at the office", "Blocked on a dependency from another team"],
}
HOLIDAYS = {dt.date(2027, 4, 14)}                   # Dr. Ambedkar Jayanti (a weekday): nobody works


def pick_hours(rng):
    """A day's total: mostly 8 h, some 7-7.5 and 8.5-9.5, a few short (half) days."""
    r = rng.random()
    if r < 0.05:
        return rng.choice([3.5, 4.0, 4.5])
    return rng.choices([6.5, 7.0, 7.5, 8.0, 8.5, 9.0, 9.5], weights=[2, 8, 16, 38, 20, 12, 4])[0]


def split_day(rng, total, weights, day):
    """Splits `total` hours over 2-4 rows of different work types, in steps of 0.25 h (0.5 h mostly), following the person's weights and the weekday's habits."""
    w = dict(zip(CATS, weights))
    if day.weekday() == 0:                           # Monday: planning and syncs
        w["Meeting"] *= 1.5
    if day.weekday() == 4:                           # Friday: demos, retros and some learning
        w["Meeting"] *= 1.25
        w["Upskilling"] *= 1.4
    n = rng.choices([2, 3, 4], weights=[3, 5, 2])[0] if total >= 6 else rng.choice([1, 2])
    chosen, pool = [], dict(w)
    for _ in range(min(n, len(pool))):
        cats, ws = list(pool), [pool[c] for c in pool]
        c = rng.choices(cats, weights=ws)[0]
        chosen.append(c)
        pool.pop(c)
    if "Development" not in chosen and rng.random() < 0.7:
        chosen[0] = "Development"
    units = int(round(total / 0.25))
    shares = [max(w[c], 0.04) * rng.uniform(0.7, 1.4) for c in chosen]
    s = sum(shares)
    alloc = [max(2, int(round(units * x / s))) for x in shares]            # at least 0.5 h per row
    alloc[alloc.index(max(alloc))] += units - sum(alloc)
    if "Idle" in chosen:                             # idle time is short: at most 2 h, the rest goes to the biggest real work row
        i = chosen.index("Idle")
        if alloc[i] > 8 and len(chosen) > 1:
            excess, alloc[i] = alloc[i] - 8, 8
            j = max((k for k in range(len(chosen)) if k != i), key=lambda k: alloc[k])
            alloc[j] += excess
    out = []
    for c, u in zip(chosen, alloc):
        if u <= 0:
            continue
        h = u * 0.25
        if rng.random() < 0.7:                       # most rows are in half hours
            h = round(h * 2) / 2 or 0.5
        out.append((c, h))
    return out


def note_for(rng, cat):
    if rng.random() < 0.12:
        return ""                                    # some people do not write a note
    text = rng.choice(NOTES[cat])
    if cat == "Development" and rng.random() < 0.3:
        text += f" (SA-{rng.randint(1000, 4999)})"
    return text


def persona(idx, uid, band):
    """A person's work mix, filling habit and Saturday habit - the same for every run (the first draws of Random(f"{uid}-ts"))."""
    kinds = list(ARCHETYPES)
    prng = random.Random(f"{uid}-ts")
    arche = kinds[(idx * 5 + prng.randint(0, 5)) % len(kinds)]
    weights = [max(0.02, w * prng.uniform(0.75, 1.3)) for w in ARCHETYPES[arche]]
    if band in ("B4", "B5", "B6"):                   # seniors: more meetings and reviews
        weights[2] *= 1.35
    miss_rate = prng.uniform(0.03, 0.13)
    saturday = prng.random() < 0.12
    return arche, weights, miss_rate, saturday, prng


def complete_range(conn, cid, cs, ce, people, lo, hi, today, dry):
    """Fills every working day (Mon-Fri, not a holiday) of lo..hi that has no timesheet yet, for every person. Existing days stay exactly as they are."""
    added_days = added_rows = 0
    for idx, (uid, name, band) in enumerate(people):
        _a, weights, _m, _s, _p = persona(idx, uid, band)
        crng = random.Random(f"{uid}-complete-{lo}-{hi}")
        filled = {r[0] for r in conn.execute("SELECT DISTINCT work_date FROM timesheet_entries WHERE cosmonaut_id = ? AND work_date BETWEEN ? AND ?", (uid, lo.isoformat(), hi.isoformat()))}
        d = lo
        while d <= hi:
            if d.weekday() < 5 and d not in HOLIDAYS and d.isoformat() not in filled:
                rows = [{"category": c, "hours": h, "note": note_for(crng, c)} for c, h in split_day(crng, pick_hours(crng), weights, d)]
                if not dry:
                    ei.pi_save_day(conn, cid, uid, d, rows, cs, ce, today.isoformat())
                added_days += 1
                added_rows += len(rows)
            d += dt.timedelta(days=1)
    return added_days, added_rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--end", default="2027-07-14")
    ap.add_argument("--db", default=os.path.join(ROOT, "data", "starapp.db"))
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--complete", default="", help="START:END (YYYY-MM-DD:YYYY-MM-DD): only add the missing working days of that range")
    a = ap.parse_args()
    end = dt.date.fromisoformat(a.end)
    conn = sqlite3.connect(a.db, timeout=60)
    conn.execute("PRAGMA busy_timeout = 60000")
    conn.execute("PRAGMA foreign_keys = ON")
    cyc = conn.execute("SELECT id, name, start_date, end_date FROM performance_cycles WHERE status IN ('active', 'evaluating') ORDER BY CASE WHEN status='active' THEN 0 ELSE 1 END, created_at DESC LIMIT 1").fetchone()
    if not cyc:
        sys.exit("There is no running cycle.")
    cid, cname, cs, ce = cyc
    start, cycle_end = dt.date.fromisoformat(cs), dt.date.fromisoformat(ce)
    end = min(end, cycle_end)
    people = conn.execute("SELECT u.id, u.name, u.band FROM bu_head_map m JOIN users u ON u.id = m.cosmonaut_id ORDER BY u.band, u.id").fetchall()
    print(f"cycle {cname} ({cs} .. {ce}); filling {start} .. {end} for {len(people)} people")
    if a.complete:
        lo, hi = (dt.date.fromisoformat(x) for x in a.complete.split(":"))
        lo, hi = max(lo, start), min(hi, end)
        days, rows = complete_range(conn, cid, cs, ce, people, lo, hi, end, a.dry_run)
        if a.dry_run:
            conn.rollback()
        else:
            conn.commit()
            conn.execute("PRAGMA wal_checkpoint(PASSIVE)")
        print(f"completed {lo} .. {hi}: added {days} person-days ({rows} rows) for {len(people)} people; nothing existing was changed")
        conn.close()
        return
    rng = random.Random(20270714)
    kinds = list(ARCHETYPES)
    total_rows = total_days = total_missing = 0
    by_cat = {c: 0.0 for c in CATS}
    for idx, (uid, name, band) in enumerate(people):
        arche, weights, miss_rate, saturday, prng = persona(idx, uid, band)
        # delete this person's rows of the cycle first, then write day by day through the real rules
        conn.execute("DELETE FROM timesheet_entries WHERE cosmonaut_id = ? AND work_date BETWEEN ? AND ?", (uid, cs, ce))
        d, skip_next, person_days = start, False, 0
        while d <= end:
            if d in HOLIDAYS:
                d += dt.timedelta(days=1)
                continue
            if d.weekday() >= 5:
                work = saturday and d.weekday() == 5 and prng.random() < 0.18
                total = rng.choice([3.0, 4.0, 5.0]) if work else 0
            else:
                p_miss = miss_rate * (1.6 if d.weekday() == 4 else 1.0)
                if d == end:
                    p_miss = 0.45                      # many have not filled today yet
                if skip_next:
                    skip_next, work = False, False
                elif prng.random() < p_miss:
                    work = False
                    skip_next = prng.random() < 0.2   # now and then two days in a row
                else:
                    work = True
                total = pick_hours(prng) if work else 0
            if work:
                rows = [{"category": c, "hours": h, "note": note_for(prng, c)} for c, h in split_day(prng, total, weights, d)]
                if not a.dry_run:
                    ei.pi_save_day(conn, cid, uid, d, rows, cs, ce, end.isoformat())
                total_rows += len(rows)
                total_days += 1
                person_days += 1
                for r in rows:
                    by_cat[r["category"]] += r["hours"]
            elif d.weekday() < 5:
                total_missing += 1
            d += dt.timedelta(days=1)
    if a.dry_run:
        conn.rollback()
    else:
        conn.commit()
        conn.execute("PRAGMA wal_checkpoint(PASSIVE)")
    tot = sum(by_cat.values())
    print(f"days filled {total_days}, days not filled {total_missing}, rows {total_rows}, hours {tot:.1f}")
    print("hours by work type: " + ", ".join(f"{c} {h:.0f} h ({h / tot * 100:.0f}%)" for c, h in by_cat.items()))
    conn.close()


if __name__ == "__main__":
    main()
