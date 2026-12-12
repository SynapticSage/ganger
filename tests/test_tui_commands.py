"""G1: the `:` command palette, driven through real key presses.

Every behaviour test types `:<command>` + enter into a running app (`run_test()`), so
it exercises the real CommandInput -> execute_command -> HANDLERS path. The app is
backed by a real SQLite cache in tmp_path; only GitHub (`api_client`) is stubbed.
"""

import threading
from datetime import datetime, timezone

import pytest
from ganger.core.cache import PersistentCache
from ganger.core.folder_manager import FolderManager
from ganger.core.models import StarredRepo
from ganger.tui.app import GangerApp
from ganger.tui.commands import HANDLERS
from ganger.tui.keybindings import Command, registry
from ganger.tui.ui.miller_view import MillerView

# Strict asyncio mode: async test classes carry the marker; TestInvariants is sync.


def make_repo(repo_id: str, name: str, stars: int, topics: list) -> StarredRepo:
    return StarredRepo(
        id=repo_id,
        full_name=f"owner/{name}",
        name=name,
        owner="owner",
        description=f"{name} description",
        stars_count=stars,
        forks_count=1,
        language="Python",
        topics=topics,
        is_archived=False,
        is_private=False,
        created_at=datetime(2021, 1, 1, tzinfo=timezone.utc),
        updated_at=datetime(2025, 11, 1, tzinfo=timezone.utc),
        starred_at=datetime(2025, 1, 1, tzinfo=timezone.utc),
        url=f"https://github.com/owner/{name}",
        clone_url=f"https://github.com/owner/{name}.git",
    )


THREE_REPOS = [
    make_repo("1", "big", 5000, ["python"]),
    make_repo("2", "mid", 500, ["python"]),
    make_repo("3", "small", 50, ["python"]),
]


class PaletteApp(GangerApp):
    """The real compose and a real MillerView over a real SQLite cache.

    Skips only the mount-time auth/data load (see InputsGangerApp in test_tui_keys.py).
    """

    CSS_PATH = None

    def __init__(self, tmp_path, repos=()):
        super().__init__(config_dir=tmp_path)
        self._seed = list(repos)
        self.notes = []
        self.initialize_data_calls = []
        self.refresh_folder_calls = 0

    async def on_mount(self, event) -> None:
        event.prevent_default()
        await self.query_one("#loading-message").remove()
        self.miller_view = MillerView(id="miller-view")
        await self.query_one("#main-container").mount(self.miller_view)
        self.cache = PersistentCache(db_path=self.config_dir / "cache.db")
        await self.cache.initialize()
        self.folder_manager = FolderManager(self.cache)
        if self._seed:
            await self.cache.upsert_starred_repos(self._seed)

    def notify(self, message, **kw):
        self.notes.append((str(message), kw.get("severity")))

    async def initialize_data(self, force_refresh=False, lazy=True):
        self.initialize_data_calls.append(force_refresh)

    async def _refresh_current_folder(self):
        self.refresh_folder_calls += 1
        await super()._refresh_current_folder()


async def run_command(pilot, text: str) -> None:
    """Type `text` (e.g. ":cache status") as a user would; the colon opens the input."""
    assert text.startswith(":")
    keys = ["space" if ch == " " else ch for ch in text[1:]]
    await pilot.press("colon", *keys, "enter")
    await pilot.pause()


async def wait_for(pilot, predicate, timeout: float = 2.0) -> None:
    """Poll until predicate() holds; one pause() can return before aiosqlite chains end."""
    waited = 0.0
    while not predicate():
        assert waited < timeout, "timed out waiting for the command to finish"
        await pilot.pause(0.02)
        waited += 0.02


def note_containing(app, text):
    return next(((m, s) for m, s in app.notes if text in m), None)


async def wait_for_note(pilot, app, text):
    await wait_for(pilot, lambda: note_containing(app, text) is not None)
    return note_containing(app, text)


@pytest.mark.asyncio
class TestQuit:
    async def test_colon_q_quits(self, tmp_path):
        app = PaletteApp(tmp_path)
        async with app.run_test() as pilot:
            await run_command(pilot, ":q")
            await wait_for(pilot, lambda: app.return_code is not None)
            assert app.return_code == 0
            assert note_containing(app, "Unknown command") is None

    async def test_colon_quit_quits(self, tmp_path):
        app = PaletteApp(tmp_path)
        async with app.run_test() as pilot:
            await run_command(pilot, ":quit")
            await wait_for(pilot, lambda: app.return_code is not None)
            assert app.return_code == 0


