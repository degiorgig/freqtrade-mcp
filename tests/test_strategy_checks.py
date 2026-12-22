"""Static checking contracts. No test imports or executes submitted strategies."""

import pytest

from freqtrade_mcp.exceptions import ValidationError
from freqtrade_mcp.strategy_checks import check_strategy

SOURCE = """
from freqtrade.strategy import IStrategy as Base
raise RuntimeError("must not execute")
class Example(Base):
    INTERFACE_VERSION = 3
    def populate_indicators(self, df, metadata):
        return df
    def populate_entry_trend(self, df, metadata):
        return df
    def populate_exit_trend(self, df, metadata):
        return df
"""


@pytest.fixture(autouse=True)
def interface(monkeypatch: pytest.MonkeyPatch) -> None:
    class Strategy:
        INTERFACE_VERSION = 3

        def populate_indicators(self, dataframe, metadata):
            pass

        populate_entry_trend = populate_exit_trend = populate_indicators

        def custom_stoploss(self, pair, after_fill, **kwargs):
            pass

    monkeypatch.setattr("freqtrade_mcp.strategy_checks.get_istrategy_class", lambda: Strategy)


def test_valid_without_execution():
    assert check_strategy(SOURCE, None, "validate")["findings"] == []
    assert check_strategy(
        SOURCE + "    def custom_stoploss(self,pair,**kwargs): pass", None, "compatibility"
    )["valid"]


def test_multiple_classes():
    source = SOURCE + "class Other(IStrategy): pass"
    with pytest.raises(ValidationError, match="class_name"):
        check_strategy(source, None, "validate")
    assert check_strategy(source, "Example", "validate")["valid"]
    assert not check_strategy(source, "Other", "validate")["valid"]


def test_invalid_inputs():
    for source in ("", "x" * 100001, "class NoBase: pass"):
        with pytest.raises(ValidationError):
            check_strategy(source, None, "validate")
    result = check_strategy("class Example(:", None, "validate")
    assert not result["valid"] and result["findings"][0]["code"] == "syntax"


@pytest.mark.parametrize(
    ("method", "code"),
    [
        ("def populate_indicators(self, df): return df", "signature"),
        ("def populate_entry_trend(self, df, metadata, *, extra): return df", "signature"),
        ("def populate_indicators(self, df, metadata): return None", "missing_return"),
        (
            "def populate_indicators(self, df, metadata):\n        def helper(): return df",
            "missing_return",
        ),
        ("async def populate_exit_trend(self, df, metadata): return df", "method_kind"),
        ("def custom_stoploss(self, pair): pass", "kwargs"),
        ("def custom_stoploss(self, other, **kwargs): pass", "signature"),
        ("def custom_sell(self): pass", "legacy_callback"),
        ("INTERFACE_VERSION: int = 2", "interface_version"),
        ("def adjust_order_price(self): pass", "unsupported_callback"),
        (
            "def adjust_order_price(self): pass\n    def adjust_entry_price(self): pass",
            "conflicting_price_callbacks",
        ),
    ],
)
def test_findings(method, code):
    result = check_strategy(SOURCE + "    " + method, None, "validate")
    assert any(f["code"] == code and f["line"] > 0 for f in result["findings"])


def test_duplicate_definition():
    result = check_strategy(
        SOURCE + "    def populate_indicators(self, df, metadata): return df", None, "validate"
    )
    assert not result["valid"] and result["findings"][0]["code"] == "duplicate_method"


def test_lookahead_and_allowed_contexts():
    source = (
        SOURCE
        + """
    def populate_features(self, df):
        df.shift(periods=-1)
        df.iloc[-1, 2]
        df.rolling(3,center=True)
        df["close"].mean()
        df.bfill()
        df.shift(1)
        df["close"].rolling(5).max()
    def custom_exit(self):
        df.iloc[-1]
    def set_freqai_targets(self):
        df.shift(-2)
"""
    )
    result = check_strategy(source, None, "analyze")
    assert result["warning_count"] == 5
    assert [f["code"] for f in result["findings"]] == [
        "negative_periods",
        "absolute_row",
        "centered_window",
        "global_aggregate",
        "backfill",
    ]


def test_limit():
    result = check_strategy(
        SOURCE.replace("return df", "df.shift(-2); " * 60 + "return df", 1), None, "analyze"
    )
    assert result["truncated"] and len(result["findings"]) == 50


def test_dataframe_boolean():
    source = SOURCE.replace("return df", 'return df["close"] > 0 and df["volume"] > 0', 1)
    result = check_strategy(source, None, "analyze")
    assert result["findings"][0]["code"] == "series_boolean"
