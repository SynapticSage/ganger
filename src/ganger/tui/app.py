"""Main Ganger TUI application.

Coordinates the overall application flow and UI components.

Modified: 2025-11-08
"""

import asyncio
import sys
from datetime import datetime
from pathlib import Path
from typing import Dict, Optional, List
import logging

# Textual's _fatal_error renders unhandled exceptions via rich.traceback →
# rich.syntax → Pygments PythonLexer. The lexer's first-time compile recurses
# ~300 frames deep; on top of an already-deep async/widget stack the default
# recursionlimit=1000 can be exhausted, replacing the real exception with a
# Pygments "uncompilable regex" cascade. Raise the ceiling so the original
# error is what surfaces.
sys.setrecursionlimit(3000)

from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Container
from textual.widgets import Header, Static
from textual.reactive import reactive
from textual import events

from ..core.auth import GitHubAuth
from ..core.github_client import GitHubAPIClient
from ..core.cache import PersistentCache
from ..core.folder_manager import FolderManager
from ..core.models import VirtualFolder, StarredRepo, Clipboard

from .ui.status_bar import StatusBar
from .ui.help_overlay import HelpOverlay
from .ui.command_input import CommandInput, parse_command
from .ui.search_input import SearchInput
from .ui.miller_view import MillerView

from .messages import (
    FolderSelected,
    RepoSelected,
    RangerCommand,
    SearchQuery,
    RefreshRequested,
    ClipboardOperation,
    SelectionChanged,
    StatusMessage,
    ErrorMessage,
    RateLimitUpdate,
)
from .ui.modals import FolderCreationModal, FolderCreated

from .keybindings import registry
from .commands import HANDLERS
from ..config.settings import Settings


logger = logging.getLogger(__name__)


