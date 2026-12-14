import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

import bot


class RolloutTests(unittest.TestCase):
    def test_existing_start_and_absolute_cutoff(self):
        with patch.dict(os.environ, {"MIR_EXISTING_PILOT_START":"1000",
             "MIR_PILOT_END_UTC":"1970-01-01T00:30:00+00:00"},clear=True):
            self.assertFalse(bot.pilot_allowed({"start":None}, 1500))
            self.assertFalse(bot.pilot_allowed({"start":1001}, 1500))
            self.assertTrue(bot.pilot_allowed({"start":1000}, 1799))
            self.assertFalse(bot.pilot_allowed({"start":1000}, 1800))

    def test_missing_original_state_does_not_start_a_replacement(self):
        with tempfile.TemporaryDirectory() as d, patch.object(bot,"STATE",Path(d)/"state.json") as state, \
             patch.dict(os.environ, {"RUN_MODE":"publish","MIR_EXISTING_PILOT_START":"1000"},clear=True), \
             patch.object(bot.primary_sources,"candidates",side_effect=AssertionError):
            bot.main([])
            self.assertFalse(state.exists())

    def test_approved_test_post_is_excluded_without_mutating_history(self):
        with tempfile.TemporaryDirectory() as d, patch.object(bot,"STATE",Path(d)/"state.json") as state, \
             patch.object(bot.time,"time",return_value=1250), \
             patch.dict(os.environ, {"RUN_MODE":"publish","MIR_EXISTING_PILOT_START":"1000",
                                     "MIR_ALREADY_SENT_IDS":"cbr-fx-2026-12-15"},clear=True), \
             patch.object(bot.primary_sources,"candidates",return_value=([],None)) as c, \
             patch.object(bot,"telegram",side_effect=AssertionError):
            state.write_text(json.dumps({"start":1000,"seen":["older"],"titles":[],"published":[],
                                         "day":bot.datetime.now(bot.timezone.utc).date().isoformat(),
                                         "count":4,"calls":11}))
            bot.main([])
            self.assertEqual(c.call_args.args[0], {"older","cbr-fx-2026-12-15"})
            stored=json.loads(state.read_text())
            self.assertEqual((stored["start"],stored["seen"],stored["count"],stored["calls"]), (1000,["older"],4,11))

    def test_gemini_schema_constrains_document_choice(self):
        answer=Mock(ok=True)
        answer.json.return_value={"candidates":[{"content":{"parts":[{"text":'{"id":"skip","title":"","body":""}'}]}}]}
        item={"id":"official-1","title":"Test","summary":"Test"}
        with patch.object(bot.requests,"post",return_value=answer) as send, \
             patch.dict(os.environ,{"GEMINI_API_KEY":"fake"},clear=True):
            result=bot.gemini([item])
        self.assertIsNone(bot.choose_post(result,[item]))
        cfg=send.call_args.kwargs["json"]["generationConfig"]
        self.assertEqual(cfg["responseJsonSchema"]["properties"]["id"]["enum"],["skip","official-1"])

    def test_non_hallucinated_source_record_is_required(self):
        self.assertIsNone(bot.choose_post({"id":"unknown","title":"Новости","body":"Тестовый текст."}, []))
