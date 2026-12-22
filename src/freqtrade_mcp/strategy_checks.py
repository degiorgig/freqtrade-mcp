"""Bounded static checks on submitted Python text. Never load strategy modules."""

import ast
import inspect
from collections.abc import Iterator
from typing import Any, Literal

from freqtrade_mcp._version_check import check_freqtrade_version
from freqtrade_mcp.constants import STRATEGY_CALLBACKS
from freqtrade_mcp.exceptions import ValidationError
from freqtrade_mcp.introspection import get_istrategy_class

MAX_SOURCE = 100_000
MAX_FINDINGS = 50
_REQUIRED = ("populate_indicators", "populate_entry_trend", "populate_exit_trend")
_REPLACEMENTS = {
    "populate_buy_trend": "populate_entry_trend",
    "populate_sell_trend": "populate_exit_trend",
    "check_buy_timeout": "check_entry_timeout",
    "check_sell_timeout": "check_exit_timeout",
    "custom_sell": "custom_exit",
}
type Method = ast.FunctionDef | ast.AsyncFunctionDef
type Finding = dict[str, Any]


def _finding(
    node: ast.stmt | ast.expr, code: str, message: str, severity: str = "warning"
) -> Finding:
    return {"line": node.lineno, "code": code, "message": message, "severity": severity}


def _select(tree: ast.Module, name: str | None) -> ast.ClassDef:
    aliases = {"IStrategy"}
    for statement in tree.body:
        if isinstance(statement, ast.ImportFrom) and (statement.module or "").startswith(
            "freqtrade"
        ):
            aliases.update(a.asname or a.name for a in statement.names if a.name == "IStrategy")
    classes = [
        node
        for node in tree.body
        if isinstance(node, ast.ClassDef)
        and (name is None or node.name == name)
        and any(
            (isinstance(base, ast.Name) and base.id in aliases)
            or (isinstance(base, ast.Attribute) and base.attr == "IStrategy")
            for base in node.bases
        )
    ]
    if len(classes) != 1:
        raise ValidationError("Expected one direct IStrategy subclass. Select it with class_name.")
    return classes[0]


def _signature_errors(method: Method, original: Any) -> Iterator[Finding]:
    """Check callability using the positional and keyword conventions of IStrategy."""
    args = method.args
    positional = [*args.posonlyargs, *args.args]
    expected = list(inspect.signature(original).parameters.values())[1:]
    named = {p.arg for p in args.args + args.kwonlyargs}
    required = {p.arg for p in positional[: len(positional) - len(args.defaults)]}
    required.update(
        p.arg for p, d in zip(args.kwonlyargs, args.kw_defaults, strict=True) if d is None
    )
    count = 1
    keywords = set()
    if (
        method.name.startswith(("populate_", "feature_engineering_"))
        or method.name == "set_freqai_targets"
    ):
        count += sum(p.kind == p.POSITIONAL_OR_KEYWORD for p in expected)
    else:
        keywords = {p.name for p in expected if p.kind != p.VAR_KEYWORD}
        if method.name == "custom_stoploss" and "after_fill" not in named:
            keywords.discard("after_fill")
    bound = {p.arg for p in positional[:count]}
    if (
        (len(positional) < count and not args.vararg)
        or (bound & keywords)
        or (required & {p.arg for p in args.posonlyargs[count:]})
        or (required - bound - keywords)
        or (keywords - named and not args.kwarg)
    ):
        yield _finding(
            method, "signature", f"Check {method.name}{inspect.signature(original)}", "error"
        )
    if not args.kwarg and any(p.kind == p.VAR_KEYWORD for p in expected):
        yield _finding(
            method, "kwargs", f"Accept **kwargs in {method.name} for additional arguments."
        )


