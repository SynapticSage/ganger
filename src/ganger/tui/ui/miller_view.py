"""Miller column view implementation for Ganger.

Three-column layout inspired by ranger and macOS Finder's column view.

Modified: 2025-11-08
Adapted from yanger/ui/miller_view.py
"""

from typing import List, Optional
import asyncio
import dataclasses
import logging
from datetime import datetime

from textual.app import ComposeResult
from textual.containers import Horizontal, ScrollableContainer
from textual.widgets import Markdown, Static, LoadingIndicator
from textual.reactive import reactive
from textual.widget import Widget
from textual import events
from rich.text import Text

from ...core.models import VirtualFolder, StarredRepo
from ..messages import FolderSelected, RepoSelected, RangerCommand, SelectionChanged
from .search_input import SearchHighlighter

logger = logging.getLogger(__name__)


class FolderColumn(ScrollableContainer):
    """Left column showing virtual folders."""

    DEFAULT_CSS = """
    FolderColumn {
        width: 1fr;
        height: 100%;
        border-right: solid $accent;
        padding: 0 1;
    }

    FolderColumn > .folder-item {
        width: 100%;
        height: 1;
        padding: 0 1;
    }

    FolderColumn > .folder-item.selected {
        background: $primary;
        color: $text;
    }

    FolderColumn > .folder-item.focused {
        background: $accent;
        text-style: bold;
    }

    FolderColumn > .folder-item.search-match {
        background: $warning-darken-2;
    }

    FolderColumn > .loading {
        width: 100%;
        height: 100%;
        content-align: center middle;
    }
    """

    selected_index = reactive(0)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.folders: List[VirtualFolder] = []
        self.can_focus = True
        self.search_query = ""
        self.search_matches: List[int] = []
        self._suspend_selection_events = False

    def compose(self) -> ComposeResult:
        """Initial composition."""
        yield Static("Loading folders...", classes="loading")

    async def set_folders(self, folders: List[VirtualFolder]) -> None:
        """Set the folders to display."""
        self.folders = folders
        new_index = min(self.selected_index, len(self.folders) - 1) if self.folders else 0

        self._suspend_selection_events = True
        try:
            if new_index != self.selected_index:
                self.selected_index = new_index
            await self.refresh_display()
        finally:
            self._suspend_selection_events = False

    async def refresh_display(self) -> None:
        """Refresh the folder display."""
        # Clear existing content
        await self.remove_children()

        if not self.folders:
            await self.mount(Static("No folders", classes="loading"))
            return

        # Build all items first, then mount in a single batch. Sequential
        # `await self.mount(item)` triggers one Textual layout pass per item,
        # which is O(n) async hops; mount_all is one pass.
        items: List[Widget] = []
        for i, folder in enumerate(self.folders):
            classes = ["folder-item"]
            if i == self.selected_index:
                classes.append("selected")
            if i in self.search_matches:
                classes.append("search-match")

            item = Static(
                f"📁 {folder.name} ({folder.repo_count})",
                classes=" ".join(classes),
                markup=False,
            )
            item.folder = folder  # Attach folder data
            items.append(item)
        await self.mount_all(items)

    def watch_selected_index(self, old_value: int, new_value: int) -> None:
        """React to selection changes."""
        if self._suspend_selection_events:
            return

        # Update visual selection
        items = self.query(".folder-item")
        for i, item in enumerate(items):
            if i == old_value:
                item.remove_class("selected")
            if i == new_value:
                item.add_class("selected")

        # Notify parent
        if 0 <= new_value < len(self.folders):
            self.post_message(
                FolderSelected(self.folders[new_value])
            )

    def move_selection(self, delta: int) -> None:
        """Move selection up or down."""
        if not self.folders:
            return

        new_index = self.selected_index + delta
        new_index = max(0, min(new_index, len(self.folders) - 1))
        self.selected_index = new_index

        # Scroll to show selected item
        items = self.query(".folder-item")
        if items and 0 <= new_index < len(items):
            self.scroll_to_widget(items[new_index])

    def select_first(self) -> None:
        """Select first folder (gg)."""
        self.selected_index = 0
        self.scroll_home()

    def select_last(self) -> None:
        """Select last folder (G)."""
        if self.folders:
            self.selected_index = len(self.folders) - 1
            self.scroll_end()

    def get_selected_folder(self) -> Optional[VirtualFolder]:
        """Get the currently selected folder."""
        if 0 <= self.selected_index < len(self.folders):
            return self.folders[self.selected_index]
        return None


