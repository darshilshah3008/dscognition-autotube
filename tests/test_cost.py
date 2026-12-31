"""The cost record (state/costs.csv). Run with pytest, once per channel (AUTOTUBE_CHANNEL)."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from autotube import research  # noqa: E402
from autotube.common import load_config  # noqa: E402

MODELS = load_config()["models"]


def usage(monkeypatch, model, **k):
    row = {"model": model, "in": 0, "out": 0, "cache_write": 0, "cache_read": 0, "searches": 0, **k}
    monkeypatch.setattr(research, "USAGE", [row])
    return research.cost({"models": MODELS})


def test_every_model_has_a_price():
    """Edge Cognition's settings had no price list, so its runs were recorded as $0.00 up to 31 Dec 2026."""
    used = {MODELS[k] for k in ("research", "writer", "checker", "picker")}
    assert used <= set(MODELS["prices"]), used - set(MODELS["prices"])


@pytest.mark.parametrize("role", ["research", "writer", "checker", "picker"])
def test_tokens_are_priced(monkeypatch, role):
    price = MODELS["prices"][MODELS[role]]
    c = usage(monkeypatch, MODELS[role], **{"in": 1_000_000, "out": 100_000})
    assert c["unpriced_calls"] == 0 and c["usd"] == pytest.approx(price[0] + price[1] / 10, abs=1e-4) and c["usd"] > 0


def test_searches_and_cache(monkeypatch):
    price = MODELS["prices"][MODELS["writer"]][0]
    assert usage(monkeypatch, MODELS["writer"], searches=8)["usd"] == pytest.approx(0.08)
    c = usage(monkeypatch, MODELS["writer"], cache_write=1_000_000, cache_read=1_000_000)
    assert c["usd"] == pytest.approx(1.30 * price, abs=1e-4)


def test_unknown_model_is_reported_not_guessed(monkeypatch):
    c = usage(monkeypatch, "a-model-without-a-price", **{"in": 1_000_000})
    assert c["unpriced_calls"] == 1 and c["usd"] == 0