@pytest.mark.asyncio
class TestDispatch:
    async def test_unknown_command_is_an_error(self, tmp_path):
        app = PaletteApp(tmp_path)
        async with app.run_test() as pilot:
            await run_command(pilot, ":bogus")
            assert await wait_for_note(pilot, app, "Unknown command: bogus") == (
                "Unknown command: bogus",
                "error",
            )

    async def test_registered_but_unwired_command_says_so(self, tmp_path):
        app = PaletteApp(tmp_path)
        async with app.run_test() as pilot:
            await run_command(pilot, ":sort")
            message, _ = await wait_for_note(pilot, app, "not yet implemented")
            assert "sort" in message


class StubRateClient:
    def __init__(self, status):
        self.status = status
        self.ran_off_main_thread = None

    def get_rate_limit_status(self):
        self.ran_off_main_thread = threading.current_thread() is not threading.main_thread()
        return self.status


@pytest.mark.asyncio
class TestRate:
    async def test_offline_warns(self, tmp_path):
        app = PaletteApp(tmp_path)
        async with app.run_test() as pilot:
            await run_command(pilot, ":rate")
            message, severity = await wait_for_note(pilot, app, "Offline")
            assert severity == "warning"
            assert "restart ganger" in message  # the running app never re-authenticates
            assert note_containing(app, "Error") is None

    async def test_error_dict_is_shown_honestly_and_off_the_event_loop(self, tmp_path):
        err = "'RateLimitOverview' object has no attribute 'core'"
        app = PaletteApp(tmp_path)
        async with app.run_test() as pilot:
            app.api_client = StubRateClient({"error": err})
            await run_command(pilot, ":rate")
            message, severity = await wait_for_note(pilot, app, "Rate limit unavailable")
            assert err in message
            assert severity == "error"
            assert app.api_client.ran_off_main_thread is True

    async def test_status_is_shown(self, tmp_path):
        app = PaletteApp(tmp_path)
        async with app.run_test() as pilot:
            app.api_client = StubRateClient(
                {"limit": 5000, "remaining": 4990, "reset": None, "used": 10}
            )
            await run_command(pilot, ":rate")
            message, _ = await wait_for_note(pilot, app, "4990/5000")
            assert "unknown" in message


@pytest.mark.asyncio
class TestCache:
    @pytest.mark.parametrize("command", [":cache", ":cache status"])
    async def test_status_reports_repo_count(self, tmp_path, command):
        app = PaletteApp(tmp_path, THREE_REPOS[:2])
        async with app.run_test() as pilot:
            await run_command(pilot, command)
            await wait_for_note(pilot, app, "2 repos")

    async def test_clear_refuses_and_deletes_nothing(self, tmp_path):
        app = PaletteApp(tmp_path, THREE_REPOS[:2])
        async with app.run_test() as pilot:
            folder = await app.folder_manager.create_folder("Mine")
            await app.folder_manager.add_repo_to_folder("1", folder.id)

            await run_command(pilot, ":cache clear")
            message, severity = await wait_for_note(pilot, app, "disabled")
            assert severity == "warning"
            assert "ON DELETE CASCADE" in message

            assert len(await app.cache.get_starred_repos(force_refresh=True)) == 2
            members = await app.folder_manager.get_folder_repos(folder.id)
            assert [r.id for r in members] == ["1"]

    async def test_unknown_subcommand_shows_usage(self, tmp_path):
        app = PaletteApp(tmp_path)
        async with app.run_test() as pilot:
            await run_command(pilot, ":cache nuke")
            message, severity = await wait_for_note(pilot, app, "Usage: :cache")
            assert severity == "error"


