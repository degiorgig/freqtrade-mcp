"""Schema, metadata and health checks, including failed capabilities."""

import json
from importlib.metadata import version

import pytest

from freqtrade_mcp import diagnostics
from freqtrade_mcp.diagnostics import health_check, indicator_info, method_source, validate_config
from freqtrade_mcp.docs import _discover_docs_path
from freqtrade_mcp.exceptions import IntrospectionError, MethodNotFoundError, ValidationError


def test_redacted_and_bounded(monkeypatch):
    schema = {
        "properties": {"exchange": {"type": "object", "properties": {"key": {"type": "integer"}}}},
        "required": ["exchange"],
    }
    monkeypatch.setattr(diagnostics, "load_config_schema", lambda: schema)
    config = {"exchange": {"key": "private-value"}, "custom_flag": True}
    result = validate_config(config, "fragment")
    assert not result["valid"]
    assert "private-value" not in json.dumps(result)
    assert result["errors"] == [
        {"path": ["exchange", "key"], "rule": "type", "expected": "integer"}
    ]
    assert result["unknown_keys"] == ["custom_flag"]
    assert schema["required"] == ["exchange"]
    assert config["exchange"]["key"] == "private-value"
    assert validate_config({str(k): 0 for k in range(51)}, "fragment")["truncated"]
    for invalid in ({"value": float("nan")}, {"value": "a" * 100001}):
        with pytest.raises(ValidationError):
            validate_config(invalid, "fragment")


def test_real_profiles():
    pytest.importorskip("freqtrade.config_schema.config_schema")
    minimal = {
        "exchange": {"name": "demo"},
        "dry_run": True,
        "dataformat_ohlcv": "feather",
        "dataformat_trades": "feather",
    }
    assert validate_config(minimal, "minimal")["valid"]
    for mode in ("trade", "backtest"):
        result = validate_config(minimal, mode)
        assert not result["valid"] and "stake_currency" in result["errors"][0]["missing"]
    assert not validate_config({"exchange": {}}, "fragment")["valid"]
    assert not validate_config({"stoploss": 0}, "fragment")["valid"]
    assert validate_config({"stoploss": -0.1}, "fragment")["valid"]


def test_indicator():
    pytest.importorskip("talib")
    info = indicator_info("macd")
    assert info["output_names"] == ["macd", "macdsignal", "macdhist"]
    assert info["lookback"] > 0
    with pytest.raises(ValidationError):
        indicator_info("nothing")


def test_source_pages():
    pytest.importorskip("freqtrade.strategy.interface")
    first = method_source("custom_stoploss", 0, 70)
    second = method_source("custom_stoploss", first["next_offset"], 20000)
    assert second["next_offset"] is None
    assert (
        first["source"] + second["source"] == method_source("custom_stoploss", 0, 20000)["source"]
    )
    assert "custom_stoploss" in first["source"]
    for name in ("__init__", "not_a_method", "INTERFACE_VERSION"):
        with pytest.raises(MethodNotFoundError):
            method_source(name, 0, 100)
    with pytest.raises(ValidationError):
        method_source("../private", 0, 100)


def test_missing_dependencies(monkeypatch):
    def missing(*args):
        raise ImportError("sensitive-path")

    monkeypatch.setattr(diagnostics, "import_module", missing)
    monkeypatch.setattr(diagnostics, "get_istrategy_class", missing)
    monkeypatch.delenv("FREQTRADE_DOCS_PATH", raising=False)
    with pytest.raises(IntrospectionError):
        indicator_info("macd")
    health = health_check()
    assert "sensitive-path" not in str(health)
    assert health["status"] == "degraded"
    assert health["checks"]["docs"] == "missing"
    assert health["checks"]["strategy"] == "ImportError"


def test_local_version_selection(monkeypatch, fake_docs_dir, tmp_path):
    installed = version("freqtrade")
    monkeypatch.setenv("FREQTRADE_DOCS_PATH", str(fake_docs_dir))
    monkeypatch.setattr("freqtrade_mcp.docs.sys.prefix", str(tmp_path))
    assert health_check()["checks"]["docs"] == "unknown_version"
    marker = tmp_path / "freqtrade" / "__init__.py"
    marker.parent.mkdir()
    marker.write_text('__version__ = "2026.7-dev"\nraise RuntimeError()')
    assert health_check()["checks"]["docs"] == "mismatch"
    release = tmp_path / "share" / f"freqtrade-{installed}"
    (release / "freqtrade").mkdir(parents=True)
    (release / "freqtrade" / "__init__.py").write_text(f'__version__ = "{installed}"')
    (release / "docs").mkdir()
    (release / "docs" / "index.md").write_text("# Matched")
    assert _discover_docs_path() == (release / "docs").resolve()
    assert health_check()["checks"]["docs"] == "ok"
