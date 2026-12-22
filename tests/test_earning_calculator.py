"""Guardian > Earning: a calculator. The people and the months come from the database; the calculation is display-only and stores nothing."""
import re
import unittest

from starapp.app import StarAppController
from starapp.storage import store


def _earning_page():
    c = StarAppController()
    c.initialize()
    c.handle_event("select_demo_account", "guardian_1")
    c.handle_event("nav_guardian", "g_earning")
    c.render()
    return c, c.last_rendered_regions["mainContentHtml"]


class TestEarningCalculator(unittest.TestCase):
    def setUp(self):
        store.reset_to_seed()

    def test_the_person_dropdown_lists_everybody_in_every_band_from_the_database(self):
        _c, h = _earning_page()
        sel = h.split('id="ea-person"')[1].split("</select>")[0]
        ids = re.findall(r'<option value="([^"]+)" data-name', sel)
        self.assertEqual(sorted(ids), sorted(u.id for u in store.get_all_cosmonauts()))
        self.assertEqual(re.findall(r'<optgroup label="(Band B\d)"', sel), [f"Band B{n}" for n in range(1, 7)])        # grouped B1 -> B6
        self.assertIn("Tanvi Shah", sel)

    def test_the_month_dropdown_is_the_six_months_of_the_selected_cycle_and_unlocks_with_the_person(self):
        c, h = _earning_page()
        cyc = store.get_cycle(c._get_effective_cycle_id())
        months = re.findall(r'<option value="(\d{4}-\d{2})">([^<]+)</option>', h.split('id="ea-month"')[1].split("</select>")[0])
        self.assertEqual(len(months), 6)
        self.assertEqual(months[0][0], cyc.start_date[:7])
        self.assertEqual(months[-1][0], cyc.end_date[:7])
        self.assertIn("July 2026", [m[1] for m in months])
        self.assertIn('id="ea-person" class="liquid-glass-control liquid-glass-select" required', h)                       # the CSS unlocks the month list once a person is picked
        self.assertNotIn(' disabled', h.split('id="ea-month"')[1].split("</select>")[0])                                  # never a script-dependent disabled select
        self.assertIn(cyc.name, h)

    def test_the_pillar_page_title_in_the_back_row_is_the_same_size_as_every_title(self):
        c, _h = _earning_page()
        top = c.last_rendered_regions.get("topbarHtml", "") or c.last_rendered_regions.get("mainContentHtml", "")
        self.assertIn('class="app-strip-title"', top)
        self.assertNotIn("is-pillar-title", top + open("css/components.css", encoding="utf-8").read())             # one title size on every page

    def test_the_fields_are_stacked_in_one_column(self):
        css = open("css/components.css", encoding="utf-8").read()
        self.assertIn(".ea-grid { display: grid; grid-template-columns: minmax(0, 1fr);", css)
        self.assertIn(":has(#ea-person:valid)", css)
        self.assertIn(".ea { display: grid; grid-template-columns: repeat(2, minmax(0, 560px)); justify-content: start;", css)          # the form at the left, the result beside it at the right

    def test_it_has_the_two_inputs_the_button_and_the_result_box(self):
        _c, h = _earning_page()
        for part in ('id="ea-earning"', 'id="ea-salary"', "earningCalculate()", 'id="ea-result"', 'id="ea-res-name"', 'id="ea-res-band"', 'id="ea-res-month"', 'id="ea-res-value"', "Salary / month", ">Earning<"):
            self.assertIn(part, h)
        res = h.split('id="ea-result"')[1]
        self.assertNotIn('id="ea-res-earning"', res)                                                                     # the result shows only person, month and output
        self.assertNotIn('id="ea-res-salary"', res)
        self.assertIn('id="ea-result" aria-live="polite" hidden', h)                                                      # hidden until Calculate

    def test_nothing_is_stored_and_no_server_action_is_involved(self):
        _c, h = _earning_page()
        self.assertNotIn("dispatchAction", h.split('id="earning-calc"')[1])                                                # the calculation is client-side only
        before = {t: store.db.conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in ("users", "cosmonaut_goals", "star_events", "activity_events", "notifications")}
        _earning_page()                                                                                                    # opening the page again writes nothing
        after = {t: store.db.conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in before}
        self.assertEqual(before, after)

    def test_the_calculator_functions_exist_in_the_bridge(self):
        js = open("js/bridge.js", encoding="utf-8").read()
        for fn in ("earningPersonChanged", "earningClear", "earningCalculate"):
            self.assertIn(fn + "(", js)
        self.assertIn("earning / salary", js)


if __name__ == "__main__":
    unittest.main()
