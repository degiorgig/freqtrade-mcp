"""End-to-end test of the installed console script over MCP stdio."""

import asyncio
import json
import sysconfig
from pathlib import Path

import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

pytestmark = pytest.mark.integration
pytest.importorskip("freqtrade.strategy.interface")


async def test_stdio_all_tools(fake_docs_dir):
    executable = str(Path(sysconfig.get_path("scripts")) / "freqtrade-mcp")
    srv = StdioServerParameters(
        command=executable,
        args=[],
        env={"FREQTRADE_DOCS_PATH": str(fake_docs_dir)},
        cwd=str(fake_docs_dir.parent),
    )
    async with asyncio.timeout(60), stdio_client(srv) as (r, w), ClientSession(r, w) as session:
        hello = await session.initialize()
        assert hello.serverInfo.name == "freqtrade-mcp"
        found = {t.name for t in (await session.list_tools()).tools}

        seen = set()

        async def call(tool, **args):
            name = "freqtrade_" + tool
            result = await session.call_tool(name, args)
            assert not result.isError, (name, result.content[0].text[:300])
            obj = result.structuredContent
            if obj is None:
                items = [json.loads(c.text) for c in result.content]
                obj = items[0] if len(items) == 1 else items
            if isinstance(obj, dict) and "result" in obj:
                obj = obj["result"]
            assert obj and not (isinstance(obj, dict) and "error" in obj), (name, obj)
            seen.add(name)

            return obj

        version = await call("get_version_info")

        methods = await call("list_strategy_methods")
        assert any(m["name"] == "custom_stoploss" for m in methods)
        method = await call("get_method_signature", method_name="custom_stoploss")
        assert "current_profit" in [p["name"] for p in method["parameters"]]
        cls = await call("get_class_info", class_path="freqtrade.strategy.interface.IStrategy")
        assert cls["name"] == "IStrategy"
        enums = await call("list_enums")
        e = next(x for x in enums if x["name"] == "TradingMode")
        detail = await call("get_enum_values", enum_path=e["module"] + "." + e["name"])
        assert any(m["name"] == "FUTURES" for m in detail["members"])
        hits = await call("search_codebase", query="^IStrategy$")
        assert any(m["name"] == "IStrategy" for m in hits["matches"])
        cb = await call("get_callback_info", callback_name="custom_stoploss")
        assert "current_profit" in cb["signature"]
        cfg = await call("get_config_schema")
        assert "pairlists" in {k["key"] for k in cfg}
        cols = await call("get_dataframe_columns", context="ohlcv")
        assert "volume" in [c["name"] for c in cols]
        docs = await call("list_docs")
        assert any(d["topic"] == "strategy-callbacks" for d in docs)
        await call("search_docs", query="backtesting", max_results=3)
        page = await call("get_doc", topic="strategy-callbacks", max_chars=70)

        assert page["next_offset"] == page["returned_chars"] and page["content"]
        follow = await call(
            "get_doc", topic="strategy-callbacks", offset=page["next_offset"], max_chars=70
        )
        full = await call("get_doc", topic="strategy-callbacks", max_chars=5000)
        assert (
            full["content"].startswith(page["content"] + follow["content"])
            and follow["offset"] == len(page["content"])
            and len(page["content"]) <= 70
        )

        src = """class Demo(IStrategy):
    def populate_indicators(self, df, metadata): return df.shift(-1)
    def populate_entry_trend(self, df, metadata): return df
    def populate_exit_trend(self, df, metadata): return df
"""
        assert (await call("validate_strategy", source=src))["valid"]
        assert (await call("check_compatibility", source=src))["findings"] == []
        assert (await call("analyze_strategy", source=src))["findings"][0][
            "code"
        ] == "negative_periods"
        assert not (await call("validate_config", config={"stoploss": 0.1}, mode="fragment"))[
            "valid"
        ]
        assert (
            "custom_roi" in (await call("get_method_source", method_name="custom_roi"))["source"]
        )
        assert (await call("get_indicator_info", name="rsi"))["parameters"]["timeperiod"] == 14
        health = await call("health_check")
        assert (
            health["checks"]["strategy"] == "ok"
            and health["freqtrade_version"] == version["freqtrade_version"]
        )

        assert len(found) == 20
        assert all(
            any(m["name"] == n and m["is_callback"] for m in methods)
            for n in (
                "custom_roi",
                "adjust_exit_price",
                "adjust_order_price",
                "check_entry_timeout",
                "check_exit_timeout",
            )
        )
        bad = await session.call_tool("freqtrade_get_dataframe_columns", {"context": "invalid"})
        assert bad.isError
        await session.send_ping()
        assert seen == found, found - seen