@pytest.mark.asyncio
class TestStats:
    async def test_totals_and_current_folder(self, tmp_path):
        app = PaletteApp(tmp_path, THREE_REPOS)
        async with app.run_test() as pilot:
            await run_command(pilot, ":stats")
            await wait_for_note(pilot, app, "3 starred repos")

            app.current_folder = await app.folder_manager.create_folder(
                "Py", auto_tags=["python"]
            )
            await run_command(pilot, ":stats")
            message, _ = await wait_for_note(pilot, app, "Py: 3 repos")
            assert "★5550" in message
            assert "top language Python" in message

    async def test_empty_folder_has_no_top_language(self, tmp_path):
        app = PaletteApp(tmp_path)
        async with app.run_test() as pilot:
            app.current_folder = await app.folder_manager.create_folder("Empty")
            await run_command(pilot, ":stats")
            message, _ = await wait_for_note(pilot, app, "Empty: 0 repos")
            assert "top language n/a" in message
            assert "None" not in message


@pytest.mark.asyncio
class TestAuto:
    async def test_passes_all_cached_repos_and_invalidates_the_folder_cache(self, tmp_path):
        app = PaletteApp(tmp_path, THREE_REPOS)
        async with app.run_test() as pilot:
            await app.folder_manager.create_folder("Py", auto_tags=["python"])
            app.current_repos = THREE_REPOS[:1]
            app._folder_repos_cache["sentinel"] = []

            received = []
            real = app.folder_manager.auto_categorize_all

            async def spy(repos=None):
                received.append(sorted(r.id for r in repos))
                return await real(repos)

            app.folder_manager.auto_categorize_all = spy

            await run_command(pilot, ":auto")
            message, _ = await wait_for_note(pilot, app, "Auto-categorized")

            assert received == [["1", "2", "3"]]
            assert "sentinel" not in app._folder_repos_cache
            assert "3 repos" in message

    async def test_empty_cache_warns_and_does_not_categorize(self, tmp_path):
        app = PaletteApp(tmp_path)
        async with app.run_test() as pilot:
            calls = []

            async def spy(repos=None):
                calls.append(repos)
                return {}

            app.folder_manager.auto_categorize_all = spy

            await run_command(pilot, ":auto")
            message, severity = await wait_for_note(pilot, app, "No starred repos cached")
            assert ":refresh all" in message
            assert severity == "warning"
            assert calls == []

    @pytest.mark.xfail(
        strict=True,
        raises=AssertionError,
        reason="S4: cache.add_repo_to_folder uses INSERT OR REPLACE, so auto-categorize "
        "downgrades a hybrid folder's manual link and its pinned order is lost",
    )
    async def test_hybrid_folder_keeps_its_manual_order(self, tmp_path):
        app = PaletteApp(tmp_path, THREE_REPOS)
        async with app.run_test() as pilot:
            hybrid = await app.folder_manager.create_folder(
                "Hyb", auto_tags=["python"], kind="hybrid"
            )
            await app.folder_manager.add_repo_to_folder("3", hybrid.id)  # manual pin
            before = [r.id for r in await app.folder_manager.get_folder_repos(hybrid.id)]
            if before != ["3", "1", "2"]:  # a setup break must fail, not count as S4
                pytest.fail(f"precondition: manual pin first, got {before}")

            await run_command(pilot, ":auto")
            await wait_for_note(pilot, app, "Auto-categorized")

            after = [r.id for r in await app.folder_manager.get_folder_repos(hybrid.id)]
            assert after == before


class StubSyncClient:
    pass