class GangerApp(App):
    """Main application class for Ganger."""

    DEFAULT_CONFIG_DIR = Path.home() / ".config" / "ganger"
    CSS_PATH = "app.tcss"
    TITLE = "Ganger"
    SUB_TITLE = "GitHub Stars Manager"

    # Keybindings
    BINDINGS = [
        Binding("q", "quit", "Quit"),
        Binding("?", "help", "Help"),
        Binding(":", "command_mode", "Command"),
        Binding("/", "search", "Search"),
        Binding("u", "undo", "Undo"),
        Binding("U", "redo", "Redo"),
        Binding("ctrl+r", "refresh", "Refresh"),
        Binding("ctrl+shift+r", "refresh_all", "Refresh All"),
        Binding("ctrl+q", "force_quit", "Force Quit", show=False),
    ]

    # Keys that open a two-key ranger chord (gg, gn, gd, dd, yy, pp).
    # Adding a key here that is ALSO in BINDINGS requires `_consume_key`'s
    # prevent_default: arming the prefix would otherwise fire the binding too.
    _CHORD_PREFIXES = frozenset({"g", "d", "y", "p"})

    # Reactive attributes
    show_help = reactive(False)
    command_mode = reactive(False)

    def __init__(
        self,
        config_dir: Optional[Path] = None,
        use_cache: bool = True,
    ):
        """Initialize the application.

        Args:
            config_dir: Configuration directory path
            use_cache: Whether to use offline cache
        """
        super().__init__()

        self.config_dir = config_dir or self.DEFAULT_CONFIG_DIR
        self.use_cache = use_cache

        # Core components (initialized in on_mount)
        self.auth: Optional[GitHubAuth] = None
        self.api_client: Optional[GitHubAPIClient] = None
        self.cache: Optional[PersistentCache] = None
        self.folder_manager: Optional[FolderManager] = None
        self._clipboard = Clipboard()

        # Data
        self.folders: List[VirtualFolder] = []
        self.current_folder: Optional[VirtualFolder] = None
        self.current_repos: List[StarredRepo] = []
        self.current_repo: Optional[StarredRepo] = None
        self.folders_loaded: bool = False

        # In-memory folder_id -> repos cache. Skips the SQLite round-trip on
        # repeat folder selection (j/k navigation hits the same folder often).
        # Invalidated whenever load_folders() runs or folder contents mutate.
        self._folder_repos_cache: Dict[str, List[StarredRepo]] = {}

        # Settings
        self.settings = Settings.load(self.config_dir / "config.yaml")

        # Ranger command state
        self._pending_command: Optional[str] = None

        # UI components
        self.miller_view: Optional[MillerView] = None
        self.status_bar: Optional[StatusBar] = None
        self.help_overlay: Optional[HelpOverlay] = None
        self.command_input: Optional[CommandInput] = None
        self.search_input: Optional[SearchInput] = None

    def _resolve_config_path(self, path_value: str) -> Path:
        """Resolve a configured path relative to the active config directory."""
        resolved = Path(path_value).expanduser()
        if resolved.is_absolute():
            return resolved
        return self.config_dir / resolved

    def _resolve_cache_path(self) -> Path:
        """Resolve the cache path, respecting custom config roots and overrides."""
        default_cache_path = Settings().cache.db_path
        if (
            self.config_dir != self.DEFAULT_CONFIG_DIR
            and self.settings.cache.db_path == default_cache_path
        ):
            return self.config_dir / "cache.db"
        return self._resolve_config_path(self.settings.cache.db_path)

    def _resolve_token_file(self) -> Path:
        """Resolve the token file for this app instance."""
        return self.config_dir / "token.json"

    def compose(self) -> ComposeResult:
        """Create the application layout."""
        yield Header()

        # Main content area (MillerView will be added here)
        with Container(id="main-container"):
            yield Static("Initializing...", id="loading-message")

        # Search input (hidden by default, docked at top)
        self.search_input = SearchInput(
            on_search=lambda query: self.post_message(SearchQuery(query)),
            on_cancel=self.cancel_search,
            id="search-input"
        )
        yield self.search_input

        # Command input (hidden by default, docked at bottom)
        self.command_input = CommandInput(
            on_submit=lambda cmd: self.call_later(self.execute_command, cmd),
            on_cancel=self.cancel_command,
            id="command-input"
        )
        yield self.command_input

        # Status bar at bottom
        yield StatusBar(id="status-bar")

        # Help overlay (hidden by default)
        self.help_overlay = HelpOverlay()
        yield self.help_overlay

    async def _ensure_default_folders_local(self) -> None:
        """Ensure default folders exist without waiting for GitHub sync."""
        if not self.cache or not self.folder_manager:
            return

        from ..core.data_loader import DataLoader

        # `ensure_default_folders` only touches cache/settings, so api_client is unused here.
        loader = DataLoader(
            api_client=None,  # type: ignore[arg-type]
            cache=self.cache,
            folder_manager=self.folder_manager,
            settings=self.settings,
        )
        await loader.ensure_default_folders()

    def _handle_exception(self, error: Exception) -> None:
        """Bypass Textual's Rich/Pygments-based traceback renderer.

        The default `_fatal_error` builds a `rich.traceback.Traceback`, which
        forces a cold compile of Pygments' PythonLexer. Pygments does not
        cache *failed* compilations — every retry starts over, sitting on a
        deeper stack than the last. The result is a self-amplifying cascade
        that buries the original exception under megabytes of "uncompilable
        regex" noise. Write the real traceback to stderr and the log, then
        exit. No rendering, no cascade.
        """
        import traceback

        formatted = "".join(
            traceback.format_exception(type(error), error, error.__traceback__)
        )
        logger.error("Unhandled exception in TUI:\n%s", formatted)
        try:
            sys.stderr.write("\n=== Ganger unhandled exception ===\n")
            sys.stderr.write(formatted)
            sys.stderr.flush()
        except Exception:
            pass
        self._return_code = 1
        self.exit(return_code=1)

    def _select_folder(self, folder_id: Optional[str] = None) -> None:
        """Select a folder by id, or fall back to the first folder."""
        if not self.miller_view or not self.miller_view.folder_column or not self.folders:
            return

        selected_index = 0
        if folder_id is not None:
            for i, folder in enumerate(self.folders):
                if folder.id == folder_id:
                    selected_index = i
                    break

        # Set current_folder here: when the index is unchanged (0 at startup) the
        # reactive does not fire, no FolderSelected is posted, and ctrl+r/:refresh
        # would see no folder while one is highlighted.
        self.current_folder = self.folders[selected_index]
        self.miller_view.folder_column.selected_index = selected_index

    async def on_mount(self) -> None:
        """Initialize the application after mounting."""
        try:
            # Load CSS
            await self._load_stylesheet()

            # Initialize cache FIRST (fast, required for offline mode)
            cache_path = self._resolve_cache_path()
            self.cache = PersistentCache(
                db_path=cache_path,
                ttl_seconds=self.settings.cache.repos_ttl
            )
            await self.cache.initialize()

            # Initialize folder manager
            self.folder_manager = FolderManager(self.cache)

            # Create and mount MillerView IMMEDIATELY (don't wait for auth)
            loading_msg = self.query_one("#loading-message")
            await loading_msg.remove()

            container = self.query_one("#main-container")
            self.miller_view = MillerView(id="miller-view")
            await container.mount(self.miller_view)

            # Get status bar reference
            self.status_bar = self.query_one("#status-bar", StatusBar)

            # Load cached data immediately for fast startup
            await self._load_cached_data()

            # Start background initialization (auth + fresh data)
            # Use create_task so UI remains responsive
            asyncio.create_task(self._background_initialize())

        except Exception as e:
            logger.error(f"Error during initialization: {e}", exc_info=True)
            self.notify(f"Initialization error: {e}", severity="error")
            self.exit(1)

    async def _cache_is_fresh(self) -> bool:
        """Return True if the starred-repo cache is within its TTL.

        Uses the canonical sync-completion timestamp written by
        set_starred_sync_state — not MAX(cached_at), which is an unreliable
        proxy when incremental syncs upsert rows at staggered times.
        """
        if not self.cache:
            return False
        sync_state = await self.cache.get_starred_sync_state()
        updated_at = sync_state["updated_at"]
        if not sync_state["complete"] or updated_at is None:
            return False
        age = (datetime.now() - updated_at).total_seconds()
        return age < self.settings.cache.repos_ttl

    async def _load_cached_data(self) -> None:
        """Load cached folders/repos for immediate display."""
        try:
            # Ensure the local folder skeleton exists even before GitHub sync.
            await self._ensure_default_folders_local()

            # Load folders from cache (fast)
            await self.load_folders(update_status=False)

            # If we have folders, select the current or first one.
            self._select_folder(self.current_folder.id if self.current_folder else None)
            # Selecting index 0 at startup does not change the folder column's
            # reactive, so no FolderSelected fires: load the repo pane here, or it
            # stays empty until Ctrl+R.
            await self._refresh_current_folder()

            if self.status_bar:
                self.status_bar.update_status("Loading...", "")

        except Exception as e:
            logger.warning(f"Could not load cached data: {e}")

    async def _background_initialize(self) -> None:
        """Run authentication and data loading in background.

        This runs after the UI is already visible, keeping it responsive.
        """
        try:
            # Setup authentication (may take time for OAuth or network)
            await self.setup_authentication()

            # Load fresh data if authenticated
            if self.api_client:
                # Skip the API refresh if the cache is already fresh. The user
                # was reporting "sometimes reloads all stars on startup" — the
                # culprit was that we re-entered initialize_data unconditionally
                # and re-evaluated freshness inside load_starred_repos, which
                # could mis-fire. Decide here, once, with the canonical metadata.
                if await self._cache_is_fresh():
                    if self.status_bar:
                        self.status_bar.update_status("Ready (cached)", "")
                    logger.info("Starred-repo cache is fresh; skipping API sync")
                    return
                await self.initialize_data()
            else:
                # No API client - stay in offline mode
                if self.status_bar:
                    self.status_bar.update_status(
                        "Offline mode - Ctrl+R to sync",
                        ""
                    )
                self.notify("Offline mode. Press Ctrl+R when authenticated.", timeout=5)

        except Exception as e:
            logger.error(f"Background initialization failed: {e}", exc_info=True)
            # Don't crash the app - just notify user
            self.notify(f"Sync failed: {e}. Using cached data.", severity="warning", timeout=5)
            if self.status_bar:
                self.status_bar.update_status("Offline (sync failed)", "")

    async def _load_stylesheet(self) -> None:
        """Load application stylesheet."""
        try:
            from pathlib import Path as _Path
            candidates = [
                _Path(__file__).with_name("app.tcss"),
                _Path.cwd() / "src" / "ganger" / "tui" / "app.tcss",
                _Path.cwd() / "app.tcss",
            ]
            for css_path in candidates:
                if css_path.is_file():
                    self.stylesheet.read(css_path)
                    logger.info(f"Loaded stylesheet from {css_path}")
                    break
        except Exception as e:
            logger.warning(f"Could not load stylesheet: {e}")

    async def setup_authentication(self) -> None:
        """Setup GitHub API authentication."""
        try:
            if self.status_bar:
                self.status_bar.update_status("Authenticating with GitHub...", "")

            # Use silent mode to suppress console output (we're in TUI)
            self.auth = GitHubAuth(
                token_file=self._resolve_token_file(),
                auth_method=self.settings.github.auth_method,
                silent=True,
                token=self.settings.github.token,
            )
            # Run blocking authentication in thread pool to avoid blocking event loop
            await asyncio.to_thread(self.auth.authenticate)
            token = self.auth.get_token()

            if not token:
                raise ValueError("Authentication failed")

            self.api_client = GitHubAPIClient(
                auth=self.auth,
                rate_limit_buffer=self.settings.github.rate_limit_buffer
            )

            logger.info("GitHub authentication successful")
            if self.status_bar:
                self.status_bar.update_status("Authenticated", "")

        except Exception as e:
            logger.error(f"Authentication failed: {e}", exc_info=True)
            self.notify(
                "GitHub auth failed. Run 'ganger auth' or set GITHUB_TOKEN.",
                severity="warning",
                timeout=5
            )
            # Don't raise - continue in offline mode with cached data
            # User can still browse cached folders and repos

    async def initialize_data(self, force_refresh: bool = False, lazy: bool = True) -> None:
        """Load initial data (starred repos, folders).

        Args:
            force_refresh: Force fetch from GitHub API
            lazy: If True, defer heavy operations (sync, categorization) to background
        """
        try:
            if not self.api_client or not self.folder_manager:
                logger.error("API client or folder manager not initialized")
                return

            # Update status to show we're syncing
            if self.status_bar:
                self.status_bar.update_status("Syncing with GitHub...", "")

            # Create data loader with progress callback
            from ..core.data_loader import DataLoader
            loader = DataLoader(
                self.api_client,
                self.cache,
                self.folder_manager,
                self.settings,
                progress_callback=self._on_progress,
                repo_sync_callback=self._on_repo_sync_progress,
            )

            # Ensure default folders exist
            folders = await loader.ensure_default_folders()
            logger.info(f"Ensured {len(folders)} default folders exist")

            # Load the folder skeleton into the UI before the full repo sync completes.
            await self.load_folders(update_status=False)
            self._select_folder(self.current_folder.id if self.current_folder else None)

            # Load starred repos (from cache or API)
            repos = await loader.load_starred_repos(force_refresh=force_refresh)

            if self.status_bar:
                self.status_bar.update_status(f"Loaded {len(repos)} repos", "")

            # Refresh the folder list and reload the current selection now that repo data is cached.
            await self.load_folders(update_status=False)
            self._select_folder(self.current_folder.id if self.current_folder else None)

            # Show ready status early
            if self.status_bar:
                self.status_bar.update_status("Ready", "")
            self.notify(f"Synced {len(repos)} starred repos", timeout=2)

            # Defer heavy operations to background for lazy loading
            if lazy:
                asyncio.create_task(self._deferred_sync(loader, repos))
            else:
                # Run sync operations immediately
                await loader.sync_all_stars_folder(repos)
                if self.settings.behavior.auto_categorize:
                    await loader.auto_categorize_all(repos)
                # Refresh folders after sync
                await self.load_folders(update_status=False)
                if self.status_bar:
                    self.status_bar.clear_progress()

        except Exception as e:
            logger.error(f"Error loading data: {e}", exc_info=True)
            self.notify(f"Error loading data: {e}", severity="warning", timeout=5)
            # Don't crash - keep using cached data

    async def _on_progress(self, label: str, current: int, total: int) -> None:
        """Handle progress updates from data loader.

        Args:
            label: Progress label (e.g., "Syncing")
            current: Current progress value
            total: Total value for 100%
        """
        if self.status_bar:
            self.status_bar.show_progress(label, current, total)

    async def _on_repo_sync_progress(
        self,
        cached_count: int,
        total_count: Optional[int],
    ) -> None:
        """Refresh folder counts and `All Stars` contents during an incremental sync."""
        if self.status_bar:
            if total_count is not None:
                self.status_bar.update_status(
                    f"Syncing with GitHub... {cached_count}/{total_count}",
                    "",
                )
            else:
                self.status_bar.update_status(
                    f"Syncing with GitHub... {cached_count}",
                    "",
                )

        await self.load_folders(update_status=False)

        if self.current_folder and self.current_folder.id == "all-stars":
            await self._refresh_current_folder()

    async def _deferred_sync(self, loader, repos) -> None:
        """Run deferred sync operations in background.

        This improves perceived startup time by deferring heavy
        operations until after the UI is responsive.
        """
        try:
            # Small delay to let UI settle
            await asyncio.sleep(0.5)

            # Sync "All Stars" folder in background (with progress)
            await loader.sync_all_stars_folder(repos)

            # Auto-categorize if enabled
            if self.settings.behavior.auto_categorize:
                await loader.auto_categorize_all(repos)

            # Refresh folders to show updated counts
            await self.load_folders(update_status=False)

            # Clear progress and restore hints
            if self.status_bar:
                self.status_bar.clear_progress()

            logger.info("Deferred sync completed")

        except Exception as e:
            logger.warning(f"Deferred sync failed: {e}")
            # Clear progress on error too
            if self.status_bar:
                self.status_bar.clear_progress()

    async def _refresh_current_folder(self) -> None:
        """Refresh the repo pane for the currently selected folder."""
        if not self.current_folder or not self.folder_manager or not self.miller_view:
            return

        # Bypass and refresh the in-memory cache for this folder.
        self._folder_repos_cache.pop(self.current_folder.id, None)
        self.current_repos = await self.folder_manager.get_folder_repos(self.current_folder.id)
        self._folder_repos_cache[self.current_folder.id] = self.current_repos
        await self.miller_view.set_repos(self.current_repos)

        if self.status_bar:
            self.status_bar.update_context(
                f"{self.current_folder.name} ({len(self.current_repos)})",
                selected_count=self.miller_view.get_marked_count(),
            )

    async def load_folders(self, update_status: bool = True) -> None:
        """Load virtual folders and starred repos."""
        try:
            if not self.folder_manager:
                logger.error("Folder manager not initialized")
                return

            # Folder set or counts may have changed; the per-folder repo cache
            # is now potentially stale.
            self._folder_repos_cache.clear()

            # Get all folders
            self.folders = await self.folder_manager.get_all_folders()

            # Update MillerView with folders
            if self.miller_view:
                await self.miller_view.set_folders(self.folders)

            self.folders_loaded = True

            if self.status_bar and update_status:
                self.status_bar.update_status(
                    f"Loaded {len(self.folders)} folders",
                    ""
                )

            logger.info(f"Loaded {len(self.folders)} folders")

        except Exception as e:
            logger.error(f"Error loading folders: {e}", exc_info=True)
            self.notify(f"Error loading folders: {e}", severity="error")

    # Action handlers

    def action_help(self) -> None:
        """Toggle help overlay."""
        if self.help_overlay:
            if self.show_help:
                self.help_overlay.hide()
            else:
                self.help_overlay.show()
            self.show_help = not self.show_help

    def action_command_mode(self) -> None:
        """Enter command mode."""
        if self.command_input:
            self.command_input.show()
            self.command_mode = True

    def action_search(self) -> None:
        """Enter search mode."""
        if self.search_input:
            self.search_input.show()

    def action_refresh(self) -> None:
        """Refresh current view."""
        self.post_message(RefreshRequested(refresh_all=False))

    def action_refresh_all(self) -> None:
        """Refresh all data."""
        self.post_message(RefreshRequested(refresh_all=True))

    def action_undo(self) -> None:
        """Undo last operation."""
        # TODO: Implement undo/redo
        self.notify("Undo not yet implemented", timeout=2)

    def action_redo(self) -> None:
        """Redo last undone operation."""
        # TODO: Implement undo/redo
        self.notify("Redo not yet implemented", timeout=2)

    def action_force_quit(self) -> None:
        """Force quit the application."""
        self.exit()

    async def action_create_folder(self) -> None:
        """Show folder creation modal."""
        await self.push_screen(FolderCreationModal())

    async def action_delete_folder(self) -> None:
        """Delete the currently selected folder if empty."""
        try:
            if not self.current_folder or not self.folder_manager:
                return

            # Check if folder is empty
            repos = await self.folder_manager.get_folder_repos(self.current_folder.id)
            if repos:
                self.notify(
                    f"Cannot delete '{self.current_folder.name}': folder contains {len(repos)} repo(s)",
                    severity="warning",
                    timeout=3
                )
                return

            # Don't allow deleting "All Stars"
            if self.current_folder.id == "all-stars":
                self.notify("Cannot delete 'All Stars' folder", severity="warning")
                return

            # Delete folder
            await self.cache.delete_virtual_folder(self.current_folder.id)

            # Refresh folders
            await self.load_folders()

            # Auto-select first folder
            if self.miller_view and self.miller_view.folder_column and self.folders:
                self.miller_view.folder_column.selected_index = 0

            self.notify(f"Deleted folder '{self.current_folder.name}'", timeout=2)
            self.current_folder = None

        except Exception as e:
            logger.error(f"Error deleting folder: {e}", exc_info=True)
            self.notify(f"Error deleting folder: {e}", severity="error")

    # Command execution

    def cancel_command(self) -> None:
        """Cancel command mode."""
        self.command_mode = False

    def cancel_search(self) -> None:
        """Cancel search mode."""
        pass  # Search input handles hiding itself

    async def execute_command(self, command: str) -> None:
        """Execute a command from command mode.

        Args:
            command: Command string (e.g., ':sort stars desc')
        """
        try:
            cmd_name, args = parse_command(command)

            if not cmd_name:
                return

            # Look up command handler
            cmd = registry.get_command(cmd_name)
            if not cmd:
                self.notify(f"Unknown command: {cmd_name}", severity="error")
                return

            handler = HANDLERS.get(cmd.name)
            if handler is None:
                self.notify(f"Command '{cmd.name}' not yet implemented", timeout=2)
                return
            await handler(self, args)

        except Exception as e:
            logger.error(f"Error executing command '{command}': {e}", exc_info=True)
            self.notify(f"Error: {e}", severity="error")

    # Message handlers

    async def on_status_message(self, message: StatusMessage) -> None:
        """Handle status messages."""
        if self.status_bar:
            self.status_bar.show_message(message.message, duration=message.duration)

    async def on_error_message(self, message: ErrorMessage) -> None:
        """Handle error messages."""
        self.notify(message.message, severity="error", timeout=5)

    async def on_rate_limit_update(self, message: RateLimitUpdate) -> None:
        """Handle rate limit updates."""
        if self.status_bar:
            rate_str = f"{message.remaining}/{message.total}"
            self.status_bar.update_status("", rate_str)

    async def on_refresh_requested(self, message: RefreshRequested) -> None:
        """Handle refresh requests."""
        try:
            # Same handler as `:refresh [all]`, so the keys and the palette agree.
            await HANDLERS["refresh"](self, ["all"] if message.refresh_all else [])

        except Exception as e:
            logger.error(f"Refresh error: {e}", exc_info=True)
            self.notify(f"Refresh error: {e}", severity="error")

    async def on_folder_selected(self, message: FolderSelected) -> None:
        """Handle folder selection - load repos for the folder."""
        try:
            if not self.folder_manager:
                return

            self.current_folder = message.folder
            folder_id = message.folder.id

            # Hit the in-memory cache before SQLite. j/k navigation typically
            # revisits the same handful of folders; SQLite + StarredRepo
            # deserialization is wasted work after the first visit.
            cached_repos = self._folder_repos_cache.get(folder_id)
            if cached_repos is not None:
                self.current_repos = cached_repos
            else:
                if self.status_bar:
                    self.status_bar.update_status(
                        f"Loading {message.folder.name}...", ""
                    )
                self.current_repos = await self.folder_manager.get_folder_repos(
                    folder_id
                )
                self._folder_repos_cache[folder_id] = self.current_repos

            # Update MillerView
            if self.miller_view:
                await self.miller_view.set_repos(self.current_repos)

            # Update status bar with folder context
            if self.status_bar:
                self.status_bar.update_context(
                    f"{message.folder.name} ({len(self.current_repos)})",
                    selected_count=self.miller_view.get_marked_count() if self.miller_view else 0
                )
                # Clear loading status
                self.status_bar.update_hints()

        except Exception as e:
            logger.error(f"Error loading repos for folder: {e}", exc_info=True)
            self.notify(f"Error loading repos: {e}", severity="error")
            if self.status_bar:
                self.status_bar.update_hints()

    async def on_repo_selected(self, message: RepoSelected) -> None:
        """Handle repo selection - update preview."""
        self.current_repo = message.repo

        # MillerView handles updating the preview pane itself

    async def on_selection_changed(self, message: SelectionChanged) -> None:
        """Handle selection count changes."""
        if self.status_bar and self.current_folder:
            self.status_bar.update_context(
                self.current_folder.name,
                selected_count=message.selected_count
            )

    async def on_folder_created(self, message: FolderCreated) -> None:
        """Handle folder creation. Routes through folder_manager so the
        kind/auto_tags validation rules apply (Codex finding #7)."""
        try:
            if not self.folder_manager:
                return

            # Folders created from the TUI today don't yet have a kind
            # selector (slice 7 adds one). Until then, infer from auto_tags:
            # any tags -> rule, otherwise -> curated. The folder_manager
            # validation does the same fallback.
            folder = await self.folder_manager.create_folder(
                name=message.name,
                auto_tags=message.auto_tags or [],
                description=getattr(message, "description", "") or "",
            )

            # Auto-categorize if tags provided. The folder_manager's
            # auto_categorize_repo will only act on rule/hybrid kinds.
            if folder.auto_tags and self.settings.behavior.auto_categorize:
                all_repos = await self.cache.get_starred_repos()
                if all_repos:
                    for repo in all_repos:
                        if folder.matches_repo(repo):
                            await self.cache.add_repo_to_folder(
                                repo_id=repo.id,
                                folder_id=folder.id,
                                is_manual=False,
                            )

            # Refresh folders
            await self.load_folders()

            self.notify(f"Created folder '{folder.name}'", timeout=2)

        except Exception as e:
            logger.error(f"Error creating folder: {e}", exc_info=True)
            self.notify(f"Error creating folder: {e}", severity="error")

    async def on_search_query(self, message: SearchQuery) -> None:
        """Handle search query."""
        try:
            query = message.query.lower()

            if not query or not self.miller_view:
                # Clear search
                if self.miller_view:
                    if self.miller_view.folder_column:
                        self.miller_view.folder_column.search_matches = []
                        await self.miller_view.folder_column.refresh_display()
                    if self.miller_view.repo_column:
                        self.miller_view.repo_column.search_matches = []
                        await self.miller_view.repo_column.refresh_display()
                return

            # Search in current context
            if self.miller_view.focused_column == 0:
                # Search folders
                matches = []
                for i, folder in enumerate(self.folders):
                    if query in folder.name.lower():
                        matches.append(i)

                if self.miller_view.folder_column:
                    self.miller_view.folder_column.search_matches = matches
                    await self.miller_view.folder_column.refresh_display()

                self.notify(f"Found {len(matches)} folder(s)", timeout=2)

            elif self.miller_view.focused_column == 1:
                # Search repos
                matches = []
                for i, repo in enumerate(self.current_repos):
                    if (query in repo.name.lower() or
                        (repo.description and query in repo.description.lower()) or
                        query in repo.owner.lower()):
                        matches.append(i)

                if self.miller_view.repo_column:
                    self.miller_view.repo_column.search_matches = matches
                    await self.miller_view.repo_column.refresh_display()

                self.notify(f"Found {len(matches)} repo(s)", timeout=2)

        except Exception as e:
            logger.error(f"Search error: {e}", exc_info=True)
            self.notify(f"Search error: {e}", severity="error")

    async def on_ranger_command(self, message: RangerCommand) -> None:
        """Handle ranger-style commands (dd, yy, pp)."""
        try:
            if not self.miller_view or not self.folder_manager:
                return

            repo_column = self.miller_view.repo_column
            if not repo_column:
                return

            if message.command == "copy":
                # yy - Copy marked repos (or current if none marked)
                repos = repo_column.get_marked_repos()
                if not repos:
                    selected = repo_column.get_selected_repo()
                    repos = [selected] if selected else []

                if repos:
                    self.folder_manager.clipboard_copy(
                        repos,
                        source_folder_id=self.current_folder.id if self.current_folder else None
                    )
                    self.notify(f"Copied {len(repos)} repo(s)", timeout=2)
                else:
                    self.notify("No repos to copy", timeout=2)

            elif message.command == "cut":
                # dd - Cut marked repos (or current if none marked)
                repos = repo_column.get_marked_repos()
                if not repos:
                    selected = repo_column.get_selected_repo()
                    repos = [selected] if selected else []

                if repos and self.current_folder:
                    self.folder_manager.clipboard_cut(repos, self.current_folder.id)
                    self.notify(f"Cut {len(repos)} repo(s)", timeout=2)
                elif not self.current_folder:
                    self.notify("Cannot cut: no folder selected", severity="warning")
                else:
                    self.notify("No repos to cut", timeout=2)

            elif message.command == "paste":
                # pp - Paste from clipboard
                if not self.current_folder:
                    self.notify("Cannot paste: no folder selected", severity="warning")
                    return

                status = self.folder_manager.clipboard_status()
                if status["is_empty"]:
                    self.notify("Clipboard is empty", timeout=2)
                    return

                count = await self.folder_manager.clipboard_paste(self.current_folder.id)

                # Refresh folder display
                await self.load_folders()

                # Refresh current folder's repos
                if self.current_folder:
                    repos = await self.folder_manager.get_folder_repos(self.current_folder.id)
                    if self.miller_view:
                        await self.miller_view.set_repos(repos)

                operation = status["operation"]
                self.notify(f"{operation.capitalize()}d {count} repo(s)", timeout=2)

        except Exception as e:
            logger.error(f"Error handling ranger command '{message.command}': {e}", exc_info=True)
            self.notify(f"Error: {e}", severity="error")

    def _consume_key(self, event: events.Key) -> None:
        """Fully consume a key event so no binding also fires for it.

        `event.stop()` alone is not enough here. It only halts bubbling to a parent,
        and this App is the root of the chain. `App._on_key` — which runs
        `check_bindings()` — is dispatched from the same MRO walk as this handler and
        ignores `_stop_propagation`; only `prevent_default()` sets `_no_default_action`,
        which is what actually breaks that loop. Priority bindings (e.g. Textual's default
        ctrl+c) are checked before the key is forwarded here at all, so they can never
        be consumed.
        """
        event.prevent_default()
        event.stop()

    async def _dispatch_chord(self, chord: str) -> bool:
        """Run a two-key ranger chord.

        Returns True if the chord is *recognized* — not whether it did anything. A
        recognized chord whose context guard declines (e.g. `gd` outside the folder
        column) is still recognized, so the caller must not report it as unimplemented.
        """
        if chord == "gg":
            if self.miller_view:
                if self.miller_view.focused_column == 0 and self.miller_view.folder_column:
                    self.miller_view.folder_column.select_first()
                elif self.miller_view.focused_column == 1 and self.miller_view.repo_column:
                    self.miller_view.repo_column.select_first()
        elif chord == "gn":
            await self.action_create_folder()
        elif chord == "gd":
            if self.miller_view and self.miller_view.focused_column == 0:
                await self.action_delete_folder()
            else:
                # Recognized, but not applicable here. Saying nothing would re-create the
                # silent swallow this whole change exists to remove.
                self.notify("gd: only in the folder column", timeout=2)
        elif chord == "dd":
            self.post_message(RangerCommand("cut"))
        elif chord == "yy":
            self.post_message(RangerCommand("copy"))
        elif chord == "pp":
            self.post_message(RangerCommand("paste"))
        else:
            return False
        return True

    async def on_key(self, event: events.Key) -> None:
        """Handle keyboard events."""
        # Chords and navigation belong to the base screen. Textual scopes *bindings* to
        # the active screen but not *handlers*, so keys still bubble here from a pushed
        # modal — without this guard, `gn` inside the folder-creation modal opens a
        # second one, and `dd` mutates the clipboard behind it. (Depth, not `self.screen`,
        # which raises ScreenStackError before the app is mounted.)
        if len(self.screen_stack) > 1:
            # A modal owns the keyboard, so drop any half-typed chord. Without this, a
            # prefix armed before the modal opened would survive it and the first key
            # afterwards would complete the chord — the same bug, across a screen boundary.
            self._pending_command = None
            return

        # A live chord prefix owns the next keystroke and is cleared on *every* path.
        # The navigation branch below used to return early without clearing it, so a
        # stale prefix desynchronized every chord that followed: after `d`,`j` a single
        # `d` completed `dd` (cut), and `gg` needed a third `g`.
        if self._pending_command:
            chord = self._pending_command + event.key
            self._pending_command = None

            if await self._dispatch_chord(chord):
                self._consume_key(event)
                return

            if chord in registry.keybindings:
                # Advertised in the help overlay but not implemented. Say so, rather
                # than swallowing the keystroke with no feedback at all.
                self.notify(f"{chord}: not yet implemented", timeout=2)
                self._consume_key(event)
                return

            # Not a chord at all (`dj`, `descape`, `dquestion_mark`): fall through, so
            # the key keeps whatever meaning it would have had on its own.

        # Let MillerView handle navigation keys
        if self.miller_view:
            handled = await self.miller_view.handle_navigation(event.key)
            if handled:
                self._consume_key(event)
                return

        # Check for first key of double-key commands
        if event.key in self._CHORD_PREFIXES:
            self._pending_command = event.key
            self._consume_key(event)
            return


async def run_app(config_dir: Optional[Path] = None) -> None:
    """Run the Ganger TUI application.

    Args:
        config_dir: Optional configuration directory path
    """
    app = GangerApp(config_dir=config_dir)
    await app.run_async()


if __name__ == "__main__":
    asyncio.run(run_app())
