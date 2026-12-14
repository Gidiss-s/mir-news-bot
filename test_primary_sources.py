import os
from datetime import date
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import bot
import primary_sources as src

TODAY = date(2026, 12, 14)
XML = """<?xml version="1.0" encoding="windows-1251"?>
<ValCurs Date="15.12.2026">
  <Valute><CharCode>USD</CharCode><Nominal>1</Nominal><Value>81,2345</Value></Valute>
  <Valute><CharCode>EUR</CharCode><Nominal>1</Nominal><Value>90,3273</Value></Valute>
  <Valute><CharCode>CNY</CharCode><Nominal>10</Nominal><Value>123,9610</Value></Valute>
</ValCurs>""".encode("cp1251")
RULE = {"type":"Rule", "document_number":"2026-25000", "title":"Test Rule",
        "publication_date":"2026-12-14", "abstract":"Official test summary",
        "html_url":"https://www.federalregister.gov/documents/2026/12/14/2026-25000/test"}


class PrimaryTests(unittest.TestCase):
    def test_fx_nominal_and_future_effective_date(self):
        item=src.cbr_item(XML, TODAY)
        self.assertEqual(item["id"], "cbr-fx-2026-12-15")
        self.assertIn("с 15 декабря", item["title"])
        self.assertIn("12,3961 ₽", item["body"])
        self.assertIn("81,2345 ₽", item["body"])
        self.assertNotIn("Источник", item["body"])

    def test_rejects_stale_incomplete_or_dtd(self):
        self.assertIsNone(src.cbr_item(XML.replace(b"15.12.2026",b"10.12.2026"), TODAY))
        with self.assertRaises(ValueError):
            src.parse_cbr(XML.replace(b"CNY",b"ABC"))
        with self.assertRaises(ValueError):
            src.parse_cbr(b"<!DOCTYPE ValCurs><ValCurs/>")

    def test_fr_only_official_current_final_rules(self):
        rows=[RULE, {**RULE,"type":"Proposed Rule"}, {**RULE,"publication_date":"2026-12-01"},
              {**RULE,"html_url":"https://example.com/documents/fake"}, {**RULE,"abstract":None}]
        items=src.fr_items({"results":rows}, TODAY)
        self.assertEqual(len(items), 1)
        self.assertIn("Окончательное правило", items[0]["summary"])

    def test_no_fx_duplicate_on_same_date(self):
        with patch.object(src,"fetch_cbr",return_value=src.cbr_item(XML,TODAY)), patch.object(src,"fetch_fr",return_value=[]):
            self.assertEqual(src.candidates(["cbr-fx-2026-12-15"],TODAY),([],None))

    def test_historical_preview_never_calls_models_telegram_or_writes_state(self):
        with tempfile.TemporaryDirectory() as d, patch.object(bot,"STATE",Path(d)/"state.json") as state, \
             patch.dict(os.environ, {"RUN_MODE":"publish"},clear=True), \
             patch.object(src,"fetch_cbr",return_value=src.cbr_item(XML,TODAY)), \
             patch.object(bot,"gemini",side_effect=AssertionError), patch.object(bot,"telegram",side_effect=AssertionError):
            bot.main(["--primary-preview","--effective-date","2026-12-15","--output-dir",d])
            self.assertFalse(state.exists())
            self.assertTrue((Path(d)/"mir-card.jpg").is_file())
            self.assertIn("90,3273 ₽", (Path(d)/"mir-caption.txt").read_text())

    def test_primary_publish_sends_one_card_without_model(self):
        with tempfile.TemporaryDirectory() as d, patch.object(bot,"STATE",Path(d)/"state.json"), \
             patch.dict(os.environ, {"RUN_MODE":"publish"},clear=True), \
             patch.object(src,"candidates",return_value=([],src.cbr_item(XML,TODAY))), \
             patch.object(bot,"gemini",side_effect=AssertionError), patch.object(bot,"telegram") as send:
            bot.main([])
        send.assert_called_once()
        caption, jpeg=send.call_args.args
        self.assertIn("12,3961 ₽",caption)
        self.assertTrue(jpeg.startswith(b"\xff\xd8"))
