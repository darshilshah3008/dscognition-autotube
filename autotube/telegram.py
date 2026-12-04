"""Post the day's video to the channel's Telegram channel (optional).

Works only when two secrets exist: TELEGRAM_BOT_TOKEN (from @BotFather) and TELEGRAM_CHAT_ID (the channel's
@name or numeric id; the bot must be an admin of the channel). Without them nothing happens. Never blocks a run.
"""
from __future__ import annotations

import logging
import os

import requests

log = logging.getLogger("autotube.telegram")


def enabled() -> bool:
    return bool(os.environ.get("TELEGRAM_BOT_TOKEN") and os.environ.get("TELEGRAM_CHAT_ID"))


def send(text: str) -> bool:
    if not enabled() or not text.strip():
        return False
    r = requests.post(f"https://api.telegram.org/bot{os.environ['TELEGRAM_BOT_TOKEN']}/sendMessage",
                      data={"chat_id": os.environ["TELEGRAM_CHAT_ID"], "text": text[:4000]}, timeout=30)
    if r.status_code != 200:
        log.warning("telegram post failed: %s", r.status_code)   # the reply can repeat the token's bot id; not logged
        return False
    return True
