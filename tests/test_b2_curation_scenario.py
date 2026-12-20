import unittest

from starapp.app import StarAppController
from starapp.badge_generator import CAPABILITIES_LIST
from starapp.badge_json import build_badge_json
from starapp.storage import store


class TestB2CurationScenario(unittest.TestCase):
    def setUp(self):
        self.ctrl = StarAppController()
        store.reset_to_seed()
        self.ctrl.handle_event('select_demo_account', 'guardian_1')

    def test_b2_curation_badge_json_preview_and_rich_prompts(self):
        self.ctrl.handle_event('nav_guardian', 'g_create_badge')
        self.ctrl.handle_event('select_create_badge_band', 'B2')
        self.ctrl.handle_event('change_badge_power', 'Tech')
        self.ctrl.handle_event('change_badge_capability', 'Data & Machine')
        self.ctrl.handle_event('change_badge_skill', 'Curation')

        # The Guardian pastes the badge JSON and previews it
        text = build_badge_json(
            'Tech', 'Data & Machine', 'Curation', CAPABILITIES_LIST,
            name='Curation Foundations',
            topics=['Curation Core Fundamentals', 'Curation Architecture & Design Patterns'],
            outcome='Design, configure, and evaluate modular system components and services against operational benchmarks',
        )
        self.ctrl.handle_event('preview_badge_json', {'text': text})
        self.assertIsNotNone(self.ctrl.created_badge_data, self.ctrl.create_badge_json_error)
        html = self.ctrl.render()

        self.assertIn('BAND B2', html)
        self.assertIn('Curation Foundations', html)
        self.assertIn('id="practice-prompt-text"', html)
        self.assertIn('id="resources-prompt-text"', html)
        self.assertIn('Design one small, hands-on practice project', html)
        self.assertIn('free, current, high-quality learning resources', html)
        self.assertIn('Curation Core Fundamentals', html)
        self.assertIn('Curation Architecture &amp; Design Patterns', html)

        # The prompts are written for Band B2 and list the JSON's own topics
        practice_p = self.ctrl.created_badge_data['practice_project']['prompt']
        self.assertIn('Band B2', practice_p)
        self.assertNotIn('Band B1', practice_p)
        self.assertIn('Curation Core Fundamentals', practice_p)
        self.assertIn('Design one small, hands-on practice project', practice_p)
        resources_p = self.ctrl.created_badge_data['learning_resources']['prompt']
        self.assertIn('Band B2', resources_p)
        self.assertNotIn('Band B1', resources_p)
        self.assertIn('Curation Core Fundamentals', resources_p)
        self.assertIn('free, current, high-quality learning resources', resources_p)

        # Save and verify
        self.ctrl.handle_event('save_generated_badge', {})
        self.assertEqual(self.ctrl.flash_type, 'success')
        saved = store.get_saved_badges('B2')
        self.assertTrue(len(saved) > 0)
        saved_badge = next(b for b in saved if b.get('skill') == 'Curation')
        self.assertEqual(saved_badge.get('target_band'), 'B2')
        self.assertEqual(saved_badge.get('title'), 'Curation Foundations')


if __name__ == '__main__':
    unittest.main()