class RepoColumn(ScrollableContainer):
    """Middle column showing repos in the selected folder."""

    DEFAULT_CSS = """
    RepoColumn {
        width: 1fr;
        height: 100%;
        border-right: solid $accent;
        padding: 0 1;
    }

    RepoColumn > .repo-item {
        width: 100%;
        height: 3;
        padding: 0 1;
    }

    RepoColumn > .repo-item.selected {
        background: $primary;
        color: $text;
    }

    RepoColumn > .repo-item.focused {
        background: $accent;
        text-style: bold;
    }

    RepoColumn > .repo-item.marked {
        color: $warning;
    }

    RepoColumn > .repo-item.search-match {
        background: $warning-darken-2;
    }

    RepoColumn > .loading {
        width: 100%;
        height: 100%;
        content-align: center middle;
    }

    RepoColumn .repo-name {
        text-style: bold;
    }

    RepoColumn .repo-meta {
        color: $text-muted;
    }
    """

    selected_index = reactive(0)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.repos: List[StarredRepo] = []
        self.marked_repos: set[str] = set()
        self.can_focus = True
        self.visual_mode = False
        self.visual_start_index: Optional[int] = None
        self.search_query = ""
        self.search_matches: List[int] = []
        self._suspend_selection_events = False

    def compose(self) -> ComposeResult:
        """Initial composition."""
        yield Static("Select a folder", classes="loading")

    async def set_repos(self, repos: List[StarredRepo]) -> None:
        """Set the repos to display."""
        self.repos = repos
        visible_repo_ids = {repo.id for repo in repos}
        self.marked_repos &= visible_repo_ids
        new_index = min(self.selected_index, len(self.repos) - 1) if self.repos else 0

        self._suspend_selection_events = True
        try:
            if new_index != self.selected_index:
                self.selected_index = new_index
            await self.refresh_display()
        finally:
            self._suspend_selection_events = False

        self.post_message(SelectionChanged(len(self.marked_repos)))
        if self.repos and 0 <= self.selected_index < len(self.repos):
            self.post_message(RepoSelected(self.repos[self.selected_index]))

    async def refresh_display(self) -> None:
        """Refresh the repo display."""
        # Clear existing content
        await self.remove_children()

        if not self.repos:
            await self.mount(Static("No repos in this folder", classes="loading"))
            return

        # Build all items first, then mount in a single batch. Per-item
        # `await self.mount(...)` is O(n) async hops; for "All Stars" with
        # hundreds-to-thousands of repos this dominates folder-switch latency.
        items: List[Widget] = []
        for i, repo in enumerate(self.repos):
            classes = ["repo-item"]
            if i == self.selected_index:
                classes.append("selected")
            if repo.id in self.marked_repos:
                classes.append("marked")
            if i in self.search_matches:
                classes.append("search-match")

            mark = "✓" if repo.id in self.marked_repos else " "
            stars = f"⭐ {repo.stars_count:,}" if repo.stars_count else ""
            language = f"[{repo.language}]" if repo.language else ""

            line1 = f"{mark} {repo.name} {stars}"
            line2 = f"  @{repo.owner} {language}"

            # Repo names/owners/languages can contain `[` which Static would
            # otherwise treat as Rich markup; disable markup parsing.
            item = Static(
                f"{line1}\n{line2}",
                classes=" ".join(classes),
                markup=False,
            )
            item.repo = repo
            items.append(item)
        await self.mount_all(items)

    def watch_selected_index(self, old_value: int, new_value: int) -> None:
        """React to selection changes."""
        if self._suspend_selection_events:
            return

        # Update visual selection
        items = self.query(".repo-item")
        for i, item in enumerate(items):
            if i == old_value:
                item.remove_class("selected")
            if i == new_value:
                item.add_class("selected")

        # Notify parent
        if 0 <= new_value < len(self.repos):
            self.post_message(
                RepoSelected(self.repos[new_value])
            )

    def move_selection(self, delta: int) -> None:
        """Move selection up or down."""
        if not self.repos:
            return

        new_index = self.selected_index + delta
        new_index = max(0, min(new_index, len(self.repos) - 1))
        self.selected_index = new_index

        # Scroll to show selected item
        items = self.query(".repo-item")
        if items and 0 <= new_index < len(items):
            self.scroll_to_widget(items[new_index])

    def select_first(self) -> None:
        """Select first repo (gg)."""
        self.selected_index = 0
        self.scroll_home()

    def select_last(self) -> None:
        """Select last repo (G)."""
        if self.repos:
            self.selected_index = len(self.repos) - 1
            self.scroll_end()

    def toggle_mark(self) -> None:
        """Toggle mark on current repo."""
        if 0 <= self.selected_index < len(self.repos):
            repo = self.repos[self.selected_index]
            if repo.id in self.marked_repos:
                self.marked_repos.remove(repo.id)
            else:
                self.marked_repos.add(repo.id)

            # Update display
            items = self.query(".repo-item")
            if 0 <= self.selected_index < len(items):
                item = items[self.selected_index]
                if repo.id in self.marked_repos:
                    item.add_class("marked")
                else:
                    item.remove_class("marked")

            # Notify parent
            self.post_message(SelectionChanged(len(self.marked_repos)))

    def get_marked_repos(self) -> List[StarredRepo]:
        """Get list of marked repos."""
        return [repo for repo in self.repos if repo.id in self.marked_repos]

    def get_selected_repo(self) -> Optional[StarredRepo]:
        """Get the currently selected repo."""
        if 0 <= self.selected_index < len(self.repos):
            return self.repos[self.selected_index]
        return None


