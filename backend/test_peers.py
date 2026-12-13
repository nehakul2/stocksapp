import json

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

import ai
import api
import core

client = TestClient(api.app)


def history(last_day_change, month_change):
    """60 flat days at 100, then a final day that moves by last_day_change.
    The close 22 days back is set so the 1-month move equals month_change."""
    close = np.full(60, 100.0)
    close[-1] = 100.0 * (1 + last_day_change)
    close[-22] = close[-1] / (1 + month_change)
    idx = pd.date_range("2025-01-01", periods=60)
    return pd.DataFrame({"Close": close, "Open": close, "High": close, "Low": close, "Volume": 1e6}, index=idx)


MOVES = {"TGT": (-0.04, 0.10), "WMT": (-0.01, 0.0), "COST": (0.01, 0.0), "^GSPC": (0.005, 0.0)}


@pytest.fixture(autouse=True)
def patch(monkeypatch):
    monkeypatch.setattr(core, "fetch_history", lambda t, p: history(*MOVES[t]) if t in MOVES else (_ for _ in ()).throw(ValueError("no data")))
    monkeypatch.setattr(core, "_real_find_peers", core.find_peers, raising=False)
    monkeypatch.setattr(core, "find_peers", lambda t: {
        "sector": "Consumer Defensive", "industry": "Discount Stores", "source": "industry",
        "peers": [{"ticker": "WMT", "name": "Walmart"}, {"ticker": "COST", "name": "Costco"}, {"ticker": "ZZZZ", "name": "Broken"}],
    })


def test_comparison_has_self_peers_and_market_and_skips_broken_peers():
    out = core.compare_with_peers("TGT")
    kinds = [(r["kind"], r["ticker"]) for r in out["rows"]]
    assert kinds == [("self", "TGT"), ("peer", "WMT"), ("peer", "COST"), ("market", "^GSPC")]
    assert out["rows"][0]["day_pct"] == pytest.approx(-4.0)
    assert out["rows"][0]["month_pct"] == pytest.approx(10.0)
    assert out["peer_median_day_pct"] == pytest.approx(0.0)  # median of -1 and +1


def test_peer_facts_sentence():
    note = core.peer_facts(core.compare_with_peers("TGT"))
    assert "WMT -1.00%" in note and "COST +1.00%" in note and "median +0.00%" in note
    assert "TGT trailed that median by 4.0 points" in note  # TGT -4% vs peers' median 0%


def test_peer_facts_empty_without_peers(monkeypatch):
    monkeypatch.setattr(core, "find_peers", lambda t: {"sector": "", "industry": "", "peers": [], "source": "none"})
    assert core.peer_facts(core.compare_with_peers("TGT")) == ""


def test_peers_endpoint():
    r = client.get("/api/stocks/tgt/peers")
    assert r.status_code == 200
    body = r.json()
    assert body["industry"] == "Discount Stores" and len(body["rows"]) == 4


def test_peers_endpoint_unknown_ticker_is_404():
    assert client.get("/api/stocks/NOPE/peers").status_code == 404


def test_find_peers_falls_back_to_builtin_group(monkeypatch):
    core.find_peers.cache_clear() if hasattr(core.find_peers, "cache_clear") else None
    import importlib
    real = importlib.reload(core)  # restore the real find_peers after the autouse patch
    monkeypatch.setattr(real.yf, "Ticker", lambda t: (_ for _ in ()).throw(RuntimeError("yahoo down")))
    out = real.find_peers("TGT")
    assert out["source"] == "builtin"
    assert "TGT" not in [p["ticker"] for p in out["peers"]] and len(out["peers"]) == real.MAX_PEERS


def test_find_peers_unknown_stock_has_none(monkeypatch):
    import importlib
    real = importlib.reload(core)
    monkeypatch.setattr(real.yf, "Ticker", lambda t: (_ for _ in ()).throw(RuntimeError("yahoo down")))
    assert real.find_peers("QQQQQ")["source"] == "none"


def test_prompt_includes_peer_numbers_and_the_tighter_instructions():
    seen = {}
    def fake(key, prompt, max_tokens=500):
        seen["p"] = prompt
        return json.dumps({"summary": "x", "relevant": []})
    import unittest.mock as m
    with m.patch.object(ai, "ask_claude", fake):
        ai.explain_move("k", "TGT", {"pct_change": -4.0, "magnitude": "a notable move"}, [], "Similar companies today: WMT -1.00%.")
    p = seen["p"]
    assert "WMT -1.00%" in p
    assert "Today's date is " in p and "weigh that above the S&P 500" in p
    assert "3-4 short sentences" in p and "do not repeat the caveat" in p and "say so plainly" in p

@pytest.mark.parametrize("ticker", [
    "^GSPC",
    "^DJI",
    "^IXIC",
    "GC=F",
    "SI=F",
    "SPX",
    "GOLD",
    "silver",
])
def test_find_peers_skips_indices_and_futures(monkeypatch, ticker):
    real = core._real_find_peers
    real.cache_clear()

    calls = []

    def unexpected_call(*args, **kwargs):
        calls.append(args)
        raise AssertionError("Unexpected Yahoo request")

    monkeypatch.setattr(core.yf, "Ticker", unexpected_call)
    monkeypatch.setattr(core.yf, "Industry", unexpected_call)

    result = real(ticker)

    assert calls == []
    assert result == {
        "sector": "",
        "industry": "",
        "peers": [],
        "source": "none",
    }

def test_find_peers_preserves_equity_discovery(monkeypatch):
    real = core._real_find_peers
    real.cache_clear()

    calls = []

    class T:
        info = {
            "sector": "Consumer Defensive",
            "industry": "Discount Stores",
            "industryKey": "discount-stores",
        }

    class I:
        top_companies = pd.DataFrame(
            {"name": ["Walmart", "Costco", "Target"]},
            index=["WMT", "COST", "TGT"],
        )

    def fake_ticker(symbol):
        calls.append(("Ticker", symbol))
        return T()

    def fake_industry(key):
        calls.append(("Industry", key))
        return I()

    monkeypatch.setattr(core.yf, "Ticker", fake_ticker)
    monkeypatch.setattr(core.yf, "Industry", fake_industry)

    result = real("WMT")

    assert calls == [
        ("Ticker", "WMT"),
        ("Industry", "discount-stores"),
    ]

    assert result["source"] == "industry"
    assert result["sector"] == "Consumer Defensive"
    assert result["industry"] == "Discount Stores"
    assert result["peers"] == [
        {"ticker": "COST", "name": "Costco"},
        {"ticker": "TGT", "name": "Target"},
    ]

def test_futures_comparison_preserves_market_benchmark(monkeypatch):
    real = core._real_find_peers
    real.cache_clear()

    monkeypatch.setattr(core, "find_peers", real)

    data = {
        "GC=F": history(0.02, 0.05),
        "^GSPC": history(0.005, 0.0),
    }

    monkeypatch.setattr(
        core, "fetch_history", lambda t, p: data[t]
    )

    result = core.compare_with_peers("GC=F")

    kinds = [
        (r["kind"], r["ticker"])
        for r in result["rows"]
    ]

    assert kinds == [
        ("self", "GC=F"),
        ("market", "^GSPC"),
    ]

    assert result["rows"][0]["day_pct"] == pytest.approx(2.0)
    assert result["rows"][1]["day_pct"] == pytest.approx(0.5)
    assert result["peer_median_day_pct"] is None
