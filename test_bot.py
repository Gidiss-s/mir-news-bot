import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from PIL import Image

import bot
from news_card import render_card


class NewsPostTest(unittest.TestCase):
    def setUp(self):
        self.item = {"id":"a", "source":"BBC News", "title":"Test headline", "summary":"test", "age":2}
        self.result = {"id":"a", "title":bot.DEMO_TITLE, "body":bot.DEMO_BODY}
        self.env = {"TELEGRAM_BOT_TOKEN":"test:token", "TELEGRAM_CHAT_ID":"-100123"}

    def test_caption_and_photo_are_one_request(self):
        title, caption = bot.post_text(bot.DEMO_TITLE, bot.DEMO_BODY)
        result = Mock(ok=True)
        result.json.return_value = {"ok":True, "result":{"message_id":21}}
        picture = render_card(title)
        with patch.dict(os.environ, self.env, clear=True), patch.object(bot.requests, "post", return_value=result) as api:
            bot.telegram(caption, picture)
        api.assert_called_once()
        (url,), payload = api.call_args
        self.assertTrue(url.endswith("/sendPhoto"))
        self.assertEqual(payload["data"], {"chat_id":"-100123", "caption":caption, "show_caption_above_media":"true"})
        self.assertEqual(payload["files"]["photo"], ("mir-card.jpg", picture, "image/jpeg"))
        self.assertNotIn("Источник", caption)
        self.assertNotIn("http", caption)
        self.assertFalse(payload["allow_redirects"])

    def test_rejects_links_sources_overlong_text(self):
        for body in ("Источник: Кто-то", "https://example.org", "Смотри example.org",
                     "Как пишет BBC News, тест завершён.", "🙂"*510):
            with self.subTest(body=body[:35]), self.assertRaises(ValueError):
                bot.post_text(bot.DEMO_TITLE, body)

    def test_card_valid_jpeg_for_short_and_long_titles(self):
        for title in [bot.DEMO_TITLE, "Расширенное международное соглашение о поездках подписали несколько соседних городов после годового пилота и обсуждения с пассажирами"]:
            with Image.open(io.BytesIO(render_card(title))) as img:
                self.assertEqual((img.format, img.size, img.mode), ("JPEG",(1200,675),"RGB"))

    def test_demo_has_no_api_or_state_side_effects(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            state=root/"state.json"
            state.write_text("test state",encoding="utf-8")
            with patch.object(bot,"STATE",state), patch.dict(os.environ, {}, clear=True), \
                 patch.object(bot.requests,"post",side_effect=AssertionError), patch.object(bot.requests,"get",side_effect=AssertionError):
                bot.main(["--demo","--output-dir",d])
                bot.main(["--output-dir",d])
            self.assertEqual(state.read_text(), "test state")
            self.assertTrue((root/"mir-card.jpg").is_file())
            self.assertNotIn("Источник", (root/"mir-caption.txt").read_text())

    def test_preview_uses_no_telegram_and_does_not_start_trial(self):
        with tempfile.TemporaryDirectory() as d, patch.object(bot,"STATE",Path(d)/"state.json") as state:
            with patch.dict(os.environ, {"RUN_MODE":"preview","MIR_NO_CREDIT_FEEDS":"BBC News","MIR_CONTENT_MODE":"rss"}, clear=True), \
                 patch.object(bot,"collect",return_value=[self.item]), patch.object(bot,"gemini",return_value=self.result), \
                 patch.object(bot,"telegram",side_effect=AssertionError):
                bot.main(["--output-dir",d])
            self.assertFalse(state.exists())
            self.assertTrue((Path(d)/"mir-card.jpg").is_file())

    def test_publish_requires_explicit_feeds_and_preserves_trial(self):
        with tempfile.TemporaryDirectory() as d, patch.object(bot,"STATE",Path(d)/"state.json") as state, \
             patch.object(bot,"collect",return_value=[self.item]), patch.object(bot,"gemini",return_value=self.result), \
             patch.object(bot,"telegram") as send, patch.object(bot.time,"time",return_value=2000):
            with patch.dict(os.environ, {"RUN_MODE":"publish","MIR_CONTENT_MODE":"rss"}, clear=True):
                with self.assertRaisesRegex(RuntimeError, "MIR_NO_CREDIT_FEEDS"):
                    bot.main([])
                self.assertFalse(state.exists())
            initial = {"start":1000,"seen":[],"titles":[],"published":[],"day":"","count":0,"calls":0}
            state.write_text(json.dumps(initial))
            with patch.dict(os.environ, {"RUN_MODE":"publish","MIR_NO_CREDIT_FEEDS":"BBC News","MIR_CONTENT_MODE":"rss"}, clear=True):
                bot.main([])
            send.assert_called_once()
            self.assertEqual(json.loads(state.read_text())["start"], 1000)

    def test_expired_pilot_cannot_send(self):
        with tempfile.TemporaryDirectory() as d, patch.object(bot,"STATE",Path(d)/"state.json") as state, \
             patch.object(bot.time,"time",return_value=1+7*86400), \
             patch.dict(os.environ, {"RUN_MODE":"publish","MIR_NO_CREDIT_FEEDS":"BBC News","MIR_CONTENT_MODE":"rss"}, clear=True), \
             patch.object(bot,"collect",side_effect=AssertionError), patch.object(bot,"telegram",side_effect=AssertionError):
            state.write_text('{"start":1}')
            bot.main([])
            self.assertEqual(state.read_text(), '{"start":1}')


if __name__ == "__main__":
    unittest.main()
