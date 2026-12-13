"""The real GangerApp at startup: what the person sees without pressing anything first.

1. Typing after `:` must be painted on screen. `#command-input` and `#status-bar` both
   dock at the bottom; without a margin the 1-row status bar sits on the input's row
   and paints over the typed text (Input.value fills, nothing shows).
2. The folder selected at startup must show its cached repos. The startup selection
   is index 0, which does not change the folder column's reactive, so no
   FolderSelected fired and the repo column stayed empty until Ctrl+R.
3. A bare `ganger` launches the TUI, as `ganger tui` does.
"""

from datetime import datetime, timezone

import pytest
from click.testing import CliRunner

from ganger import cli as cli_module
from ganger.core.cache import PersistentCache
from ganger.core.models import StarredRepo
from tests.test_folder_creation_modal import OfflineGangerApp, wait_for


def composited_text(app) -> str:
    """What is actually painted, row by row (Input.value is filled even when unseen)."""
    return "\n".join(strip.text for strip in app.screen._compositor.render_strips())


def make_repo(i: int) -> StarredRepo:
    return StarredRepo(
        id=str(i),
        full_name=f"owner/repo{i}",
        name=f"repo{i}",
        owner="owner",
        description="d",
        stars_count=1,
        forks_count=0,
        language="Python",
        topics=[],
        is_archived=False,
        is_private=False,
        starred_at=datetime(2026, 1, i, tzinfo=timezone.utc),
        url=f"https://github.com/owner/repo{i}",
        clone_url=f"https://github.com/owner/repo{i}.git",
    )


@pytest.mark.asyncio
async def test_command_text_is_painted_above_the_status_bar(tmp_path):
    app = OfflineGangerApp(config_dir=tmp_path)
    async with app.run_test(size=(100, 30)) as pilot:
        await wait_for(pilot, lambda: app.folders_loaded)
        await pilot.press("colon", "h", "e", "l", "p")
        await pilot.pause()

        iw = app.command_input.input_widget
        assert iw.value == ":help"
        status = app.query_one("#status-bar").region
        assert iw.region.y + iw.region.height <= status.y, (
            f"input {iw.region} overlaps status bar {status}"
        )
        assert ":help" in composited_text(app), "typed command was not painted"


@pytest.mark.asyncio
async def test_startup_shows_cached_repos_without_refresh(tmp_path):
    cache = PersistentCache(db_path=tmp_path / "cache.db")
    await cache.initialize()
    await cache.set_starred_repos([make_repo(1), make_repo(2)])

    app = OfflineGangerApp(config_dir=tmp_path)
    async with app.run_test() as pilot:
        await wait_for(pilot, lambda: app.folders_loaded)
        await wait_for(pilot, lambda: len(app.miller_view.repo_column.repos) == 2)
        assert app.current_folder.id == "all-stars"
        names = {r.full_name for r in app.miller_view.repo_column.repos}
        assert names == {"owner/repo1", "owner/repo2"}


def test_bare_ganger_launches_tui(monkeypatch):
    launched = []

    async def fake_run_app(config_dir=None):
        launched.append(config_dir)

    monkeypatch.setattr("ganger.tui.app.run_app", fake_run_app)
    result = CliRunner().invoke(cli_module.cli, [])
    assert result.exit_code == 0, result.output
    assert launched == [None]


def test_ganger_help_still_lists_subcommands():
    result = CliRunner().invoke(cli_module.cli, ["--help"])
    assert result.exit_code == 0
    assert "tui" in result.output and "auth" in result.output
