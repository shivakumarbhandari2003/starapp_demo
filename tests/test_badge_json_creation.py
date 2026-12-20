"""
Create Badge from JSON (replaces the Gemini generator): the Guardian selects Power / Capability / Skill, pastes or uploads the badge JSON,
sees the preview with every field in its category, then saves. Covers the validator, the controller actions, the page, persistence and
the removal of everything Gemini.
"""

import json
import os
import re
import sqlite3
import sys
import unittest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from starapp.app import StarAppController
from starapp.badge_generator import CAPABILITIES_LIST, CAPABILITY_SKILLS_MAP, POWERS_LIST
from starapp.badge_json import MAX_JSON_CHARS, MAX_TOPICS, build_badge_json, parse_badge_json
from starapp.storage import store

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))

USER_JSON = {
    "badge": {
        "name": "Computing Foundations - Architecture",
        "masterData": {"power": {"name": "Tech"}, "capability": {"id": "T1", "name": "Data & Machine"}, "skill": {"name": "Architecture"}},
        "learningTopics": [
            {"name": "Computer Architecture", "masterTopic": "Computer Architecture", "masterSkill": "Architecture", "masterCapability": "Data & Machine", "masterPower": "Tech"},
            {"name": "Client-Server Architecture", "masterTopic": "Client-Server", "masterSkill": "Architecture", "masterCapability": "Data & Machine", "masterPower": "Tech"},
            {"name": "System Components", "masterTopic": "System Components", "masterSkill": "Architecture", "masterCapability": "Data & Machine", "masterPower": "Tech"},
            {"name": "Integration Patterns", "masterTopic": "Integration Patterns", "masterSkill": "Architecture", "masterCapability": "Data & Machine", "masterPower": "Tech"},
        ],
        "outcome": "Describe the components and integration pattern of a given system diagram.",
    }
}


def _text(doc=None):
    return json.dumps(doc if doc is not None else USER_JSON, indent=2)


def _lists():
    return dict(powers=POWERS_LIST, capabilities=CAPABILITIES_LIST, skills_for=lambda c: CAPABILITY_SKILLS_MAP.get(c, []))


class TestBadgeJsonValidator(unittest.TestCase):
    def test_the_example_json_is_read_into_its_categories(self):
        r = parse_badge_json(_text(), **_lists())
        self.assertTrue(r["ok"], r["errors"])
        self.assertEqual(r["selection"], {"power": "Tech", "capability": "Data & Machine", "skill": "Architecture"})
        f = r["fields"]
        self.assertEqual(f["name"], "Computing Foundations - Architecture")
        self.assertEqual(f["capability_id"], "T1")
        self.assertEqual([t["title"] for t in f["topics"]], ["Computer Architecture", "Client-Server Architecture", "System Components", "Integration Patterns"])
        self.assertEqual(f["topics"][1]["master_topic"], "Client-Server")
        self.assertEqual(f["outcomes"], ["Describe the components and integration pattern of a given system diagram."])
        self.assertEqual(r["warnings"], [])

    def test_the_badge_object_alone_and_case_differences_are_accepted(self):
        doc = json.loads(_text())["badge"]
        doc["masterData"]["power"]["name"] = "tech"
        doc["masterData"]["skill"]["name"] = "ARCHITECTURE"
        r = parse_badge_json(json.dumps(doc), **_lists())
        self.assertTrue(r["ok"], r["errors"])
        self.assertEqual(r["selection"]["power"], "Tech")
        self.assertEqual(r["selection"]["skill"], "Architecture")

    def test_every_problem_is_reported(self):
        for text, needle in (
            ("", "Paste the badge JSON"),
            ("{ not json", "not valid JSON"),
            ("[1, 2]", "must be an object"),
            ('{"foo": 1}', '"badge" object'),
            ("x" * (MAX_JSON_CHARS + 1), "too large"),
        ):
            r = parse_badge_json(text, **_lists())
            self.assertFalse(r["ok"])
            self.assertIn(needle, " ".join(r["errors"]))
        doc = json.loads(_text())
        doc["badge"]["name"] = " "
        doc["badge"]["masterData"]["power"]["name"] = "Wizardry"
        doc["badge"]["masterData"]["capability"]["name"] = "Nope"
        doc["badge"]["learningTopics"][0].pop("name")
        doc["badge"].pop("outcome")
        r = parse_badge_json(json.dumps(doc), **_lists())
        joined = " ".join(r["errors"])
        for needle in ('"name" is missing', 'Power "Wizardry"', 'Capability "Nope"', 'Topic 1: "name" is missing', '"outcome" is missing'):
            self.assertIn(needle, joined)

    def test_skill_must_belong_to_the_capability_and_lists_are_never_extended(self):
        doc = json.loads(_text())
        doc["badge"]["masterData"]["skill"]["name"] = "Predictive"          # a Reasoning skill, not a Data & Machine one
        r = parse_badge_json(json.dumps(doc), **_lists())
        self.assertFalse(r["ok"])
        self.assertIn('not under the capability "Data & Machine"', r["errors"][0])
        self.assertNotIn("Predictive", CAPABILITY_SKILLS_MAP["Data & Machine"])

    def test_topic_master_mismatch_is_a_warning_not_an_error(self):
        doc = json.loads(_text())
        doc["badge"]["learningTopics"][2]["masterSkill"] = "Hardware"
        doc["badge"]["learningTopics"][3]["name"] = "computer architecture"
        r = parse_badge_json(json.dumps(doc), **_lists())
        self.assertTrue(r["ok"], r["errors"])
        self.assertTrue(any("masterSkill" in w and "Topic 3" in w for w in r["warnings"]))
        self.assertTrue(any("repeats topic 1" in w for w in r["warnings"]))

    def test_size_limits(self):
        doc = json.loads(_text())
        doc["badge"]["learningTopics"] = [{"name": f"Topic {i}"} for i in range(MAX_TOPICS + 1)]
        r = parse_badge_json(json.dumps(doc), **_lists())
        self.assertFalse(r["ok"])
        self.assertIn("limit is", " ".join(r["errors"]))

    def test_the_sample_text_is_itself_valid(self):
        for power in POWERS_LIST:
            for cap, skills in CAPABILITY_SKILLS_MAP.items():
                text = build_badge_json(power, cap, skills[0], CAPABILITIES_LIST)
                r = parse_badge_json(text, **_lists())
                self.assertTrue(r["ok"], (power, cap, r["errors"]))


