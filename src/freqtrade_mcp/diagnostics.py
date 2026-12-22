"""Local capability checks and read-only queries against installed libraries."""

import inspect
import json
import platform
from importlib import import_module
from importlib.metadata import version
from typing import Any, Literal

from jsonschema import Draft4Validator
from referencing import Registry

from freqtrade_mcp import __version__
from freqtrade_mcp._version_check import check_freqtrade_version
from freqtrade_mcp.docs import _discover_docs_path, docs_version
from freqtrade_mcp.exceptions import IntrospectionError, MethodNotFoundError, ValidationError
from freqtrade_mcp.introspection import get_istrategy_class, load_config_schema
from freqtrade_mcp.validators import validate_identifier

type ConfigMode = Literal["minimal", "trade", "backtest", "fragment"]
_PROFILES = {
    "trade": "SCHEMA_TRADE_REQUIRED",
    "backtest": "SCHEMA_BACKTEST_REQUIRED_FINAL",
    "minimal": "SCHEMA_MINIMAL_REQUIRED",
}


def validate_config(config: dict[str, Any], mode: ConfigMode) -> dict[str, Any]:
    """Check supplied JSON against the installed schema, without echoing its values."""
    try:
        length = len(json.dumps(config, allow_nan=False))
    except (ValueError, RecursionError, TypeError):
        raise ValidationError("Expected a finite JSON object.") from None
    if length > 100_000:
        raise ValidationError("Configuration exceeds 100000 JSON characters.")
    schema = load_config_schema().copy()
    if mode == "fragment":
        schema.pop("required", None)
    else:
        try:
            module = import_module("freqtrade.config_schema.config_schema")
            schema["required"] = getattr(module, _PROFILES[mode])
        except (ImportError, AttributeError) as exc:
            raise IntrospectionError("Required keys unavailable for this profile.") from exc
    # Explicit empty registry prevents retrieval of external references.
    validator = Draft4Validator(schema, registry=Registry())
    errors = []
    for error in validator.iter_errors(config):
        # jsonschema's message includes failing input, potentially API credentials.
        path = list(error.absolute_path)
        issue = {"path": path, "rule": error.validator}
        if error.validator == "required" and isinstance(error.instance, dict):
            issue["missing"] = [k for k in error.validator_value if k not in error.instance]
        elif error.validator in {"type", "enum", "minimum", "maximum", "minLength", "maxLength"}:
            issue["expected"] = error.validator_value
        if issue not in errors:
            errors.append(issue)
            if len(errors) > 50:
                break
    unknown = sorted(config.keys() - schema["properties"].keys())
    return {
        "mode": mode,
        "valid": not errors,
        "errors": errors[:50],
        "unknown_keys": unknown[:50],
        "truncated": len(errors) > 50 or len(unknown) > 50,
    }


def method_source(method_name: str, offset: int, max_chars: int) -> dict[str, Any]:
    """Get one page of a public IStrategy function defined by Freqtrade."""
    validate_identifier(method_name, label="method name")
    method = inspect.getattr_static(get_istrategy_class(), method_name, None)
    if (
        method_name.startswith("_")
        or not inspect.isfunction(method)
        or not method.__module__.startswith("freqtrade.")
    ):
        raise MethodNotFoundError("Expected a public IStrategy method defined in Freqtrade.")
    try:
        lines, first = inspect.getsourcelines(method)
    except (OSError, TypeError):
        raise IntrospectionError("Method source unavailable in this installation.") from None
    source = "".join(lines)
    chunk = source[offset : offset + max_chars]
    end = offset + len(chunk)
    return {
        "name": method_name,
        "module": method.__module__,
        "first_line": first,
        "source": chunk,
        "offset": offset,
        "total_chars": len(source),
        "next_offset": end if end < len(source) else None,
    }


def indicator_info(name: str) -> dict[str, Any]:
    """Read TA-Lib's function metadata without computing an indicator."""
    name = validate_identifier(name, label="indicator").upper()
    try:
        talib = import_module("talib")
        abstract = import_module("talib.abstract")
    except (ImportError, OSError):
        raise IntrospectionError("TA-Lib is unavailable in this environment.") from None
    if name not in talib.get_functions():
        raise ValidationError("Unknown TA-Lib indicator.")
    function = abstract.Function(name)
    info = dict(function.info)
    info["lookback"] = function.lookback
    return info


def health_check() -> dict[str, Any]:
    """Probe live capabilities independently. Never expose local paths or tracebacks."""
    installed = check_freqtrade_version()
    checks: dict[str, str] = {}
    for name, probe in (
        ("strategy", get_istrategy_class),
        ("config", load_config_schema),
        ("talib", lambda: indicator_info("RSI")),
    ):
        try:
            probe()
        except (Exception, SystemExit) as exc:
            checks[name] = type(exc).__name__
        else:
            checks[name] = "ok"
    path = _discover_docs_path()
    release = docs_version(path) if path else None
    checks["docs"] = (
        "missing"
        if not path
        else ("unknown_version" if not release else "ok" if release == installed else "mismatch")
    )
    return {
        "status": "ok" if all(v == "ok" for v in checks.values()) else "degraded",
        "checks": checks,
        "docs_version": release,
        "python_version": platform.python_version(),
        "freqtrade_version": installed,
        "mcp_server_version": __version__,
        "mcp_sdk_version": version("mcp"),
    }