@pytest.mark.asyncio
class TestRefresh:
    async def test_refresh_all_offline_warns_without_syncing(self, tmp_path):
        app = PaletteApp(tmp_path)
        async with app.run_test() as pilot:
            await run_command(pilot, ":refresh all")
            message, severity = await wait_for_note(pilot, app, "Offline")
            assert severity == "warning"
            assert app.initialize_data_calls == []

    async def test_refresh_all_online_forces_a_sync(self, tmp_path):
        app = PaletteApp(tmp_path)
        async with app.run_test() as pilot:
            app.api_client = StubSyncClient()
            await run_command(pilot, ":refresh all")
            await wait_for(pilot, lambda: app.initialize_data_calls == [True])

    async def test_refresh_reloads_the_current_folder(self, tmp_path):
        app = PaletteApp(tmp_path, THREE_REPOS)
        async with app.run_test() as pilot:
            app.current_folder = await app.folder_manager.create_folder(
                "Py", auto_tags=["python"]
            )
            await run_command(pilot, ":refresh")
            await wait_for_note(pilot, app, "Refreshed")
            assert app.refresh_folder_calls == 1
            assert [r.id for r in app._folder_repos_cache[app.current_folder.id]] == [
                "1",
                "2",
                "3",
            ]

    async def test_refresh_without_a_folder_warns(self, tmp_path):
        app = PaletteApp(tmp_path)
        async with app.run_test() as pilot:
            await run_command(pilot, ":refresh")
            _, severity = await wait_for_note(pilot, app, "No folder selected")
            assert severity == "warning"
            assert app.refresh_folder_calls == 0

    async def test_ctrl_r_shares_the_refresh_handler(self, tmp_path):
        app = PaletteApp(tmp_path, THREE_REPOS)
        async with app.run_test() as pilot:
            app.current_folder = await app.folder_manager.create_folder(
                "Py", auto_tags=["python"]
            )
            app.miller_view.folder_column.focus()
            await pilot.press("ctrl+r")
            await wait_for_note(pilot, app, "Refreshed")
            assert app.refresh_folder_calls == 1

    async def test_ctrl_shift_r_offline_is_not_silent(self, tmp_path):
        # Textual 0.47.1's pilot delivers ctrl+shift+r as its own key. Many terminals
        # send it as the same byte as ctrl+r, so real users may get ctrl+r instead.
        app = PaletteApp(tmp_path)
        async with app.run_test() as pilot:
            await pilot.press("ctrl+shift+r")
            _, severity = await wait_for_note(pilot, app, "Offline")
            assert severity == "warning"
            assert app.initialize_data_calls == []

    async def test_bad_args_show_usage(self, tmp_path):
        app = PaletteApp(tmp_path)
        async with app.run_test() as pilot:
            await run_command(pilot, ":refresh everything")
            _, severity = await wait_for_note(pilot, app, "Usage: :refresh [all]")
            assert severity == "error"


@pytest.mark.asyncio
class TestHelpOverlay:
    async def test_colon_help_toggles_the_overlay(self, tmp_path):
        app = PaletteApp(tmp_path)
        async with app.run_test() as pilot:
            await run_command(pilot, ":help")
            await wait_for(pilot, lambda: app.show_help)
            assert app.help_overlay.display
            assert note_containing(app, "not yet implemented") is None

    async def test_marks_unwired_commands(self, tmp_path):
        app = PaletteApp(tmp_path)
        async with app.run_test() as pilot:
            await pilot.press("question_mark")
            await pilot.pause()
            text = str(app.help_overlay.query_one(".help-content Static").renderable)
            lines = text.splitlines()

            def line_for(name):
                return next(line for line in lines if f":{name}" in line and "Example" not in line)

            for name in ("move", "tag", "sort", "filter", "export", "import", "clone", "clear"):
                assert "not yet implemented" in line_for(name), name
            for name in HANDLERS:
                assert "not yet implemented" not in line_for(name), name


class StartupApp(GangerApp):
    """The REAL on_mount (cache, folders, first selection); only auth is stubbed offline."""

    CSS_PATH = None

    def __init__(self, tmp_path):
        super().__init__(config_dir=tmp_path)
        self.notes = []

    def notify(self, message, **kw):
        self.notes.append((str(message), kw.get("severity")))

    async def setup_authentication(self) -> None:
        self.api_client = None


@pytest.mark.asyncio
class TestStartupSelection:
    async def test_ctrl_r_refreshes_the_highlighted_folder_at_startup(self, tmp_path):
        # current_folder is NOT assigned by hand: the startup selection must set it.
        app = StartupApp(tmp_path)
        async with app.run_test() as pilot:
            await wait_for(pilot, lambda: app.folders_loaded)
            highlighted = app.folders[app.miller_view.folder_column.selected_index]
            assert app.current_folder is not None
            assert app.current_folder.id == highlighted.id

            app.miller_view.folder_column.focus()
            await pilot.press("ctrl+r")
            await wait_for_note(pilot, app, "Refreshed")
            assert note_containing(app, "No folder selected") is None


class TestInvariants:
    def test_handlers_are_the_seven_wired_commands(self):
        assert set(HANDLERS) == {"quit", "help", "refresh", "cache", "stats", "auto", "rate"}

    def test_every_handler_is_a_registered_command(self):
        assert set(HANDLERS) <= set(registry.commands)

    def test_q_is_an_alias_of_quit(self):
        assert registry.get_command("q").name == "quit"

    def test_command_has_no_handler_field(self):
        assert "handler" not in Command.__dataclass_fields__
