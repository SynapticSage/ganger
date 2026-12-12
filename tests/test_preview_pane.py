"""Pilot tests for the README preview in PreviewPane (roadmap item G3).

Every test drives the real widget through Textual's run_test() pilot. The
GitHub client is mostly a synchronous stub, matching GitHubAPIClient.get_readme,
which PreviewPane calls through asyncio.to_thread; the G12 test uses the real
GitHubAPIClient over a mocked PyGithub repo.
"""

import asyncio
import threading
from datetime import datetime, timedelta
from unittest.mock import Mock, patch

import pytest
from ganger.config.settings import Settings
from ganger.core.auth import GitHubAuth
from ganger.core.exceptions import GangerError
from ganger.core.github_client import GitHubAPIClient
from ganger.core.models import RepoMetadata, StarredRepo
from ganger.tui.app import GangerApp
from ganger.tui.ui.miller_view import MillerView, PreviewPane
from ganger.utils.rate_limiter import RateLimiter
from github import GithubException, RateLimitExceededException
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
        self.rate_limiter = RateLimiter()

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


@pytest.mark.parametrize(
    "error, expected",
    [
        (
            RateLimitExceededException(
                403, {"message": "API rate limit exceeded for user"}, {}
            ),
            ("Could not load README: ", "rate limit"),
        ),
        (
            GithubException(502, {"message": "Bad Gateway"}),
            ("Could not load README: Error fetching README", "Bad Gateway"),
        ),
    ],
    ids=["403-rate-limit", "502"],
)
@pytest.mark.asyncio
async def test_real_client_readme_fetch_error_shows_error_state(temp_cache, error, expected):
    """G12: a non-404 error on repo.get_readme() reaches .readme-error through
    the real GitHubAPIClient, and nothing is cached."""
    with patch("ganger.core.github_client.GhApi"):
        auth = Mock(spec=GitHubAuth)
        auth.get_token.return_value = "t"
        repo_mock = Mock()
        repo_mock.get_readme.side_effect = error
        auth.get_github_client.return_value.get_repo.return_value = repo_mock
        client = GitHubAPIClient(auth)

        app = PreviewHostApp(api_client=client, cache=temp_cache)
        async with app.run_test() as pilot:
            pane = app.query_one(PreviewPane)
            await pane.show_repo(make_repo())
            await wait_for(pilot, lambda: pane.query(".readme-error"))
            prefix, detail = expected
            # The prefix proves the error came from get_readme raising, not from
            # PreviewPane's own rate-limit pre-check ("README unavailable: ...").
            text = slot_text(pane, ".readme-error")
            assert text.startswith(prefix)
            assert detail in text
            assert not pane.query(".readme-empty")
            assert not pane.query(Markdown)
            assert not pane.query(".readme-loading")
        assert await temp_cache.get_repo_metadata("R_node1") is None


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

        # A README added to the repo later must still show up, so the next
        # visit asks GitHub again instead of trusting a cached None.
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


@pytest.mark.asyncio
async def test_failed_sign_in_ends_in_error_state(monkeypatch):
    """A failed sign-in is final for the session, so the wait must end."""
    monkeypatch.setattr(PreviewPane, "SIGN_IN_TIMEOUT", 0.3)
    app = PreviewHostApp(api_client=None)
    async with app.run_test() as pilot:
        pane = app.query_one(PreviewPane)
        await pane.show_repo(make_repo())
        await wait_for(pilot, lambda: pane.query(".readme-error"))
        assert "offline" in slot_text(pane, ".readme-error")
        assert not pane.query(".readme-loading")
        assert not pane.query(".readme-empty")


@pytest.mark.asyncio
async def test_exhausted_rate_limit_shows_error_without_fetching():
    """get_readme would time.sleep() until reset inside a to_thread worker."""
    client = StubClient({"octo/hello": readme("never fetched")})
    client.rate_limiter.quota_used = client.rate_limiter.hourly_quota
    client.rate_limiter.reset_time = datetime.now() + timedelta(minutes=30)
    app = PreviewHostApp(api_client=client)
    async with app.run_test() as pilot:
        pane = app.query_one(PreviewPane)
        await pane.show_repo(make_repo())
        await wait_for(pilot, lambda: pane.query(".readme-error"))
        assert "rate limit" in slot_text(pane, ".readme-error")
        assert client.calls == []


@pytest.mark.asyncio
async def test_fetch_finishing_after_selection_moved_is_dropped():
    """The current_repo guard in _show_readme_slot, isolated from worker cancel.

    show_repo(B) sets current_repo before it cancels A's worker, so A's fetch
    can land in that window. Moving current_repo without starting B's worker
    reproduces that window deterministically.
    """
    client = StubClient({"octo/a": readme("README of A")})
    client.gates["octo/a"] = threading.Event()
    app = PreviewHostApp(api_client=client)
    try:
        async with app.run_test() as pilot:
            pane = app.query_one(PreviewPane)
            await pane.show_repo(make_repo("R_a", "octo/a"))
            await wait_for(pilot, lambda: "octo/a" in client.calls)

            pane.current_repo = make_repo("R_b", "octo/b")
            client.release_all()
            await wait_for(pilot, lambda: len(app.workers) == 0)
            assert "README of A" not in markdown_text(pane)
            assert pane.query(".readme-loading")
    finally:
        client.release_all()


@pytest.mark.asyncio
async def test_large_readme_is_truncated():
    """Markdown parses and mounts on the event loop: ~1s per 35k characters."""
    body = "".join(f"- item {i}\n" for i in range(5000)) + "- LAST LINE\n"
    client = StubClient({"octo/hello": readme(body)})
    app = PreviewHostApp(api_client=client)
    async with app.run_test() as pilot:
        pane = app.query_one(PreviewPane)
        await pane.show_repo(make_repo())
        await wait_for(pilot, lambda: "truncated" in markdown_text(pane))
        assert "LAST LINE" not in markdown_text(pane)
        assert "item 0" in markdown_text(pane)


class HeadlessMillerGangerApp(GangerApp):
    """The real GangerApp key dispatch over a real MillerView, minus auth and data load."""

    CSS_PATH = None

    def __init__(self, client, **kwargs):
        super().__init__(**kwargs)
        self._stub_client = client

    async def on_mount(self, event) -> None:
        # Textual runs every on_mount in the MRO; prevent_default() stops GangerApp's.
        event.prevent_default()
        self.api_client = self._stub_client
        self.miller_view = self.query_one(MillerView)

    def compose(self) -> ComposeResult:
        yield MillerView(id="miller-view")


@pytest.mark.asyncio
async def test_j_key_moves_preview_to_next_repo(tmp_path):
    client = StubClient({
        "octo/a": readme("README of A"),
        "octo/b": readme("README of B"),
    })
    app = HeadlessMillerGangerApp(client, config_dir=tmp_path)
    async with app.run_test() as pilot:
        miller = app.miller_view
        miller.focused_column = 1
        await miller.repo_column.set_repos([make_repo("R_a", "octo/a"), make_repo("R_b", "octo/b")])
        await pilot.press("j")
        await wait_for(pilot, lambda: "README of B" in markdown_text(miller.preview_pane))
        assert miller.preview_pane.current_repo.full_name == "octo/b"
        assert client.calls == ["octo/b"]


def test_ganger_app_exposes_readme_backends(tmp_path):
    """PreviewPane._readme_backends reads these GangerApp attributes by name."""
    app = GangerApp(config_dir=tmp_path)
    assert app.api_client is None
    assert app.cache is None
    assert app.settings.cache.readme_ttl == 604800
