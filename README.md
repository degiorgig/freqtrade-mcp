# freqtrade-mcp

> I designed and built this project for my own use. All architectural decisions, tool design, and the security model are my own work. I used Claude Opus as a coding assistant during the development process. This is a research and personal-use project.

A **read-only MCP (Model Context Protocol) server** that provides LLM tools with introspection data about the [Freqtrade](https://www.freqtrade.io/) codebase. Helps LLMs write faster, more reliable Freqtrade strategy code by giving them access to overridable functions, classes, variables, docstrings, type hints, and method signatures from the live Freqtrade installation.

## Disclaimer

**This is a research and personal-use project.** It provides read-only introspection of the Freqtrade codebase to assist LLM-based code generation. It does **NOT** execute trades, access exchange APIs, or manage funds. It is **NOT** financial advice software.

The author(s) accept **NO responsibility or liability** for any direct, indirect, incidental, or consequential damages arising from the use of this software, including but not limited to financial losses from trading strategies developed with its assistance. Use entirely at your own risk. Always backtest thoroughly before deploying any strategy with real capital.

## Usage Philosophy

`freqtrade-mcp` is not meant to replace reading the Freqtrade documentation.

It is a read-only reference layer for LLM agents. The goal is to help agents check the actual docs, public strategy APIs, method signatures, config keys, enums, and DataFrame column references before suggesting code.

Agents should prefer documented public APIs and avoid relying on undocumented Freqtrade internals in strategy code.

## Features

- **Strategy Method Introspection**: List and inspect all overridable IStrategy methods with full signatures, type hints, and docstrings
- **Class Inspection**: Explore any freqtrade class — MRO, attributes, public methods
- **Enum Discovery**: List and inspect all trading-related enums and their values
- **Codebase Search**: Search for classes, functions, constants, and enums by name pattern
- **Callback Details**: Get detailed info about strategy callbacks (bot_start, custom_stoploss, etc.)
- **Config Schema**: Browse the installed freqtrade schema and its descriptions
- **DataFrame Columns**: Discover available DataFrame columns in strategy methods
- **Documentation Access**: Browse, search, and read freqtrade markdown documentation
- **Version Info**: Check installed freqtrade and MCP server versions

## Security

- **Read-only**: No trading, no exchange connections, no side effects
- **Input validation**: Symbol search accepts bounded glob patterns. Submit
  redacted strategy text and JSON objects without credentials.
- **No eval/exec**: Strategy analysis parses text with Python's `ast` module
- **No import side effects in search**: symbol search parses source with `ast`
  rather than importing it, so no third-party module-level code runs
- **Restricted introspection**: Freqtrade APIs and TA-Lib indicator metadata
- **stdio transport**: Local-only, no network exposure

## Requirements

- Python >= 3.13
- freqtrade >= 2026.2
- mcp[cli] >= 1.26.0, < 2.0

## Installation

```bash
pip install freqtrade-mcp-server
```

> **Important:** Install `freqtrade-mcp-server` into the **same environment** as the
> freqtrade version you develop against, so introspection reflects the code you
> actually run. Avoid isolated installs (pipx/uvx): they pull in their own copy of
> freqtrade, and the server would inspect that copy instead of yours.

Or install from source:

```bash
git clone https://github.com/yalcin/freqtrade-mcp.git
cd freqtrade-mcp
pip install -e ".[dev]"
```

## Usage

### Claude Code (CLI)

```bash
claude mcp add freqtrade-mcp \
  -e FREQTRADE_DOCS_PATH=/path/to/freqtrade/docs \
  -- "$(command -v freqtrade-mcp)"
```

### Claude Desktop (macOS / Windows only)

> **Note:** Claude Desktop is not available on Linux. This configuration is based on official documentation but has **not been tested** by the author. If you encounter issues or have corrections, pull requests are welcome.

Add to your `claude_desktop_config.json`:

```json
{
  "mcpServers": {
    "freqtrade": {
      "command": "freqtrade-mcp",
      "args": [],
      "env": {
        "FREQTRADE_MCP_LOG_LEVEL": "INFO",
        "FREQTRADE_DOCS_PATH": "/path/to/freqtrade/docs"
      }
    }
  }
}
```

### OpenAI Codex CLI

Codex CLI is a terminal-based tool that runs on all platforms including Linux.

Add to your `~/.codex/config.toml` (or project-scoped `.codex/config.toml`):

```toml
[mcp_servers.freqtrade]
command = "freqtrade-mcp"
args = []

[mcp_servers.freqtrade.env]
FREQTRADE_MCP_LOG_LEVEL = "INFO"
FREQTRADE_DOCS_PATH = "/path/to/freqtrade/docs"
```

Or via CLI:

```bash
codex mcp add freqtrade-mcp \
  --env FREQTRADE_DOCS_PATH="<FREQTRADE_DOCS_PATH>" \
  -- "$(command -v freqtrade-mcp)"
```

### Codex Desktop App (macOS only)

> **Note:** The Codex desktop app is currently macOS-only (Apple Silicon). Windows and Linux versions are not yet available. This configuration is based on official documentation but has **not been tested** by the author. If you encounter issues or have corrections, pull requests are welcome.

The Codex desktop app shares the same `~/.codex/config.toml` configuration file with the CLI. Use the config shown in the [Codex CLI](#openai-codex-cli) section above — it applies to both.

### Codex IDE Extension (VS Code / Cursor / Windsurf)

> **Note:** Available on macOS and Linux. Windows support is experimental (WSL recommended).

The Codex IDE extension also shares `~/.codex/config.toml` with the CLI and desktop app. Use the same configuration shown in the [Codex CLI](#openai-codex-cli) section. In the extension, you can access MCP settings via the gear menu.

> **Integrations note:** Claude Code (CLI) and Codex CLI configurations have been tested and verified. Claude Desktop, Codex desktop app, and Codex IDE extension configurations are based on official documentation but have **not been tested** by the author. If you encounter issues or have corrections, pull requests are welcome.

### Generic stdio

```bash
FREQTRADE_DOCS_PATH=/path/to/freqtrade/docs freqtrade-mcp
```

## Available Tools

| Tool | Description |
|------|-------------|
| `freqtrade_list_strategy_methods` | List all overridable IStrategy methods |
| `freqtrade_get_method_signature` | Get full signature of a specific method |
| `freqtrade_get_class_info` | Inspect any freqtrade class |
| `freqtrade_list_enums` | List trading-related enums |
| `freqtrade_get_enum_values` | Get values of a specific enum |
| `freqtrade_search_codebase` | Search for symbols by name pattern (statically indexed, no imports) |
| `freqtrade_get_callback_info` | Get detailed callback method info |
| `freqtrade_get_config_schema` | Browse configuration keys |
| `freqtrade_get_dataframe_columns` | List DataFrame columns in strategy methods |
| `freqtrade_get_version_info` | Get version information |
| `freqtrade_list_docs` | List available documentation topics |
| `freqtrade_search_docs` | Full-text search across all documentation |
| `freqtrade_get_doc` | Read a documentation page, or one section of it |
| `freqtrade_validate_strategy` | Check v3 methods, returns, overrides and callback signatures |
| `freqtrade_check_compatibility` | Check declared callbacks, legacy names, conflicts and interface version |
| `freqtrade_analyze_strategy` | Flag possible future data access in vectorized methods |
| `freqtrade_validate_config` | Check a JSON object against the installed Freqtrade schema |
| `freqtrade_get_method_source` | Read public IStrategy source by method name with pagination |
| `freqtrade_get_indicator_info` | Look up TA-Lib inputs, defaults, outputs and lookback |
| `freqtrade_health_check` | Probe installed versions, strategy imports, schema, TA-Lib and docs |

### Checking a strategy

Pass Python text in `source` (up to 100,000 characters). Select a direct
`IStrategy` subclass with `class_name` if there are several. Validation assumes
a self-contained v3 strategy. Inherited implementations, decorators and dynamic
code can affect runtime behavior. A report with `valid: true` can still have
warnings. Inspect `findings` for severity, line and rule, and check `truncated`
when more than 50 issues exist. Negative shifts, centered windows, absolute
row access, backfilling and whole-series aggregates are heuristics. Confirm
findings with Freqtrade's lookahead analysis and backtests.

For a partial configuration, call `freqtrade_validate_config` with
`{"mode":"fragment","config":{"stoploss":-0.1}}`. The default `minimal`
profile and the `trade` and `backtest` profiles apply Freqtrade's required keys
to the supplied object. Provide the effective configuration after merging
defaults. Unknown top-level keys are listed separately. The tool performs
schema checks only, without running the bot or loading files.

## Configuration

### Environment Variables

| Variable | Default | Description |
|----------|---------|-------------|
| `FREQTRADE_DOCS_PATH` | *(not set)* | Path to the freqtrade `docs/` directory for documentation tools |
| `FREQTRADE_MCP_LOG_LEVEL` | `WARNING` | Logging level: `DEBUG`, `INFO`, `WARNING`, `ERROR`, `CRITICAL` |

### Documentation Tools

To enable documentation tools, set `FREQTRADE_DOCS_PATH` to the `docs/` directory of a cloned freqtrade repository:

```bash
export FREQTRADE_DOCS_PATH=/path/to/freqtrade/docs
```

If not set, the server starts normally but documentation tools will return a guidance message instead of content. The documentation is cached with a 1-hour TTL and refreshes automatically.

## Development

For a reproducible development environment, use a dedicated checkout with
`uv`. The project pins Python 3.14 for development and tests both 3.13 and 3.14.

```bash
uv sync --locked --extra dev --managed-python
uv run --locked --extra dev pytest
```

To install matching guides for the locked Freqtrade 2026.6 release, run once
from the project root and configure your MCP client with the absolute docs path.

```bash
git clone --depth 1 --branch 2026.6 --sparse https://github.com/freqtrade/freqtrade.git .venv/share/freqtrade-2026.6
git -C .venv/share/freqtrade-2026.6 sparse-checkout set docs
git -C .venv/share/freqtrade-2026.6 sparse-checkout add --skip-checks freqtrade/__init__.py
export FREQTRADE_DOCS_PATH="$PWD/.venv/share/freqtrade-2026.6/docs"
```

The server reads the adjacent Freqtrade version marker as text. If a configured
checkout has a different version, it prefers a matching local copy under
`<environment>/share/freqtrade-<version>/docs`. Otherwise it keeps the configured
guides and reports the mismatch. Standalone guides have an unknown version.

For development with pip in an existing environment:

```bash
# Install dev dependencies
pip install -e ".[dev]"

# Run tests
pytest

# Run only the smoke tests against a real freqtrade installation
# (skipped automatically when freqtrade is not importable)
pytest -m integration --no-cov

# Lint
ruff check src/ tests/

# Format
ruff format src/ tests/

# Type check
mypy src/
```

## License

[GPLv3](LICENSE)
