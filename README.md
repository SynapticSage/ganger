<img src=assets/logo.png width=65%>
<!-- # Ganger - GitHub Ranger -->

**Created**: 2025-11-07
**Version**: 0.1.0

A terminal-based file manager for GitHub starred repositories, inspired by ranger. Navigate, organize, and manage GitHub stars with vim-like keybindings and a multi-pane interface.

## Features

- **Dual Interface**: TUI (Textual) and MCP (Model Context Protocol) server
- **Miller Columns**: Three-column ranger-style view (folders | repos | README preview)
- **Virtual Folders**: curated lists, rule folders that match repos by topic or language, and hybrids of the two
- **Auto-categorization**: sorts repos into rule folders by language and topic
- **Vim Keybindings**: `hjkl` and `gg` navigation, `Space` to mark, `dd`/`yy`/`pp` to cut, copy and paste between folders
- **Command line**: `:refresh`, `:cache`, `:stats`, `:auto`, `:rate`, `:help`, `:q`
- **Smart Caching**: SQLite cache for offline browsing and fewer API calls
- **Authentication**: Personal Access Token, or OAuth device flow when an OAuth app client id is configured

Several advertised keys and commands (visual mode, `:sort`, `:filter`, `:export`, `gb`, `gs`, …)
are not wired yet; the app says "not yet implemented" when you use one. See
[docs/keyboard-shortcuts.md](docs/keyboard-shortcuts.md) for what works today.

## Installation

### Prerequisites

- Python 3.10 or higher
- Poetry (for dependency management)
- GitHub account

### Install with Poetry

```bash
# Clone the repository
git clone https://github.com/synapticsage/ganger.git
cd ganger

# Install dependencies
poetry install

# Run authentication setup
poetry run ganger auth

# Start the TUI (`ganger` alone does the same as `ganger tui`)
poetry run ganger

# Or start the MCP server
poetry run ganger mcp
```

`poetry run` works on every Poetry version; `poetry shell` needs a plugin on Poetry 2.

## Quick Start

### Authentication

Ganger looks for credentials in this order:

1. The `GITHUB_TOKEN` environment variable (a Personal Access Token):
   ```bash
   export GITHUB_TOKEN=your_token_here
   ganger
   ```
2. A saved token in `~/.config/ganger/token.json`, written by `ganger auth`.
3. The OAuth device flow, only if `GITHUB_OAUTH_CLIENT_ID` is set to the client id of a
   GitHub OAuth app you registered.
4. Otherwise `ganger auth` prompts you to paste a Personal Access Token and saves it.

```bash
ganger auth      # set up and save credentials
ganger status    # show authentication status
ganger logout    # remove the saved token
```

The TUI's OAuth flow does not show the device code yet, so set up credentials with
`ganger auth` or `GITHUB_TOKEN` before starting the TUI.

### MCP Server

The MCP server allows LLM agents to orchestrate GitHub star management:

```bash
# Start MCP server
ganger mcp

```

It exposes 16 tools:

| Area | Tools |
|---|---|
| Stars | `list_starred_repos`, `get_repo_details` (includes the README), `star_repository`, `unstar_repository`, `search_repositories` |
| Folders | `list_folders` (with `parent_id` and `path` for nested folders), `create_virtual_folder`, `delete_virtual_folder`, `get_folder_repos`, `add_repo_to_folder`, `remove_repo_from_folder`, `move_repo_to_folder` |
| Organizing | `auto_categorize_all`, `suggest_folders_for_repo`, `get_folder_stats`, `get_cache_stats` |

Read tools report how fresh their cached data is. Known limits: results are plain text
rather than JSON, user tags have no tools yet, and errors are not flagged as MCP errors.
These are tracked in [ROADMAP.md](ROADMAP.md).

## Configuration

Configuration file: `~/.config/ganger/config.yaml`

See `config/config.yaml` for default settings and available options.

The cache lives at `~/.cache/ganger/ganger.db`. Besides cached GitHub data, it holds your
virtual folders, folder memberships and user tags, and it is the only copy of them, so
back it up before deleting the cache directory.

## Project Status

- **Backend (done, tested):** GitHub client (GraphQL with incremental sync), versioned SQLite
  cache (schema v4), folder kinds, user tags, nested folders (data model), auto-categorization.
- **MCP server (working):** the 16 tools above.
- **TUI (partly wired):** the three columns, README preview, navigation, marks, cut/copy/paste,
  folder create and delete, search, and seven `:` commands work. Visual mode, undo/redo,
  sorting, filtering, export, the `g` GitHub actions and showing nested folders are still to come.

[ROADMAP.md](ROADMAP.md) is the live plan and records what has shipped.

## Architecture

Ganger uses a clean service layer architecture that both the TUI and MCP interfaces consume:

```
src/ganger/
├── cli.py             # `ganger` command (auth, tui, mcp, status, logout)
├── config/
│   └── settings.py
├── core/              # Business logic (shared by TUI and MCP)
│   ├── auth.py
│   ├── cache.py           # SQLite cache, schema migrations, folders, tags
│   ├── data_loader.py     # incremental star sync
│   ├── folder_manager.py
│   ├── folder_tree.py     # pure helpers for nested folders
│   ├── github_client.py
│   └── models.py
├── mcp/               # MCP server interface
│   ├── server.py
│   └── tools.py
├── tui/               # Textual interface
│   ├── app.py
│   ├── commands/          # `:` command handlers
│   ├── keybindings.py
│   └── ui/                # miller columns, preview, overlays, modals
└── utils/
    └── rate_limiter.py
```

## Development

### Run Tests

```bash
poetry run pytest
```

Always go through `poetry run`: a bare `pytest` may pick up a system Python with a different
Textual version and test against the wrong runtime.

### Code Quality

```bash
# Format code
poetry run black src/ tests/

# Lint
poetry run ruff check src/ tests/

# Type checking
poetry run mypy src/
```

## License

MIT

## Credits

- Inspired by [ranger](https://github.com/ranger/ranger) file manager
- Architecture patterns from yanger, its sibling project for YouTube playlists
- Built with [Textual](https://github.com/Textualize/textual) and [MCP](https://modelcontextprotocol.io)