class TestBadgeJsonCreateFlow(unittest.TestCase):
    def setUp(self):
        self.ctrl = StarAppController()
        store.reset_to_seed()
        self.ctrl.handle_event("select_demo_account", "guardian_1")
        self.ctrl.handle_event("nav_guardian", "g_create_badge")

    def _open(self, band):
        self.ctrl.handle_event("select_create_badge_band", band)
        for ev, val in (("change_badge_power", "Tech"), ("change_badge_capability", "Data & Machine"), ("change_badge_skill", "Architecture")):
            self.ctrl.handle_event(ev, val)

    def test_page_has_the_json_box_and_no_generator(self):
        self.ctrl.handle_event("select_create_badge_band", "B3")
        html = self.ctrl.render()
        for needed in ('id="badge-power-select"', 'id="badge-capability-select"', 'id="badge-skill-select"', 'id="badge-json-input"',
                       'id="preview-badge-json-btn"', 'id="badge-json-file"', "loadBadgeJsonFile", "pickBadgeJsonFile", "load_badge_json_sample", "clear_badge_json"):
            self.assertIn(needed, html)
        self.assertNotIn("emini", html)
        self.assertNotIn('id="badge-outcome-sentence-input"', html)

    def test_preview_in_every_band_maps_each_field_to_its_category(self):
        for band in ("B1", "B2", "B3", "B4", "B5", "B6"):
            self._open(band)
            self.ctrl.handle_event("preview_badge_json", {"text": _text()})
            d = self.ctrl.created_badge_data
            self.assertIsNotNone(d, (band, self.ctrl.create_badge_json_error))
            self.assertEqual((d["target_band"], d["power"], d["capability"], d["skill"], d["capability_id"]), (band, "Tech", "Data & Machine", "Architecture", "T1"))
            self.assertEqual(d["title"], "Computing Foundations - Architecture")
            self.assertEqual(d["outcomes"], ["Describe the components and integration pattern of a given system diagram."])
            self.assertEqual([t["title"] for t in d["learning_topics"]], [t["name"] for t in USER_JSON["badge"]["learningTopics"]])
            self.assertEqual(d["learning_topics"][1]["master_topic"], "Client-Server")
            self.assertIn(f"Band {band}", d["practice_prompt"])
            self.assertIn("- Client-Server Architecture", d["practice_prompt"])
            self.assertIn("- Client-Server Architecture", d["resources_prompt"])
            self.assertEqual(d["location"], f"Computing Foundations - Architecture -> Architecture -> Data & Machine -> Tech -> Band {band}")
            html = self.ctrl.render()
            for needed in ('id="badge-json-mapping"', "How your JSON was read", "Master topic: Client-Server", 'id="created-badge-display-area"', "Save Badge", "Outcomes (1)"):
                self.assertIn(needed, html, (band, needed))

    def test_pasted_text_stays_in_the_box(self):
        self._open("B2")
        self.ctrl.handle_event("preview_badge_json", {"text": _text()})
        html = self.ctrl.render()
        self.assertIn("Computing Foundations - Architecture", html.split('id="badge-json-input"', 1)[1].split("</textarea>", 1)[0])

    def test_a_json_for_another_selection_is_held_back_until_the_guardian_accepts_it(self):
        self.ctrl.handle_event("select_create_badge_band", "B2")           # the dropdowns say Tech / Data & Machine / Hardware
        self.ctrl.handle_event("preview_badge_json", {"text": _text()})
        self.assertIsNone(self.ctrl.created_badge_data)
        self.assertEqual(self.ctrl.create_badge_json_mismatch, {"power": "Tech", "capability": "Data & Machine", "skill": "Architecture"})
        self.assertIn("is selected above", self.ctrl.create_badge_json_error)
        html = self.ctrl.render()
        self.assertIn("Use the JSON's selection", html)
        self.assertEqual(self.ctrl.create_badge_skill, "Hardware")                 # nothing was changed behind the Guardian's back
        self.ctrl.handle_event("preview_badge_json", {"text": _text(), "adopt": True})
        self.assertIsNotNone(self.ctrl.created_badge_data)
        self.assertEqual(self.ctrl.create_badge_skill, "Architecture")
        self.assertIsNone(self.ctrl.create_badge_json_mismatch)

    def test_errors_are_shown_and_nothing_is_previewed(self):
        self._open("B1")
        bad = json.loads(_text())
        bad["badge"].pop("outcome")
        bad["badge"]["masterData"]["skill"]["name"] = "Nonexistent"
        self.ctrl.handle_event("preview_badge_json", {"text": json.dumps(bad)})
        self.assertIsNone(self.ctrl.created_badge_data)
        html = self.ctrl.render()
        self.assertIn("cb-json-note is-error", html)
        self.assertIn("&quot;outcome&quot; is missing", html)
        self.assertIn("Nonexistent", html)
        self.ctrl.handle_event("preview_badge_json", {"text": "{ nope"})
        self.assertIn("not valid JSON", self.ctrl.create_badge_json_error)
        self.ctrl.handle_event("preview_badge_json", {"text": "", "file_error": "That file is larger than 200 KB."})
        self.assertIn("larger than 200 KB", self.ctrl.create_badge_json_error)

    def test_values_in_the_json_are_escaped_in_the_page(self):
        self._open("B1")
        evil = json.loads(_text())
        evil["badge"]["name"] = "<script>alert(1)</script> Architecture"
        evil["badge"]["outcome"] = '<img src=x onerror="alert(2)">'
        self.ctrl.handle_event("preview_badge_json", {"text": json.dumps(evil)})
        self.assertIsNotNone(self.ctrl.created_badge_data)
        html = self.ctrl.render()
        self.assertNotIn("<script>alert(1)</script>", html)
        self.assertNotIn('<img src=x onerror="alert(2)">', html)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", html)

    def test_sample_and_clear(self):
        self._open("B1")
        self.ctrl.handle_event("load_badge_json_sample")
        sample = json.loads(self.ctrl.create_badge_json_text)
        self.assertEqual(sample["badge"]["masterData"]["skill"]["name"], "Architecture")
        self.assertEqual(sample["badge"]["masterData"]["capability"]["id"], "T1")
        self.ctrl.handle_event("preview_badge_json", {"text": self.ctrl.create_badge_json_text})
        self.assertIsNotNone(self.ctrl.created_badge_data, self.ctrl.create_badge_json_error)
        self.ctrl.handle_event("clear_badge_json")
        self.assertEqual((self.ctrl.create_badge_json_text, self.ctrl.created_badge_data, self.ctrl.create_badge_json_error), ("", None, None))

    def test_changing_the_selection_clears_a_preview_but_keeps_the_text(self):
        self._open("B1")
        self.ctrl.handle_event("preview_badge_json", {"text": _text()})
        self.assertIsNotNone(self.ctrl.created_badge_data)
        self.ctrl.handle_event("change_badge_skill", "Hardware")
        self.assertIsNone(self.ctrl.created_badge_data)
        self.assertIn("Computing Foundations", self.ctrl.create_badge_json_text)

    def test_editing_the_preview_keeps_each_topics_master_topic(self):
        self._open("B1")
        self.ctrl.handle_event("preview_badge_json", {"text": _text()})
        self.ctrl.handle_event("toggle_edit_badge")
        topics = [{"title": t["title"] + " (edited)", "description": "scope", "status": "In Progress", "completed": False} for t in self.ctrl.created_badge_data["learning_topics"]]
        self.ctrl.handle_event("save_badge_edits", json.dumps({"title": "Edited Title", "topics": topics}))
        d = self.ctrl.created_badge_data
        self.assertEqual(d["title"], "Edited Title")
        self.assertEqual(d["learning_topics"][1]["title"], "Client-Server Architecture (edited)")
        self.assertEqual(d["learning_topics"][1]["master_topic"], "Client-Server")

    def test_save_persists_everything_and_clears_the_box(self):
        self._open("B3")
        self.ctrl.handle_event("preview_badge_json", {"text": _text()})
        self.ctrl.handle_event("save_generated_badge", {"band": "B3"})
        self.assertEqual(self.ctrl.flash_type, "success", self.ctrl.last_flash_message)
        self.assertEqual((self.ctrl.created_badge_data, self.ctrl.create_badge_json_text), (None, ""))
        saved = next(b for b in store.get_saved_badges("B3") if b["skill"] == "Architecture")
        self.assertEqual((saved["title"], saved["power"], saved["capability"], saved["target_band"]), ("Computing Foundations - Architecture", "Tech", "Data & Machine", "B3"))
        conn = sqlite3.connect(store.db.db_path)
        try:
            row = conn.execute("SELECT title, power, capability, skill, target_band, prompt_json FROM badges WHERE id = ?", (saved["id"],)).fetchone()
        finally:
            conn.close()
        self.assertEqual(row[:5], ("Computing Foundations - Architecture", "Tech", "Data & Machine", "Architecture", "B3"))
        stored = json.loads(row[5])
        self.assertEqual(stored["learning_topics"][1]["master_topic"], "Client-Server")
        self.assertEqual(stored["capability_id"], "T1")
        self.assertEqual(stored["outcomes"], ["Describe the components and integration pattern of a given system diagram."])
        # the Reviewer reads the saved badge through the same structured document, with the master topics in view
        from starapp.badge_generator import structured_badge_from_row
        from starapp.views_badge_document import render_badge_document
        data = structured_badge_from_row(store.get_badge(saved["id"]))
        html = render_badge_document(
            title=data["title"], description=data.get("description", ""), outcomes=data["outcomes"], practice_prompt=data["practice_prompt"],
            resources_prompt=data["resources_prompt"], topics=data["learning_topics"], skill=data["skill"], capability=data["capability"],
            power=data["power"], band="B3", is_editing=False, header_actions_html="", show_topic_progress=False)
        self.assertIn("Master topic: Client-Server", html)

    def test_a_second_json_for_the_same_band_and_skill_warns_before_it_updates(self):
        self._open("B3")
        self.ctrl.handle_event("preview_badge_json", {"text": _text()})
        self.ctrl.handle_event("save_generated_badge", {"band": "B3"})
        self._open("B3")
        self.ctrl.handle_event("preview_badge_json", {"text": _text()})
        self.assertTrue(any("already exists in Band B3" in w for w in self.ctrl.create_badge_json_warnings))
        self.assertIn("cb-json-note is-warn", self.ctrl.render())

    def test_only_a_guardian_can_preview(self):
        other = StarAppController()
        other.handle_event("select_demo_account", "m_b2_4")
        other.handle_event("preview_badge_json", {"text": _text()})
        self.assertIsNone(other.created_badge_data)
        self.assertEqual(other.create_badge_json_text, "")


