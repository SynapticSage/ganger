"""Pilot tests for the README preview in PreviewPane (roadmap item G3).

Every test drives the real widget through Textual's run_test() pilot. The
GitHub client is a synchronous stub, matching GitHubAPIClient.get_readme,
which PreviewPane calls through asyncio.to_thread.
"""

import asyncio
import threading
from datetime import datetime, timedelta

import pytest
from ganger.config.settings import Settings
from ganger.core.exceptions import GangerError
from ganger.core.models import RepoMetadata, StarredRepo
from ganger.tui.app import GangerApp
from ganger.tui.ui.miller_view import MillerView, PreviewPane
from textual.app import App, ComposeResult
from textual.widgets import Markdown, Static
from textual.widgets._markdown import MarkdownBlock


def make_repo(node_id="R_node1", full_name="octo/hello"):
    owner, name = full_name.split("/")
    return StarredRepo(id=node_id, full_name=full_name, name=name, owner=owner)


class StubClient:
    """Stands in for GitHubAPIClient.get_readme (a blocking call)."""

    def __init__(self, readmes=None, error=None):
        self.readmes = readmes or {}  # full_name -> RepoMetadata or None
        self.error = error
        self.gates = {}  # full_name -> threading.Event to block on
        self.calls = []

    def get_readme(self, full_name):
        self.calls.append(full_name)
        gate = self.gates.get(full_name)
        if gate is not None:
            gate.wait(timeout=5)
        if self.error is not None:
            raise self.error
        return self.readmes[full_name]

    def release_all(self):
        for gate in self.gates.values():
            gate.set()


def readme(content, fmt="markdown", repo_id="12345"):
    return RepoMetadata(
        repo_id=repo_id,
        readme_content=content,
        readme_format=fmt,
        cached_at=datetime.now(),
    )


class PreviewHostApp(App[None]):
    """Exposes the three attributes PreviewPane reads from GangerApp."""

    def __init__(self, api_client=None, cache=None, readme_ttl=604800):
        super().__init__()
        self.api_client = api_client
        self.cache = cache
        self.settings = Settings()
        self.settings.cache.readme_ttl = readme_ttl

    def compose(self) -> ComposeResult:
        yield PreviewPane(id="preview-pane")


class MillerHostApp(PreviewHostApp):
    def compose(self) -> ComposeResult:
        yield MillerView(id="miller-view")


async def wait_for(pilot, predicate, timeout=3.0):
    deadline = asyncio.get_running_loop().time() + timeout
    while not predicate():
        if asyncio.get_running_loop().time() > deadline:
            raise AssertionError("condition not met before timeout")
        await pilot.pause(0.02)


def slot_text(pane, selector):
    return " ".join(str(w.renderable) for w in pane.query(selector))


def markdown_text(pane):
    return " ".join(
        str(block.renderable) for md in pane.query(Markdown) for block in md.query(MarkdownBlock)
    )


@pytest.mark.asyncio
async def test_shows_loading_then_markdown():
    client = StubClient({"octo/hello": readme("# Hello\n\nWorld body text")})
    client.gates["octo/hello"] = threading.Event()
    app = PreviewHostApp(api_client=client)
    try:
        async with app.run_test() as pilot:
            pane = app.query_one(PreviewPane)
            await pane.show_repo(make_repo())
            await pilot.pause()
            assert "Loading README" in slot_text(pane, ".readme-loading")

            await wait_for(pilot, lambda: client.calls)
            client.release_all()
            await wait_for(pilot, lambda: "World body text" in markdown_text(pane))
            assert not pane.query(".readme-loading")
            assert pane.query_one(".readme", Markdown)
    finally:
        client.release_all()


@pytest.mark.asyncio
async def test_fetch_error_shows_error_state_not_empty_readme():
    client = StubClient(error=GangerError("boom [x]"))
    app = PreviewHostApp(api_client=client)
    async with app.run_test() as pilot:
        pane = app.query_one(PreviewPane)
        await pane.show_repo(make_repo())
        await wait_for(pilot, lambda: pane.query(".readme-error"))
        assert "boom [x]" in slot_text(pane, ".readme-error")
        assert not pane.query(Markdown)
        assert not pane.query(".readme-empty")
        assert not pane.query(".readme-loading")


@pytest.mark.asyncio
async def test_cache_read_failure_shows_error_state():
    class BrokenCache:
        async def get_repo_metadata(self, repo_id):
            raise RuntimeError("database is locked")

    app = PreviewHostApp(api_client=StubClient(), cache=BrokenCache())
    async with app.run_test() as pilot:
        pane = app.query_one(PreviewPane)
        await pane.show_repo(make_repo())
        await wait_for(pilot, lambda: pane.query(".readme-error"))
        assert "database is locked" in slot_text(pane, ".readme-error")
        assert not pane.query(".readme-loading")