def _compatibility(cls: ast.ClassDef, methods: dict[str, Method]) -> Iterator[Finding]:
    interface = get_istrategy_class()
    for node in cls.body:
        if isinstance(node, (ast.Assign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            if any(isinstance(t, ast.Name) and t.id == "INTERFACE_VERSION" for t in targets):
                if (
                    isinstance(node.value, ast.Constant)
                    and node.value.value != interface.INTERFACE_VERSION
                ):
                    yield _finding(
                        node,
                        "interface_version",
                        f"Installed interface is v{interface.INTERFACE_VERSION}.",
                    )
    if (
        "adjust_order_price" in methods
        and {"adjust_entry_price", "adjust_exit_price"} & methods.keys()
    ):
        yield _finding(
            methods["adjust_order_price"],
            "conflicting_price_callbacks",
            "Use either adjust_order_price or separate entry/exit price callbacks.",
            "error",
        )
    for name, method in methods.items():
        if name in _REPLACEMENTS:
            yield _finding(method, "legacy_callback", f"Migrate {name} to {_REPLACEMENTS[name]}.")
        if name in STRATEGY_CALLBACKS:
            original = getattr(interface, name, None)
            if original is None:
                yield _finding(
                    method, "unsupported_callback", f"{name} is absent from installed IStrategy."
                )
            elif isinstance(method, ast.AsyncFunctionDef) or any(
                isinstance(d, ast.Name) and d.id in {"classmethod", "staticmethod"}
                for d in method.decorator_list
            ):
                yield _finding(
                    method,
                    "method_kind",
                    f"{name} must be a synchronous instance method.",
                    "error",
                )
            else:
                yield from _signature_errors(method, original)


def _negative(expr: ast.expr | None) -> bool:
    return (
        isinstance(expr, ast.UnaryOp)
        and isinstance(expr.op, ast.USub)
        and isinstance(expr.operand, ast.Constant)
        and isinstance(expr.operand.value, (float, int))
        and expr.operand.value > 0
    )


def _risks(method: Method) -> Iterator[Finding]:
    """Look for common non-causal operations only where the full dataframe is visible."""
    if not method.name.startswith(("populate_", "feature_engineering_", "set_freqai_targets")):
        return
    for node in ast.walk(method):
        if isinstance(node, ast.BoolOp) and any(
            isinstance(value, ast.Compare) and isinstance(value.left, ast.Subscript)
            for value in node.values
        ):
            yield _finding(
                node,
                "series_boolean",
                "For Series comparisons use parenthesized conditions with & or |.",
            )
        if isinstance(node, ast.Subscript) and isinstance(node.value, ast.Attribute):
            row = (
                node.slice.elts[0]
                if isinstance(node.slice, ast.Tuple) and node.slice.elts
                else node.slice
            )
            if node.value.attr in {"iloc", "iat"} and _negative(row):
                yield _finding(
                    node, "absolute_row", "A row from the end can expose future candles."
                )
        if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
            continue
        op = node.func.attr
        options = {k.arg: k.value for k in node.keywords}
        if (
            op in {"shift", "diff", "pct_change"}
            and _negative(node.args[0] if node.args else options.get("periods"))
            and method.name != "set_freqai_targets"
        ):
            yield _finding(
                node, "negative_periods", f"{op} with negative periods can read future rows."
            )
        if (
            op == "rolling"
            and isinstance(center := options.get("center"), ast.Constant)
            and center.value is True
        ):
            yield _finding(
                node, "centered_window", "A centered window can include future candles."
            )
        if op == "bfill":
            yield _finding(node, "backfill", "Backfilling can copy future data into earlier rows.")
        if op in {"max", "min", "mean", "median", "std"} and isinstance(
            node.func.value, ast.Subscript
        ):
            yield _finding(
                node, "global_aggregate", f"Check whether {op} needs a trailing window."
            )


def _returns_value(method: Method) -> bool:
    """Ignore returns inside nested helpers and explicit return None."""
    pending: list[ast.AST] = list(method.body)
    while pending:
        node = pending.pop()
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            continue
        if isinstance(node, ast.Return) and node.value is not None:
            if not isinstance(node.value, ast.Constant) or node.value.value is not None:
                return True
        pending.extend(ast.iter_child_nodes(node))
    return False


def check_strategy(
    source: str, class_name: str | None, mode: Literal["validate", "compatibility", "analyze"]
) -> dict[str, Any]:
    """Report static findings without importing or evaluating user code."""
    if not 0 < len(source) <= MAX_SOURCE:
        raise ValidationError("Expected 1 to 100000 characters of strategy source.")
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError, RecursionError, OverflowError) as exc:
        return {
            "valid": False,
            "findings": [
                {
                    "line": getattr(exc, "lineno", None),
                    "code": "syntax",
                    "severity": "error",
                    "message": "Cannot parse strategy source.",
                }
            ],
        }
    cls = _select(tree, class_name)
    findings: list[Finding] = []
    methods: dict[str, Method] = {}
    for node in cls.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if node.name in methods:
                findings.append(
                    _finding(
                        node,
                        "duplicate_method",
                        f"{node.name} replaces an earlier method.",
                        "error",
                    )
                )
            methods[node.name] = node
    if mode == "validate":
        for name in _REQUIRED:
            if name not in methods:
                findings.append(
                    _finding(
                        cls, "missing_method", f"Implement {name} for a v3 strategy.", "error"
                    )
                )
            elif not _returns_value(methods[name]):
                findings.append(
                    _finding(
                        methods[name],
                        "missing_return",
                        f"{name} must return a dataframe.",
                        "error",
                    )
                )
    if mode == "analyze":
        for method in methods.values():
            findings.extend(_risks(method))
    else:
        findings.extend(_compatibility(cls, methods))
    findings.sort(key=lambda item: (item["severity"] != "error", item["line"]))
    return {
        "class_name": cls.name,
        "freqtrade_version": check_freqtrade_version(),
        "valid": not any(f["severity"] == "error" for f in findings),
        "warning_count": sum(f["severity"] == "warning" for f in findings),
        "findings": findings[:MAX_FINDINGS],
        "truncated": len(findings) > MAX_FINDINGS,
    }