class PreviewPane(ScrollableContainer):
    """Right column showing repo preview."""

    DEFAULT_CSS = """
    PreviewPane {
        width: 2fr;
        height: 100%;
        padding: 1 2;
    }

    PreviewPane .preview-header {
        text-style: bold;
        margin-bottom: 1;
    }

    PreviewPane .preview-meta {
        color: $text-muted;
        margin-bottom: 1;
    }

    PreviewPane .preview-section {
        margin-top: 1;
        margin-bottom: 1;
    }

    PreviewPane .loading {
        width: 100%;
        height: 100%;
        content-align: center middle;
    }

    PreviewPane .readme-loading, PreviewPane .readme-empty {
        color: $text-muted;
    }

    PreviewPane .readme-error {
        color: $error;
    }
    """

    # Debounce before the network fetch: a fast j/k past a repo cancels its
    # worker during this sleep, so passed-over repos cost no API calls.
    README_FETCH_DELAY = 0.2
    SIGN_IN_POLL_INTERVAL = 0.5
    # A failed sign-in is final for the session (Ctrl+R does not retry it),
    # so stop waiting and show the README as unavailable.
    SIGN_IN_TIMEOUT = 30.0
    # Markdown parses and mounts on the event loop (~1s per 35k characters
    # in Textual 0.47.1), so longer READMEs are cut to keep j/k responsive.
    README_MAX_CHARS = 10_000

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.current_repo: Optional[StarredRepo] = None

    def compose(self) -> ComposeResult:
        """Initial composition."""
        yield Static("Select a repo to preview", classes="loading")

    async def show_repo(self, repo: StarredRepo) -> None:
        """Display repo information."""
        self.current_repo = repo

        # Clear existing content
        await self.remove_children()

        content = Text()

        # Header
        content.append(repo.name, style="bold")
        content.append("\n")
        content.append(f"@{repo.owner}/{repo.name}")
        content.append("\n\n")

        # Metadata
        meta_parts = []
        if repo.stars_count:
            meta_parts.append(f"⭐ {repo.stars_count:,}")
        if repo.forks_count:
            meta_parts.append(f"🍴 {repo.forks_count:,}")
        if repo.language:
            meta_parts.append(f"📝 {repo.language}")
        if meta_parts:
            content.append("  ".join(meta_parts))
            content.append("\n\n")

        # Description
        if repo.description:
            content.append("Description", style="bold")
            content.append("\n")
            content.append(repo.description)
            content.append("\n\n")

        # Topics
        if repo.topics:
            content.append("Topics", style="bold")
            content.append("\n")
            content.append(", ".join(f"#{topic}" for topic in repo.topics[:5]))
            content.append("\n\n")

        # Dates
        content.append("Info", style="bold")
        content.append("\n")
        if repo.created_at:
            content.append(f"Created: {repo.created_at.strftime('%Y-%m-%d')}\n")
        if repo.updated_at:
            content.append(f"Updated: {repo.updated_at.strftime('%Y-%m-%d')}\n")
        if repo.starred_at:
            content.append(f"Starred: {repo.starred_at.strftime('%Y-%m-%d')}\n")
        content.append("\n")

        # URL
        if repo.url:
            content.append(repo.url, style=f"link {repo.url}")

        await self.mount(Static(content, classes="preview-info"))
        await self.mount(Static(Text("Loading README..."), classes="readme-slot readme-loading"))
        # exclusive=True cancels the previous repo's README worker.
        self.run_worker(
            self._load_readme(repo), group="readme", exclusive=True, exit_on_error=False
        )

    def _readme_backends(self):
        """Resolve (api_client, cache, readme_ttl) from GangerApp at fetch time.

        api_client is None until background auth finishes, after MillerView
        is built, so it cannot be handed over at construction.
        """
        app = self.app
        return app.api_client, app.cache, app.settings.cache.readme_ttl

    async def _load_readme(self, repo: StarredRepo) -> None:
        """Fetch the README (cache first) and render it, or an error state."""
        try:
            client, cache, ttl = self._readme_backends()
            # Cache rows are keyed by StarredRepo.id (the GraphQL node id),
            # not by the REST id that get_readme puts in RepoMetadata.repo_id.
            cached = await cache.get_repo_metadata(repo.id) if cache else None
            if cached and (client is None or (
                cached.cached_at is not None
                and (datetime.now() - cached.cached_at).total_seconds() < ttl
            )):
                await self._show_readme(repo, cached)
                return

            if client is None:
                # The first repo is selected before auth finishes at startup.
                waiting = Text("Waiting for GitHub sign-in...")
                await self._show_readme_slot(
                    repo, Static(waiting, classes="readme-slot readme-loading")
                )
                waited = 0.0
                while client is None:
                    if waited >= self.SIGN_IN_TIMEOUT:
                        offline = Text(
                            "README unavailable offline: GitHub sign-in did not complete"
                        )
                        await self._show_readme_slot(
                            repo, Static(offline, classes="readme-slot readme-error")
                        )
                        return
                    await asyncio.sleep(self.SIGN_IN_POLL_INTERVAL)
                    waited += self.SIGN_IN_POLL_INTERVAL
                    client, cache, ttl = self._readme_backends()

            await asyncio.sleep(self.README_FETCH_DELAY)
            # get_readme would time.sleep() in the worker thread until the
            # reset, and cancelling the worker does not free that thread.
            limiter = client.rate_limiter
            if limiter.should_wait() and limiter.get_wait_time() > 0:
                limited = Text(
                    f"README unavailable: GitHub rate limit reached, resets at "
                    f"{limiter.reset_time:%H:%M}"
                )
                await self._show_readme_slot(
                    repo, Static(limited, classes="readme-slot readme-error")
                )
                return
            metadata = await asyncio.to_thread(client.get_readme, repo.full_name)

            # get_readme raises on a failed fetch; readme_content None means the
            # repo has no README. Only a real README is cached, so one added
            # later still shows up.
            if cache and metadata and metadata.readme_content is not None:
                try:
                    await cache.set_repo_metadata(dataclasses.replace(metadata, repo_id=repo.id))
                except Exception as e:
                    logger.warning(f"Could not cache README for {repo.full_name}: {e}")

            await self._show_readme(repo, metadata)
        except Exception as e:
            logger.warning(f"Could not load README for {repo.full_name}: {e}")
            error = Text(f"Could not load README: {e}")
            await self._show_readme_slot(repo, Static(error, classes="readme-slot readme-error"))

    async def _show_readme(self, repo: StarredRepo, metadata) -> None:
        """Render a RepoMetadata (or None) into the README slot."""
        if metadata is None or metadata.readme_content is None:
            await self._show_readme_slot(
                repo, Static(Text("No README"), classes="readme-slot readme-empty")
            )
            return
        content = metadata.readme_content
        if len(content) > self.README_MAX_CHARS:
            content = (
                content[: self.README_MAX_CHARS]
                + f"\n\n(README truncated at {self.README_MAX_CHARS:,} characters)\n"
            )
        if metadata.readme_format == "markdown":
            widget = Markdown(content, classes="readme-slot readme")
        else:
            # Text(), not a str: README text may contain `[` (Rich markup).
            widget = Static(Text(content), classes="readme-slot readme")
        await self._show_readme_slot(repo, widget)

    async def _show_readme_slot(self, repo: StarredRepo, widget: Widget) -> None:
        """Replace the README slot, unless the user has moved to another repo."""
        if self.current_repo is not repo:
            return
        await self.query(".readme-slot").remove()
        await self.mount(widget)


