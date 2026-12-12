"""Handlers for the `:` command palette.

The keybinding registry owns which commands *exist* (names, syntax, help text);
HANDLERS owns which ones *work*. Each handler is a plain async function taking the
app explicitly, so no app instance is bound into the import-time registry. Chords
will call the same functions with `args=[]`, so every handler keeps its own guards.

Handlers do not catch exceptions: `GangerApp.execute_command` logs and notifies any
that escape.
"""

import asyncio
from collections.abc import Awaitable, Callable
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ..app import GangerApp


# Auth runs once at startup, so new credentials take effect only after a restart.
OFFLINE = "Offline: run 'ganger auth' or set GITHUB_TOKEN, then restart ganger to sync"


async def cmd_quit(app: "GangerApp", args: list[str]) -> None:
    app.exit()


async def cmd_help(app: "GangerApp", args: list[str]) -> None:
    app.action_help()


async def cmd_refresh(app: "GangerApp", args: list[str]) -> None:
    """`:refresh` re-reads the current folder from SQLite; `:refresh all` syncs GitHub."""
    if args == ["all"]:
        if app.api_client is None:
            app.notify(OFFLINE, severity="warning")
            return
        app.notify("Syncing with GitHub...", timeout=2)
        await app.initialize_data(force_refresh=True)
    elif not args:
        if app.current_folder is None:
            app.notify("No folder selected to refresh", severity="warning")
            return
        await app._refresh_current_folder()
        app.notify("Refreshed", timeout=1)
    else:
        app.notify("Usage: :refresh [all]", severity="error")


async def cmd_cache(app: "GangerApp", args: list[str]) -> None:
    sub = args[0] if args else "status"
    if sub == "status":
        if app.cache is None:
            app.notify("Cache not ready", severity="error")
            return
        stats = await app.cache.get_stats()
        app.notify(
            f"Cache: {stats['repos_count']} repos, {stats['folders_count']} folders, "
            f"{stats['metadata_count']} READMEs/metadata; oldest {stats['oldest_cache']}; "
            f"{stats['db_path']}",
            timeout=6,
        )
    elif sub == "clear":
        # Parked: the only clearing methods (invalidate_repos, cleanup_expired) cascade
        # into folder_repos and user_tags, which exist nowhere but this cache.
        app.notify(
            ":cache clear is disabled: clearing the repo cache also deletes every "
            "folder membership and user tag (ON DELETE CASCADE)",
            severity="warning",
            timeout=6,
        )
    else:
        app.notify("Usage: :cache [status]", severity="error")


async def cmd_stats(app: "GangerApp", args: list[str]) -> None:
    if app.cache is None or app.folder_manager is None:
        app.notify("Cache not ready", severity="error")
        return
    totals = await app.cache.get_stats()
    lines = [f"{totals['repos_count']} starred repos, {totals['folders_count']} folders"]
    if app.current_folder is not None:
        s = await app.folder_manager.get_folder_stats(app.current_folder.id)
        lines.append(
            f"{app.current_folder.name}: {s['repo_count']} repos, ★{s['total_stars']}, "
            f"avg ★{s['avg_stars']}, top language {s['top_language'] or 'n/a'}"
        )
    app.notify("\n".join(lines), timeout=6)


async def cmd_auto(app: "GangerApp", args: list[str]) -> None:
    """Auto-categorize every cached starred repo into the rule/hybrid folders.

    Runs even when `behavior.auto_categorize` is off: that setting governs the
    automatic run after a sync, not an explicit request. Known defect (S4): the
    cache's INSERT OR REPLACE downgrades a hybrid folder's manual links.
    """
    if app.cache is None or app.folder_manager is None:
        app.notify("Cache not ready", severity="error")
        return
    # force_refresh ignores the TTL; an expired cache would otherwise return None.
    repos = await app.cache.get_starred_repos(force_refresh=True)
    if not repos:
        app.notify(
            "No starred repos cached yet - run :refresh all first", severity="warning"
        )
        return
    matched = await app.folder_manager.auto_categorize_all(repos)
    await app.load_folders(update_status=False)  # also clears _folder_repos_cache
    if app.current_folder is not None:
        await app._refresh_current_folder()
    app.notify(
        f"Auto-categorized {len(repos)} repos: {sum(matched.values())} matches "
        f"across {len(matched)} rule/hybrid folders",
        timeout=4,
    )


async def cmd_rate(app: "GangerApp", args: list[str]) -> None:
    if app.api_client is None:
        app.notify(OFFLINE, severity="warning")
        return
    # A blocking network call; it reports failure as {"error": ...}, never raises.
    status = await asyncio.to_thread(app.api_client.get_rate_limit_status)
    if "error" in status:
        app.notify(f"Rate limit unavailable: {status['error']}", severity="error")
        return
    app.notify(
        f"GitHub API: {status['remaining']}/{status['limit']} remaining, "
        f"resets {status['reset'] or 'unknown'}",
        timeout=4,
    )


HANDLERS: dict[str, Callable[["GangerApp", list[str]], Awaitable[None]]] = {
    "quit": cmd_quit,
    "help": cmd_help,
    "refresh": cmd_refresh,
    "cache": cmd_cache,
    "stats": cmd_stats,
    "auto": cmd_auto,
    "rate": cmd_rate,
}
