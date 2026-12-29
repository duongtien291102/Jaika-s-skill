import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from ns_harness.router import LLMResponse
from rattel_verify.alpha.schema import digest
from rattel_alpha2_ai import Budget, compile_reviewed, propose, save

DRAFT = {"rule_ideas": [], "invariant_ideas": [], "scenario_ideas": [],
         "unit_cases": [{"module": "sample", "function": "inc", "args": [1], "expected": 2}],
         "traces": [[{"action": "inc", "args": {"n": 2}}]]}
CONTEXT = {"mode": "synthetic", "rule": "sample.inc", "statement": "Synthetic increment",
           "actions": {"inc": {"n": [1, 2]}}}


class Alpha2AI(unittest.TestCase):
    def test_assisted_hybrid_and_reviewed_offline_compilation(self):
        for mode in ("ai-assisted", "hybrid"):
            with self.subTest(mode=mode):
                backend = Mock(return_value=LLMResponse(text=json.dumps(DRAFT), input_tokens=200, output_tokens=75))
                proposal = propose(CONTEXT, mode=mode, retrieve=backend)
                backend.assert_called_once()
                self.assertEqual(proposal["origin"], "AI_PROPOSED")
                self.assertEqual(proposal["effective_provenance"], "UNCONFIRMED")
                self.assertEqual(proposal["generation"]["requests_reserved"], 2)
        formula = ["add", ["ref", "args", "n"], 1]
        case = [{"action": "inc", "args": {"n": 1}}]
        sts = {"schema_version": 1, "initial": {}, "actions": CONTEXT["actions"],
               "reference": {"inc": {"post": {}, "result": formula}},
               "invariants": [{"id": "check", "rule": "sample.inc", "scope": "function", "phase": "post",
                               "guard": True, "assertion": True}],
               "examples": [case], "controls": [{"trace": case, "expected": [{"post": {}, "result": 2}],
                   "mutant": [{"post": {}, "result": 1}], "step": 1, "assertion": "reference"}],
               "min_generated": 1, "max_steps": 1}
        backend.reset_mock()
        with self.assertRaisesRegex(ValueError, "review pin"):
            compile_reviewed(sts, proposal, authority_pins=[])
        options = dict(authority_pins=[digest(proposal)], unit_candidate=("sample.py", "def inc(n): return n + 1"))
        first, unit = compile_reviewed(sts, proposal, **options)
        self.assertEqual(compile_reviewed(sts, proposal, **options), (first, unit))
        self.assertEqual(len(first["examples"]), 2)
        self.assertIn("self.assertEqual", unit)
        backend.assert_not_called()
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "proposal.json"
            save(out, proposal)
            with self.assertRaises(FileExistsError):
                save(out, {})

    def test_forged_approval_and_token_limits(self):
        backend = Mock(return_value=LLMResponse(text=json.dumps(dict(DRAFT, approval="USER_CONFIRMED")),
                                                input_tokens=1, output_tokens=1))
        with self.assertRaisesRegex(ValueError, "schema validation"):
            propose(CONTEXT, mode="hybrid", retrieve=backend)
        backend.assert_called_once()
        backend.return_value = LLMResponse(text=json.dumps(DRAFT), input_tokens=3, output_tokens=1)
        with self.assertRaisesRegex(ValueError, "outside policy"):
            propose(CONTEXT, mode="hybrid", retrieve=backend, budget=Budget(input_tokens=2))

    def test_existing_gemini_backend_precounts_and_caps(self):
        from io import BytesIO
        from ns_harness.backends import GeminiRESTBackend

        responses = [BytesIO(b'{"totalTokens":200}'), BytesIO(json.dumps({
            "candidates": [{"content": {"parts": [{"text": json.dumps(DRAFT)}]}}],
            "usageMetadata": {"promptTokenCount": 200, "candidatesTokenCount": 75},
        }).encode())]
        with patch("ns_harness.backends.urllib.request.urlopen", side_effect=responses) as transport:
            result = propose(CONTEXT, mode="hybrid", retrieve=GeminiRESTBackend("synthetic-fixture").generate)
        self.assertEqual(result["generation"]["requests_reserved"], 2)
        self.assertEqual(transport.call_count, 2)
        request_1, request_2 = (call.args[0] for call in transport.call_args_list)
        self.assertTrue(request_1.full_url.endswith(":countTokens"))
        self.assertEqual(json.loads(request_2.data)["generationConfig"]["maxOutputTokens"], 3000)
        self.assertEqual(json.loads(request_2.data)["generationConfig"]["thinkingConfig"], {"thinkingBudget": 0})
        with patch("ns_harness.backends.urllib.request.urlopen", return_value=BytesIO(b'{"totalTokens":9000}')) as transport:
            with self.assertRaisesRegex(ValueError, "input exceeds"):
                propose(CONTEXT, mode="hybrid", retrieve=GeminiRESTBackend("synthetic-fixture").generate)
            transport.assert_called_once()

    def test_live_provider_availability(self):
        with patch.dict("os.environ", {"GEMINI_API_KEY": ""}):
            with self.assertRaisesRegex(RuntimeError, "NOT_VERIFIED"):
                propose(CONTEXT, mode="hybrid")
            with self.assertRaisesRegex(RuntimeError, "BLOCKED"):
                propose(CONTEXT, mode="ai-assisted", provider="codex")
