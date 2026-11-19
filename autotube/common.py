"""Shared helpers: config, paths, logging, HTTP, JSON parsing."""
from __future__ import annotations

import json
import logging
import os
import re
from pathlib import Path

import requests
import yaml

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "assets"
FONTS = ASSETS / "fonts"
# One repository can run more than one channel. AUTOTUBE_CHANNEL (or `run.py --channel NAME`) selects a profile:
# its settings are channels/NAME.yaml and its records live in state/NAME/. Empty = DS Cognition Hub, the original
# channel, which keeps config.yaml and state/ exactly as before.
CHANNEL = os.environ.get("AUTOTUBE_CHANNEL", "").strip().lower()
STATE = ROOT / "state" / CHANNEL if CHANNEL else ROOT / "state"
CONFIG = ROOT / "channels" / f"{CHANNEL}.yaml" if CHANNEL else ROOT / "config.yaml"
OUT = ROOT / "out"

# Wikimedia asks for a descriptive agent with a way to reach the operator; generic agents are throttled first.
UA = ("DSCognitionHubBot/1.1 (https://www.youtube.com/@dscognitionhub7968; daily educational video, "
      "about 30 image requests per day) python-requests")

log = logging.getLogger("autotube")


def setup_logging() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")


def load_config(path: Path | None = None) -> dict:
    global UA, OFFICIAL_DOMAINS
    with open(path or CONFIG, encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    if cfg["channel"].get("user_agent"):          # each channel identifies itself to Wikimedia and the feeds
        UA = cfg["channel"]["user_agent"]
    if cfg.get("official_domains"):               # primary sources for this channel's subject
        OFFICIAL_DOMAINS = tuple(OFFICIAL_DOMAINS) + tuple(d.lower() for d in cfg["official_domains"])
    return cfg


def prompt(cfg: dict, key: str, default: str) -> str:
    """A channel profile may replace a built-in prompt under `prompts:` in its settings file."""
    return (cfg.get("prompts") or {}).get(key) or default


def http() -> requests.Session:
    s = requests.Session()
    s.headers["User-Agent"] = UA
    return s


def parse_json(text: str):
    """Extract the first JSON object/array from an LLM reply."""
    text = text.strip()
    m = re.search(r"```(?:json)?\s*(.*?)```", text, re.S)
    if m:
        text = m.group(1).strip()
    start = min([i for i in (text.find("{"), text.find("[")) if i >= 0], default=-1)
    if start < 0:
        raise ValueError("no JSON in reply")
    dec = json.JSONDecoder()
    obj, _ = dec.raw_decode(text[start:])
    return obj


def domain(url: str) -> str:
    m = re.match(r"https?://([^/]+)", url or "")
    d = (m.group(1) if m else "").lower()
    return d[4:] if d.startswith("www.") else d


OFFICIAL_DOMAINS = (
    "pib.gov.in", "isro.gov.in", "drdo.gov.in", "mod.gov.in", "hal-india.co.in", "bel-india.in",
    "inspace.gov.in", "nsilindia.co.in", "indianarmy.nic.in", "indiannavy.nic.in", "indianairforce.nic.in",
    "nasa.gov", "esa.int", "defense.gov", "af.mil", "navy.mil", "army.mil", "jaxa.jp", "un.org",
    "sipri.org", "gov.uk", "europa.eu",
)


def is_official(url: str) -> bool:
    d = domain(url)
    return any(d == o or d.endswith("." + o) for o in OFFICIAL_DOMAINS) or d.endswith(".gov.in") or d.endswith(".nic.in")