@pytest.mark.asyncio
async def test_missing_readme_shows_empty_state_and_is_not_cached(temp_cache):
    client = StubClient({"octo/hello": readme(None)})
    app = PreviewHostApp(api_client=client, cache=temp_cache)
    async with app.run_test() as pilot:
        pane = app.query_one(PreviewPane)
        await pane.show_repo(make_repo())
        await wait_for(pilot, lambda: pane.query(".readme-empty"))
        assert "No README" in slot_text(pane, ".readme-empty")
        assert await temp_cache.get_repo_metadata("R_node1") is None

        # A "no README" result may be a swallowed transient error, so the
        # next visit asks GitHub again instead of trusting a cached None.
        await pane.show_repo(make_repo())
        await wait_for(pilot, lambda: len(client.calls) == 2)


@pytest.mark.asyncio
async def test_caches_under_node_id_and_reuses_fresh_row(temp_cache):
    client = StubClient({"octo/hello": readme("cached body", repo_id="12345")})
    app = PreviewHostApp(api_client=client, cache=temp_cache)
    async with app.run_test() as pilot:
        pane = app.query_one(PreviewPane)
        await pane.show_repo(make_repo())
        await wait_for(pilot, lambda: "cached body" in markdown_text(pane))

        row = await temp_cache.get_repo_metadata("R_node1")
        assert row is not None and row.readme_content == "cached body"

        await pane.show_repo(make_repo())
        await wait_for(pilot, lambda: "cached body" in markdown_text(pane))
        assert client.calls == ["octo/hello"]


@pytest.mark.asyncio
async def test_offline_renders_stale_cached_row(temp_cache):
    stale = readme("stale body", repo_id="R_node1")
    stale.cached_at = datetime.now() - timedelta(days=30)
    await temp_cache.set_repo_metadata(stale)

    app = PreviewHostApp(api_client=None, cache=temp_cache, readme_ttl=60)
    async with app.run_test() as pilot:
        pane = app.query_one(PreviewPane)
        await pane.show_repo(make_repo())
        await wait_for(pilot, lambda: "stale body" in markdown_text(pane))


@pytest.mark.asyncio
async def test_waits_for_sign_in_then_loads():
    """At startup the first repo is selected before auth finishes."""
    client = StubClient({"octo/hello": readme("after sign-in")})
    app = PreviewHostApp(api_client=None)
    async with app.run_test() as pilot:
        pane = app.query_one(PreviewPane)
        await pane.show_repo(make_repo())
        await wait_for(
            pilot, lambda: "Waiting for GitHub sign-in" in slot_text(pane, ".readme-loading")
        )
        assert not pane.query(".readme-error")

        app.api_client = client
        await wait_for(pilot, lambda: "after sign-in" in markdown_text(pane))


@pytest.mark.asyncio
async def test_stale_fetch_does_not_overwrite_newer_repo():
    client = StubClient({
        "octo/a": readme("README of A"),
        "octo/b": readme("README of B"),
    })
    client.gates["octo/a"] = threading.Event()
    app = PreviewHostApp(api_client=client)
    try:
        async with app.run_test() as pilot:
            pane = app.query_one(PreviewPane)
            await pane.show_repo(make_repo("R_a", "octo/a"))
            await wait_for(pilot, lambda: "octo/a" in client.calls)

            await pane.show_repo(make_repo("R_b", "octo/b"))
            await wait_for(pilot, lambda: "README of B" in markdown_text(pane))

            client.release_all()
            await pilot.pause(0.3)
            assert "README of A" not in markdown_text(pane)
            assert "README of B" in markdown_text(pane)
            assert len(pane.query(".readme-slot")) == 1
    finally:
        client.release_all()


@pytest.mark.asyncio
async def test_rapid_selection_skips_fetch_for_passed_over_repo():
    client = StubClient({
        "octo/a": readme("README of A"),
        "octo/b": readme("README of B"),
    })
    app = PreviewHostApp(api_client=client)
    async with app.run_test() as pilot:
        pane = app.query_one(PreviewPane)
        await pane.show_repo(make_repo("R_a", "octo/a"))
        await pane.show_repo(make_repo("R_b", "octo/b"))
        await wait_for(pilot, lambda: "README of B" in markdown_text(pane))
        assert client.calls == ["octo/b"]


@pytest.mark.asyncio
async def test_rst_renders_as_plain_text():
    client = StubClient({"octo/hello": readme("Title\n=====\n\nsee [x] here", fmt="rst")})
    app = PreviewHostApp(api_client=client)
    async with app.run_test() as pilot:
        pane = app.query_one(PreviewPane)
        await pane.show_repo(make_repo())
        await wait_for(pilot, lambda: pane.query(".readme"))
        assert not pane.query(Markdown)
        assert "see [x] here" in str(pane.query_one(".readme", Static).renderable)


@pytest.mark.asyncio
async def test_repo_selection_through_miller_view_shows_readme():
    client = StubClient({"octo/hello": readme("via miller view")})
    app = MillerHostApp(api_client=client)
    async with app.run_test() as pilot:
        miller = app.query_one(MillerView)
        await miller.repo_column.set_repos([make_repo()])
        await wait_for(pilot, lambda: "via miller view" in markdown_text(miller.preview_pane))


def test_ganger_app_exposes_readme_backends(tmp_path):
    """PreviewPane._readme_backends reads these GangerApp attributes by name."""
    app = GangerApp(config_dir=tmp_path)
    assert app.api_client is None
    assert app.cache is None
    assert app.settings.cache.readme_ttl == 604800
