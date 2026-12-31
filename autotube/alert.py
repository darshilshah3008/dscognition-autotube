"""Tell the owner that a scheduled video was held back (31 Dec 2026).

Telegram when its secrets exist; otherwise an issue in this repository, which GitHub emails to the owner. The
workflow passes GITHUB_TOKEN with `issues: write`. The repository is public, so the text says only which video and
why. Never raises: a missed alert must not turn a held-back day into a failed run, which would be started again.
"""
from __future__ import annotations

import os

import requests

from .common import log


def owner(title: str, text: str) -> bool:
    print(f"::warning title={' '.join(title.split())}::{' '.join(text.split())}", flush=True)    # shown on the run's page
    try:
        from . import telegram
        if telegram.send(f"{title}\n\n{text}"):
            return True
    except Exception as e:  # noqa: BLE001
        log.warning("telegram notice failed: %s", type(e).__name__)
    repo, token = os.environ.get("GITHUB_REPOSITORY"), os.environ.get("GITHUB_TOKEN")
    if not repo or not token:
        log.warning("no alert sent: neither Telegram nor GITHUB_TOKEN is set")
        return False
    run_id = os.environ.get("GITHUB_RUN_ID")
    body = text + (f"\n\nRun: https://github.com/{repo}/actions/runs/{run_id}" if run_id else "")
    try:
        r = requests.post(f"https://api.github.com/repos/{repo}/issues", timeout=30,
                          headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"},
                          json={"title": title[:200], "body": body, "assignees": [repo.split("/")[0]]})
        if r.status_code == 201:
            return True
        log.warning("alert issue not created: HTTP %s", r.status_code)
    except Exception as e:  # noqa: BLE001
        log.warning("alert issue not created: %s", type(e).__name__)
    return False
