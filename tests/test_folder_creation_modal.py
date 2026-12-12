"""FolderCreationModal driven through the real GangerApp with real key presses.

R1: `gn`, a typed name and Enter must create the folder (in the cache and the folder
column). G13: Escape must close the modal without creating anything, whatever has focus.
"""

import asyncio

import pytest
from ganger.tui.app import GangerApp
from ganger.tui.ui.modals import FolderCreationModal

pytestmark = pytest.mark.asyncio


# The stub below overrides a private GangerApp method. If app.py renames it, the
# override would silently stop applying and the tests would try OAuth: fail loudly.
assert hasattr(GangerApp, "_background_initialize"), (
    "GangerApp._background_initialize is gone; update OfflineGangerApp's auth stub"
)


class OfflineGangerApp(GangerApp):
    """The real app and on_mount (temp cache, default folders), minus auth and network."""

    # GangerApp.CSS_PATH is module-relative; from a subclass in this module run_test
    # fails at startup and then hangs.
    CSS_PATH = None

    async def _background_initialize(self) -> None:
        return None  # skips setup_authentication (OAuth / network)


async def wait_for(pilot, predicate, timeout=3.0):
    """Poll until predicate() holds. pause() alone treats aiosqlite's thread I/O as idle."""
    deadline = asyncio.get_running_loop().time() + timeout
    while not predicate():
        if asyncio.get_running_loop().time() > deadline:
            raise AssertionError("condition not met before timeout")
        await pilot.pause(0.02)


def column_names(app):
    return [f.name for f in app.miller_view.folder_column.folders]


def rendered_labels(app):
    return " ".join(
        str(w.renderable) for w in app.miller_view.folder_column.query(".folder-item")
    )


async def open_modal(app, pilot):
    await pilot.press("g", "n")
    await wait_for(pilot, lambda: isinstance(app.screen, FolderCreationModal))


async def type_name(pilot, name):
    await pilot.press(*name)


async def test_gn_creates_folder_in_cache_and_column(tmp_path):
    app = OfflineGangerApp(config_dir=tmp_path)
    async with app.run_test() as pilot:
        await wait_for(pilot, lambda: app.folders_loaded)
        assert "qmk" not in column_names(app)

        await open_modal(app, pilot)
        await type_name(pilot, "qmk")
        await pilot.press("enter", "enter", "enter")  # name -> description -> tags -> create

        await wait_for(pilot, lambda: "qmk" in column_names(app))
        assert not isinstance(app.screen, FolderCreationModal)
        assert "qmk" in [f.name for f in await app.folder_manager.get_all_folders()]
        assert "qmk" in rendered_labels(app)


async def test_create_button_creates_folder(tmp_path):
    app = OfflineGangerApp(config_dir=tmp_path)
    async with app.run_test() as pilot:
        await wait_for(pilot, lambda: app.folders_loaded)

        await open_modal(app, pilot)
        await type_name(pilot, "zzt")
        # name -> description -> tags -> Create button
        await pilot.press("tab", "tab", "tab")
        assert app.focused is app.screen.query_one("#create")
        await pilot.press("enter")

        await wait_for(pilot, lambda: "zzt" in column_names(app))
        assert not isinstance(app.screen, FolderCreationModal)
        assert "zzt" in [f.name for f in await app.folder_manager.get_all_folders()]


async def test_tags_are_split_and_lowercased(tmp_path):
    app = OfflineGangerApp(config_dir=tmp_path)
    async with app.run_test() as pilot:
        await wait_for(pilot, lambda: app.folders_loaded)

        await open_modal(app, pilot)
        await type_name(pilot, "kb")
        await pilot.press("enter", "enter")  # name -> description -> tags
        await pilot.press(*"Rust, QMK ,,firmware")
        await pilot.press("enter")

        await wait_for(pilot, lambda: "kb" in column_names(app))
        folders = {f.name: f for f in await app.folder_manager.get_all_folders()}
        assert folders["kb"].auto_tags == ["rust", "qmk", "firmware"]


async def test_cancel_button_dismisses_without_creating(tmp_path):
    app = OfflineGangerApp(config_dir=tmp_path)
    async with app.run_test() as pilot:
        await wait_for(pilot, lambda: app.folders_loaded)
        before = [f.name for f in await app.folder_manager.get_all_folders()]

        await open_modal(app, pilot)
        await type_name(pilot, "nope")
        # name -> description -> tags -> Create -> Cancel
        await pilot.press("tab", "tab", "tab", "tab")
        assert app.focused is app.screen.query_one("#cancel")
        await pilot.press("enter")

        await wait_for(pilot, lambda: not isinstance(app.screen, FolderCreationModal))
        assert app.return_code is None
        assert [f.name for f in await app.folder_manager.get_all_folders()] == before


@pytest.mark.parametrize(
    "keys_before_escape",
    [("a", "b"), ("tab",), ("tab", "tab", "tab")],
    ids=["name-input", "description-input", "create-button"],
)
async def test_escape_dismisses_without_creating(tmp_path, keys_before_escape):
    app = OfflineGangerApp(config_dir=tmp_path)
    async with app.run_test() as pilot:
        await wait_for(pilot, lambda: app.folders_loaded)
        before = [f.name for f in await app.folder_manager.get_all_folders()]

        await open_modal(app, pilot)
        await pilot.press(*keys_before_escape)
        await pilot.press("escape")

        await wait_for(pilot, lambda: not isinstance(app.screen, FolderCreationModal))
        assert app.return_code is None  # the app did not quit
        assert [f.name for f in await app.folder_manager.get_all_folders()] == before

        # Chords still work after Escape: gn reopens the modal.
        await open_modal(app, pilot)
