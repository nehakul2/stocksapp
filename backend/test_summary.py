import pytest
import core


@pytest.fixture(autouse=True)
def clear_summary_cache():
    core.get_stock_summary.cache_clear()
    yield
    core.get_stock_summary.cache_clear()


def test_stock_summary_preserves_equity_metadata(monkeypatch):
    class T:
        info = {
            "currentPrice": 150.0,
            "fiftyTwoWeekHigh": 180.0,
            "fiftyTwoWeekLow": 100.0,
            "longName": "Walmart Inc.",
            "currency": "USD",
            "fullExchangeName": "NYSE",
            "marketState": "PRE",
            "preMarketPrice": 152.0,
            "preMarketChangePercent": 1.33,
        }

    monkeypatch.setattr(core.yf, "Ticker", lambda t: T())

    result = core.get_stock_summary("WMT")

    assert result["ticker"] == "WMT"
    assert result["name"] == "Walmart Inc."
    assert result["price"] == 150.0
    assert result["high_52wk"] == 180.0
    assert result["low_52wk"] == 100.0
    assert result["currency"] == "USD"
    assert result["exchange"] == "NYSE"
    assert result["market_state"] == "PRE"
    assert result["pre_market_price"] == 152.0
    assert result["pre_market_change_pct"] == 1.33
    assert result["post_market_price"] is None

def test_stock_summary_falls_back_to_fast_info(monkeypatch):
    class T:
        @property
        def info(self):
            raise RuntimeError("Yahoo quoteSummary unavailable")

        fast_info = {
            "lastPrice": 2650.0,
            "yearHigh": 2800.0,
            "yearLow": 2000.0,
            "currency": "USD",
            "exchange": "COMEX",
        }

        def history(self, **kwargs):
            pytest.fail("History fallback should not be needed")

    monkeypatch.setattr(core.yf, "Ticker", lambda t: T())

    result = core.get_stock_summary("GC=F")

    assert result["ticker"] == "GC=F"
    assert result["name"] == "GC=F"
    assert result["price"] == 2650.0
    assert result["high_52wk"] == 2800.0
    assert result["low_52wk"] == 2000.0
    assert result["currency"] == "USD"
    assert result["exchange"] == "COMEX"
    assert result["market_state"] == ""
    assert result["pre_market_price"] is None
    assert result["post_market_price"] is None

def test_stock_summary_falls_back_to_history(monkeypatch):
    import pandas as pd

    class T:
        @property
        def info(self):
            raise RuntimeError("Yahoo info unavailable")

        @property
        def fast_info(self):
            raise RuntimeError("Yahoo fast_info unavailable")

        def history(self, period):
            assert period == "1y"

            return pd.DataFrame(
                {
                    "Close": [100.0, 110.0, 120.0],
                    "High": [105.0, 115.0, 125.0],
                    "Low": [95.0, 105.0, 115.0],
                },
                index=pd.date_range("2025-01-01", periods=3),
            )

    monkeypatch.setattr(core.yf, "Ticker", lambda t: T())

    result = core.get_stock_summary("^GSPC")

    assert result["ticker"] == "^GSPC"
    assert result["name"] == "^GSPC"
    assert result["price"] == 120.0
    assert result["high_52wk"] == 125.0
    assert result["low_52wk"] == 95.0
    assert result["currency"] == ""
    assert result["exchange"] == ""
    assert result["pre_market_price"] is None
    assert result["post_market_price"] is None

def test_stock_summary_raises_when_all_sources_fail(monkeypatch):
    class T:
        @property
        def info(self):
            raise RuntimeError("Yahoo info unavailable")

        @property
        def fast_info(self):
            raise RuntimeError("Yahoo fast_info unavailable")

        def history(self, period):
            raise RuntimeError("Yahoo history unavailable")

    monkeypatch.setattr(core.yf, "Ticker", lambda t: T())

    with pytest.raises(ValueError, match="Couldn't load data"):
        core.get_stock_summary("GC=F")

@pytest.mark.parametrize("ticker, name, exchange", [
    ("^GSPC", "S&P 500", "SNP"),
    ("^DJI", "Dow Jones Industrial Average", "DJI"),
    ("^IXIC", "NASDAQ Composite", "Nasdaq GIDS"),
    ("GC=F", "Gold Futures", "COMEX"),
    ("SI=F", "Silver Futures", "COMEX"),
])
def test_summary_skips_info_for_indices_and_futures(
    monkeypatch, ticker, name, exchange
):
    calls = []

    class T:
        @property
        def info(self):
            calls.append("info")
            raise AssertionError("Unexpected info request")

        fast_info = {
            "lastPrice": 120.0,
            "yearHigh": 150.0,
            "yearLow": 90.0,
            "currency": "USD",
            "exchange": exchange,
        }

        def get_history_metadata(self):
            return {
                "longName": name if ticker.startswith("^") else None,
                "shortName": name,
                "currency": "USD",
                "fullExchangeName": exchange,
            }

        def history(self, **kwargs):
            pytest.fail("History fallback should not be needed")

    monkeypatch.setattr(core.yf, "Ticker", lambda t: T())

    result = core.get_stock_summary(ticker)

    assert calls == []
    assert result["ticker"] == ticker
    assert result["name"] == name
    assert result["price"] == 120.0
    assert result["high_52wk"] == 150.0
    assert result["low_52wk"] == 90.0
    assert result["currency"] == "USD"
    assert result["exchange"] == exchange
    assert result["pre_market_price"] is None
    assert result["post_market_price"] is None