class MillerView(Widget):
    """Three-column Miller view container."""

    DEFAULT_CSS = """
    MillerView {
        layout: horizontal;
        width: 100%;
        height: 100%;
    }
    """

    # Track which column has focus (0=folders, 1=repos, 2=preview)
    focused_column = reactive(0)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.folder_column: Optional[FolderColumn] = None
        self.repo_column: Optional[RepoColumn] = None
        self.preview_pane: Optional[PreviewPane] = None

    def compose(self) -> ComposeResult:
        """Create the three columns."""
        self.folder_column = FolderColumn(id="folder-column")
        self.repo_column = RepoColumn(id="repo-column")
        self.preview_pane = PreviewPane(id="preview-pane")

        # Three columns
        with Horizontal():
            yield self.folder_column
            yield self.repo_column
            yield self.preview_pane

    async def set_folders(self, folders: List[VirtualFolder]) -> None:
        """Set folders in the left column."""
        if self.folder_column:
            await self.folder_column.set_folders(folders)

    async def set_repos(self, repos: List[StarredRepo]) -> None:
        """Set repos in the middle column."""
        if self.repo_column:
            await self.repo_column.set_repos(repos)

    async def update_preview(self, repo: StarredRepo) -> None:
        """Update preview pane with repo info."""
        if self.preview_pane:
            await self.preview_pane.show_repo(repo)

    def get_marked_count(self) -> int:
        """Get count of marked repos."""
        if self.repo_column:
            return len(self.repo_column.marked_repos)
        return 0

    def watch_focused_column(self, old_value: int, new_value: int) -> None:
        """Update focus styling when column focus changes."""
        columns = [self.folder_column, self.repo_column, self.preview_pane]

        # Remove focus from old column
        if 0 <= old_value < len(columns) and columns[old_value]:
            columns[old_value].remove_class("focused")

        # Add focus to new column
        if 0 <= new_value < len(columns) and columns[new_value]:
            columns[new_value].add_class("focused")
            columns[new_value].focus()

    async def handle_navigation(self, key: str) -> bool:
        """Handle vim-style navigation keys.

        Returns:
            True if key was handled, False otherwise
        """
        if key == "h":
            # Move left
            if self.focused_column > 0:
                self.focused_column -= 1
            return True

        elif key == "l":
            # Move right
            if self.focused_column < 2:
                self.focused_column += 1
            return True

        elif key == "j":
            # Move down in current column
            if self.focused_column == 0 and self.folder_column:
                self.folder_column.move_selection(1)
            elif self.focused_column == 1 and self.repo_column:
                self.repo_column.move_selection(1)
            return True

        elif key == "k":
            # Move up in current column
            if self.focused_column == 0 and self.folder_column:
                self.folder_column.move_selection(-1)
            elif self.focused_column == 1 and self.repo_column:
                self.repo_column.move_selection(-1)
            return True

        elif key == "space":
            # Toggle mark (only in repo column)
            if self.focused_column == 1 and self.repo_column:
                self.repo_column.toggle_mark()
            return True

        return False

    # Message handlers

    async def on_folder_selected(self, message: FolderSelected) -> None:
        """Handle folder selection."""
        # TODO: Load repos for the selected folder
        pass

    async def on_repo_selected(self, message: RepoSelected) -> None:
        """Handle repo selection."""
        # Update preview
        await self.update_preview(message.repo)
