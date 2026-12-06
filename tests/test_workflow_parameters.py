import unittest

from planner_model import normalize_workflow_parameters, render_workflow_prompt


class WorkflowParameterTests(unittest.TestCase):
    def test_parameters_are_normalized(self):
        self.assertEqual(
            normalize_workflow_parameters([
                {"name": "citta", "description": " Città ", "default": "Roma"},
            ]),
            [{"name": "citta", "description": "Città", "default": "Roma"}],
        )

    def test_invalid_or_duplicate_names_are_refused(self):
        with self.assertRaises(ValueError):
            normalize_workflow_parameters([{"name": "città"}])
        with self.assertRaises(ValueError):
            normalize_workflow_parameters([{"name": "citta"}, {"name": "citta"}])

    def test_placeholders_use_values_then_defaults(self):
        workflow = {
            "prompt": "Cerca {{citta}} per {{giorni}} giorni.",
            "parameters": [
                {"name": "citta", "description": "", "default": "Roma"},
                {"name": "giorni", "description": "", "default": "3"},
            ],
        }
        self.assertEqual(
            render_workflow_prompt(workflow, {"giorni": "7"}),
            "Cerca Roma per 7 giorni.",
        )
        self.assertEqual(
            render_workflow_prompt(workflow),
            "Cerca Roma per 3 giorni.",
        )

    def test_unknown_placeholder_is_refused(self):
        with self.assertRaises(ValueError):
            render_workflow_prompt({"prompt": "Cerca {{ignoto}}", "parameters": []})


if __name__ == "__main__":
    unittest.main()
