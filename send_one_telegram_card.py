"""One authorized test post. Not imported by the production news bot."""
import os
import re
import sys
import unicodedata
from datetime import datetime, timezone

import requests

from bot import post_text
from news_card import render_card

TARGET = "Мир, коротко"
EXPIRES = datetime(2026, 12, 14, 21, 0, tzinfo=timezone.utc)
TITLE = "Официальные курсы валют с 15 декабря"
BODY = ("С 15 декабря официальный курс за доллар составляет 83,4818 ₽, "
        "за евро — 90,3273 ₽, за юань — 12,3961 ₽. Это справочные значения, "
        "а не цены покупки и продажи валюты в банках.")


class Stop(Exception):
    pass


def normalized(name):
    return " ".join(re.findall(r"\w+", unicodedata.normalize("NFKC", name).casefold()))


def send_once(token, target):
    if not re.fullmatch(r"[0-9]+:[A-Za-z0-9_-]+", token) or not re.fullmatch(r"(?:@[A-Za-z0-9_]{5,32}|-100[0-9]+)", target):
        raise Stop("Missing or invalid Telegram configuration; no post sent.")
    base = f"https://api.telegram.org/bot{token}/"
    try:
        verification = requests.post(base+"getChat", json={"chat_id":target},
                                     timeout=18, allow_redirects=False)
        chat = verification.json()
    except (requests.RequestException, ValueError):
        raise Stop("Could not verify the destination; no post sent.") from None
    if not isinstance(chat, dict) or not verification.ok or chat.get("ok") is not True:
        raise Stop("Telegram did not verify the destination; no post sent.")
    chat = chat.get("result")
    if (not isinstance(chat, dict) or chat.get("type") != "channel" or not isinstance(chat.get("id"), int)
            or not isinstance(chat.get("title"), str) or normalized(chat["title"]) != normalized(TARGET)):
        raise Stop("Configured destination title does not match the authorized channel; no post sent.")
    title, caption = post_text(TITLE, BODY)
    photo = render_card(title)
    try:
        response = requests.post(base+"sendPhoto",
            data={"chat_id":str(chat["id"]), "caption":caption, "show_caption_above_media":"true"},
            files={"photo":("mir-card.jpg", photo, "image/jpeg")},
            timeout=30, allow_redirects=False)
        raw = response.json()
    except (requests.RequestException, ValueError):
        raise Stop("Send outcome uncertain; do not retry without checking Telegram.") from None
    if isinstance(raw, dict) and raw.get("ok") is False and 400 <= response.status_code < 500:
        raise Stop(f"Telegram rejected the request (HTTP {response.status_code}); no automatic retry.")
    if not isinstance(raw, dict) or not response.ok or raw.get("ok") is not True:
        raise Stop("Send outcome uncertain; do not retry without checking Telegram.")
    msg = raw.get("result")
    if not isinstance(msg, dict) or not isinstance(msg.get("message_id"), int):
        raise Stop("Telegram accepted the request but omitted its message ID; do not retry.")
    print(f"TELEGRAM_ACCEPTED message_id={msg['message_id']}", flush=True)
    layout_ok = (msg.get("caption")==caption and bool(msg.get("photo"))
                 and msg.get("show_caption_above_media") is True
                 and msg.get("chat", {}).get("id")==chat["id"])
    if not layout_ok:
        raise Stop("Telegram accepted the post; expected layout not confirmed. Do not retry.")
    print("TELEGRAM_VERIFIED one_photo_message=true caption_above=true", flush=True)


def main():
    if datetime.now(timezone.utc) >= EXPIRES:
        raise Stop("Delivery window closed; no post sent.")
    if (os.getenv("GITHUB_REF") != "refs/heads/test/telegram-card-20261214"
            or os.getenv("GITHUB_EVENT_NAME") != "push" or os.getenv("GITHUB_RUN_ATTEMPT") != "1"):
        raise Stop("Not the original authorized test run; no post sent.")
    send_once(os.getenv("TELEGRAM_BOT_TOKEN",""), os.getenv("TELEGRAM_CHAT_ID",""))


if __name__ == "__main__":
    try:
        main()
    except Stop as exc:
        sys.exit(str(exc))
    except Exception as exc:
        # Never print exception details: request objects can include credentials.
        sys.exit("Unexpected test error: " + type(exc).__name__ + "; check run before retry.")
