import pytest
import core


@pytest.fixture(autouse=True)
def clear_cache():
    core.clear_asset_type_cache()
    yield
    core.clear_asset_type_cache()


@pytest.mark.parametrize("ticker, asset_type", [
    ("SLV", "ETF"),
    ("GLD", "ETF"),
    ("SPY", "ETF"),
    ("WMT", "EQUITY"),
    ("AMZN", "EQUITY"),
])
def test_remember_asset_type(ticker, asset_type):
    core.remember_asset_type(ticker, asset_type)
    assert core.get_cached_asset_type(ticker) == asset_type


def test_normalized_ticker():
    core.remember_asset_type(" slv ", "etf")
    assert core.get_cached_asset_type("SLV") == "ETF"


@pytest.mark.parametrize("ticker, expected", [
    ("^GSPC", "INDEX"),
    ("SPX", "INDEX"),
    ("^DJI", "INDEX"),
    ("GC=F", "FUTURE"),
    ("GOLD", "FUTURE"),
    ("silver", "FUTURE"),
])
def test_symbol_based_classification(ticker, expected):
    assert core.get_cached_asset_type(ticker) == expected


@pytest.mark.parametrize("asset_type", [
    None, "", "UNKNOWN", 123, {}
])
def test_invalid_classification_not_cached(asset_type):
    core.remember_asset_type("SLV", asset_type)
    assert core.get_cached_asset_type("SLV") == ""


def test_unknown_ticker():
    assert core.get_cached_asset_type("UNKNOWN") == ""


def test_invalid_classification_preserves_known_type():
    core.remember_asset_type("SLV", "ETF")
    core.remember_asset_type("SLV", None)
    assert core.get_cached_asset_type("SLV") == "ETF"


def test_cache_expiration(monkeypatch):
    monkeypatch.setattr(core.time, "monotonic", lambda: 100.0)

    core.remember_asset_type("SLV", "ETF")

    monkeypatch.setattr(
        core.time,
        "monotonic",
        lambda: 100.0 + core._ASSET_TYPE_TTL
    )

    assert core.get_cached_asset_type("SLV") == ""


def test_cache_lru_eviction(monkeypatch):
    monkeypatch.setattr(core, "_ASSET_TYPE_MAX_ENTRIES", 2)

    core.remember_asset_type("SLV", "ETF")
    core.remember_asset_type("GLD", "ETF")

    # Access SLV to make it the most recently used entry.
    assert core.get_cached_asset_type("SLV") == "ETF"

    core.remember_asset_type("SPY", "ETF")

    assert core.get_cached_asset_type("GLD") == ""
    assert core.get_cached_asset_type("SLV") == "ETF"
    assert core.get_cached_asset_type("SPY") == "ETF"


def test_clear_cache():
    core.remember_asset_type("SLV", "ETF")
    core.clear_asset_type_cache()
    assert core.get_cached_asset_type("SLV") == ""

@pytest.mark.parametrize("ticker, asset_type", [
    ("SLV", "ETF"),
    ("GLD", "ETF"),
    ("SPY", "ETF"),
    ("WMT", "EQUITY"),
])
def test_history_populates_asset_type(
    monkeypatch, ticker, asset_type
):
    import pandas as pd

    core.fetch_history.cache_clear()
    calls = []

    history = pd.DataFrame(
        {"Close": [100.0, 105.0]},
        index=pd.date_range("2025-01-01", periods=2),
    )

    class T:
        def history(self, period):
            calls.append("history")
            return history.copy()

        def get_history_metadata(self):
            calls.append("metadata")
            return {"instrumentType": asset_type}

    monkeypatch.setattr(core.yf, "Ticker", lambda t: T())

    try:
        result = core.fetch_history(ticker, "6mo")

        pd.testing.assert_frame_equal(result, history)

        assert core.get_cached_asset_type(ticker) == asset_type
        assert calls == ["history", "metadata"]

        # Repeated history retrieval should use the existing cache.
        core.fetch_history(ticker, "6mo")
        assert calls == ["history", "metadata"]

    finally:
        core.fetch_history.cache_clear()


def test_history_survives_metadata_failure(monkeypatch):
    import pandas as pd

    core.fetch_history.cache_clear()

    history = pd.DataFrame(
        {"Close": [100.0, 105.0]},
        index=pd.date_range("2025-01-01", periods=2),
    )

    class T:
        def history(self, period):
            return history.copy()

        def get_history_metadata(self):
            raise RuntimeError("Metadata unavailable")

    monkeypatch.setattr(core.yf, "Ticker", lambda t: T())

    try:
        result = core.fetch_history("SLV", "6mo")

        pd.testing.assert_frame_equal(result, history)
        assert core.get_cached_asset_type("SLV") == ""

    finally:
        core.fetch_history.cache_clear()

@pytest.mark.parametrize("ticker", ["SLV", "GLD", "SPY", "QQQ"])
def test_earnings_skip_confirmed_etfs(monkeypatch, ticker):
    core._earnings_dates.cache_clear()
    core.remember_asset_type(ticker, "ETF")

    calls = []

    def unexpected_ticker(symbol):
        calls.append(symbol)
        raise AssertionError("Unexpected Yahoo earnings request")

    monkeypatch.setattr(core.yf, "Ticker", unexpected_ticker)

    try:
        result = core.get_next_earnings_date(ticker)

        assert calls == []
        assert result == ""

    finally:
        core._earnings_dates.cache_clear()


def test_confirmed_etf_overrides_cached_earnings(monkeypatch):
    from datetime import date, timedelta

    core._earnings_dates.cache_clear()

    future_date = date.today() + timedelta(days=30)
    calls = []

    class T:
        @property
        def calendar(self):
            calls.append("calendar")
            return {"Earnings Date": [future_date]}

    monkeypatch.setattr(core.yf, "Ticker", lambda t: T())

    try:
        # Initially, the instrument classification is unknown.
        assert core.get_cached_asset_type("SLV") == ""

        # Simulate a previously cached earnings result.
        assert core.get_next_earnings_date("SLV") == (
            future_date.isoformat()
        )

        # Classification becomes available later.
        core.remember_asset_type("SLV", "ETF")

        # Confirmed classification must override cached earnings.
        assert core.get_next_earnings_date("SLV") == ""
        assert calls == ["calendar"]

    finally:
        core._earnings_dates.cache_clear()