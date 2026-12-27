import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import ns_boundary_check as nbc  # noqa: E402


class TestNegativeSpaceBoundaryCheck(unittest.TestCase):
    def test_valid_tool_schema_passes(self) -> None:
        payload = {
            "tools": [
                {
                    "name": "get_order_status",
                    "description": (
                        "Fetch shipment status for an existing order ID. "
                        "Do NOT call this tool for refunds or cancellations — use process_return instead."
                    ),
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "order_id": {"type": "string", "description": "Exact order ID."},
                            "include_items": {"type": "boolean", "description": "Optional. Defaults to false."},
                        },
                        "required": ["order_id"],
                    },
                }
            ]
        }
        self.assertEqual(nbc.check_tool_schemas(payload), [])

    def test_tool_schema_missing_negative_clause_fails(self) -> None:
        payload = [
            {
                "name": "search_orders",
                "description": "Search orders in the database.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "limit": {"type": "integer", "description": "Optional max rows, defaults to 10."}
                    },
                    "required": ["limit"],
                },
            }
        ]
        violations = nbc.check_tool_schemas(payload)
        self.assertEqual(len(violations), 2)
        self.assertIn("lacks negative disambiguation", violations[0])
        self.assertIn("Marked 'required'", violations[1])

    def test_repo_skill_markdown_passes(self) -> None:
        skill_path = ROOT / ".agents" / "skills" / "negative-space-thinking" / "SKILL.md"
        text = skill_path.read_text(encoding="utf-8")
        self.assertEqual(nbc.check_skill_markdown(text, label=skill_path.name), [])

    def test_skill_markdown_without_negative_space_fails(self) -> None:
        bad_skill = (
            "---\n"
            "name: helper\n"
            "description: Helps with coding tasks.\n"
            "---\n"
            "# Helper\n"
            "Always write clean code.\n"
        )
        violations = nbc.check_skill_markdown(bad_skill, label="bad.md")
        self.assertEqual(len(violations), 2)

    def test_cli_exit_codes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            bad_json = Path(tmp) / "bad.json"
            bad_json.write_text(
                json.dumps([{"name": "run_all", "description": "Runs everything."}]),
                encoding="utf-8",
            )
            self.assertEqual(nbc.main(["check-tools", str(bad_json)]), 1)
            skill_path = ROOT / ".agents" / "skills" / "negative-space-thinking" / "SKILL.md"
            self.assertEqual(nbc.main(["check-skill", str(skill_path)]), 0)


if __name__ == "__main__":
    unittest.main()