class TestGeminiIsGone(unittest.TestCase):
    def _read(self, rel):
        with open(os.path.join(ROOT, rel), encoding="utf-8") as fh:
            return fh.read()

    def test_no_gemini_code_key_route_or_setting_is_left(self):
        self.assertFalse(os.path.exists(os.path.join(ROOT, "backend", "app", "integrations", "gemini")))
        files = ["js/bridge.js", "js/api.js", "index.html", "sw.js", ".env.example", "backend/app/main.py", "backend/app/core/config.py"]
        for folder in ("starapp", "backend"):
            for dirpath, _dirs, names in os.walk(os.path.join(ROOT, folder)):
                files += [os.path.relpath(os.path.join(dirpath, n), ROOT) for n in names if n.endswith(".py")]
        for rel in files:
            low = self._read(rel).lower()
            self.assertNotIn("gemini", low, rel)
            self.assertNotIn("generativelanguage", low, rel)
        self.assertNotIn("QVEuQWI4", self._read("js/bridge.js"))                      # the hard-coded key is gone
        self.assertNotIn("triggerCreateBadge", self._read("js/bridge.js"))

    def test_the_removed_ai_routes_are_not_served(self):
        from fastapi.testclient import TestClient
        from backend.app.main import app
        client = TestClient(app)
        for path in ("/api/v1/integrations/gemini/generate-badge", "/api/v1/integrations/gemini/mentor-chat", "/api/v1/integrations/gemini/generate-project"):
            self.assertEqual(client.post(path, json={}).status_code, 404, path)


if __name__ == "__main__":
    unittest.main()
