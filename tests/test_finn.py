"""FINN runs against synthetic accounts and a simulated Groq endpoint."""
import json
import tempfile
from pathlib import Path
import unittest
from copy import deepcopy
from unittest.mock import Mock, patch

from meridian import finn, language
from meridian.server import demo


def plan(intent, **fields):
    return {**dict.fromkeys(language.FIELDS, ""), "intent": intent, **fields}


class FinnMath(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.s = demo()[-1]
        self.move = plan("rebalance", source="NVDA", destination="CASH", dollars="25.25")
        self.q = "What if I moved $25.25 from NVDA to cash?"

    @patch("meridian.language.interpret")
    def test_introduction_and_mixed_greeting(self, interpret):
        for q in ("Hey FINN. Who are you? What is your purpose?", "Hi!", "What can you do?"):
            result = finn.answer(self.s, {"question": q}, self.folder)
            self.assertTrue(result["local"])
            self.assertIn("I'm FINN", result["title"])
            self.assertIn("$25", " ".join(result["paragraphs"]))
        interpret.assert_not_called()
        interpret.return_value = plan("holdings")
        result = finn.answer(self.s, {"question": "Hey FINN, what do I own?"}, self.folder)
        self.assertTrue(result["rows"])
        self.assertIn("Hey", result["greeting"])
        interpret.return_value = plan("introduction")
        self.assertTrue(finn.answer(self.s, {"question": "Explain your role"}, self.folder)["paragraphs"])

    def test_preview_preserves_snapshot_and_other_account(self):
        before = deepcopy(self.s)
        result = finn.calculate(self.s, self.move, self.q, 0)
        self.assertEqual(result["rows"], [["NVDA", "$1,650.00", "$1,624.75"],
                                         ["CASH", "$950.00", "$975.25"]])
        self.assertEqual(result["scope"], "Practice account")
        self.assertEqual(self.s, before)
        with self.assertRaises(ValueError):
            finn.calculate(self.s, self.move, self.q, 1)

    def test_new_symbol_and_existing_holding(self):
        for symbol, value in (("GOOGL", "$1,275.25"), ("TEST", "$25.25")):
            p = dict(self.move, destination=symbol, source="CASH")
            result = finn.calculate(self.s, p, f"Move $25.25 from cash to {symbol}.", 0)
            self.assertEqual(result["rows"][1][-1], value)
            self.assertEqual("unverified" in result["note"], symbol == "TEST")

    def test_model_mistakes_and_ambiguous_moves(self):
        for patch_plan, q, index in [
            ({}, self.q, None), ({"dollars": "200"}, self.q, 0),
            ({"destination": "XYZ"}, self.q, 0), ({"dollars": "-4"}, self.q, 0),
            ({"source": "CASH", "destination": "NVDA"}, self.q, 0),
            ({"dollars": "2000"}, "Move $2,000 from NVDA to cash", 0),
            ({}, "Move 25.25% from NVDA to cash", 0),
            ({}, "Move 25.25 shares from NVDA to cash", 0),
            ({"intent": "execute"}, self.q, 0), ({"url": "untrusted"}, self.q, 0),
            ({"account": "retirement"}, self.q + " in retirement", 0),
            ({}, self.q, False), ({}, self.q, -1),
        ]:
            with self.subTest(patch_plan=patch_plan, q=q, index=index), self.assertRaises(ValueError):
                finn.calculate(self.s, dict(self.move, **patch_plan), q, index)

    def test_holdings_and_scope(self):
        answer = finn.calculate(self.s, plan("position", ticker="NVDA"), "My NVDA?", None)
        self.assertEqual(answer["rows"], [["Practice account", "$1,650.00"]])
        single = finn.calculate(self.s, plan("holdings", account="retirement"), "My retirement?", None)
        self.assertEqual(single["rows"][0][0], "DEMO")
        self.assertEqual(single["rows"][0][2], "100.00%")
        total = finn.calculate(self.s, plan("overview"), "Total?", None)
        self.assertIn("$17,250.00", total["title"])
        self.assertIn("$16,300.00", total["rows"][0])

    def test_fund_overlap_and_unknown_cash(self):
        a = finn.calculate(self.s, plan("exposure", ticker="NVDA"), "NVDA?", None)
        self.assertEqual(a["rows"][1][1], "$2,272.50")
        self.s["accounts"][0]["cash"] = None
        self.assertIn("unknown", finn.calculate(self.s, plan("cash"), "Cash?", None)["note"])
        with self.assertRaises(ValueError):
            finn.calculate(self.s, self.move, self.q, 0)

    @patch("meridian.language.interpret")
    def test_quick_answers_no_network_and_secret_filter(self, interpret):
        for action in ("overview", "holdings", "cash"):
            self.assertTrue(finn.answer(self.s, {"quick": action}, self.folder)["rows"])
        for question in ("", "meridian_api_key=test", "gsk_exampleonly12345", "sk-123456789abcdefgh", "x"*501):
            with self.assertRaises(ValueError):
                finn.answer(self.s, {"question": question}, self.folder)
        interpret.assert_not_called()


class ModelBoundary(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.config = self.folder / ".env.local"
        self.config.write_text("SNAPTRADE_CLIENT_ID=private\nmeridian_api_key=gsk_exampleonly12345")

    def test_only_local_groq_keys(self):
        for name in ("meridian_api_key", "MERIDIAN_API_KEY", "GROQ_API_KEY"):
            self.config.write_text(f'{name} = "gsk_exampleonly12345"', encoding="utf-8-sig")
            self.assertEqual(language.key_for(self.folder), "gsk_exampleonly12345")
        self.config.write_text("OPENAI_API_KEY=example\nmeridian_api_key=sk-not-a-groq-key")
        self.assertFalse(language.key_for(self.folder))

    @patch("meridian.language.HTTPSConnection")
    def test_only_question_and_static_instructions_reach_model(self, https):
        connection = https.return_value
        result = {"choices":[{"finish_reason":"stop", "message":{
            "content":json.dumps(plan("position", ticker="NVDA")), "reasoning":"private"}}]}
        connection.getresponse.return_value = Mock(status=200, read=lambda n:json.dumps(result))
        answer = finn.answer(demo()[-1], dict(question="My NVDA?", account=0), self.folder)
        self.assertIn("$1,650.00", answer["title"])
        connection.request.assert_called_once()
        request = connection.request.call_args
        https.assert_called_once_with("api.groq.com", timeout=25)
        self.assertEqual(request.args, ("POST", "/openai/v1/chat/completions"))
        self.assertEqual(request.kwargs["headers"]["Authorization"], "Bearer gsk_exampleonly12345")
        payload = json.loads(request.kwargs["body"])
        self.assertEqual(payload["model"], "openai/gpt-oss-120b")
        self.assertEqual(payload["messages"], [{"role":"system","content":language.INSTRUCTIONS},
                                              {"role":"user","content":"My NVDA?"}])
        self.assertTrue(payload["response_format"]["json_schema"]["strict"])
        for private in ["Practice account", "165000", "gsk_exampleonly12345", "COST", "GOOGL", "private"]:
            self.assertNotIn(private, request.kwargs["body"])
        connection.close.assert_called_once()

    @patch("meridian.language.HTTPSConnection")
    def test_errors_are_sanitized(self, https):
        for status, payload in [(200, {"choices":[{"finish_reason":"length"}]}), (200, {"choices":[]}),
                                (200, {"choices":[{"finish_reason":"stop","message":{"refusal":"private"}}]}),
                                (200, {"choices":[{"finish_reason":"stop","message":{"content":"bad json"}}]}),
                                (401, {"message":"private"}), (429, {}), (503, {})]:
            https.reset_mock()
            response = Mock(status=status, read=lambda n:json.dumps(payload))
            https.return_value.getresponse.return_value = response
            with self.assertRaises(language.ModelError) as err:
                language.interpret("balance?", self.folder)
            https.assert_called_once_with("api.groq.com", timeout=25)
            https.return_value.request.assert_called_once()
            self.assertNotIn("gsk_exampleonly12345", str(err.exception))
            self.assertNotIn("private", str(err.exception))
