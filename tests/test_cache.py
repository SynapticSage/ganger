"""
Tests for persistent cache.

Modified: 2025-11-07
"""

import pytest
import pytest_asyncio
import aiosqlite
from pathlib import Path
from datetime import datetime, timezone
from ganger.core.cache import PersistentCache
from ganger.core.models import StarredRepo, VirtualFolder, RepoMetadata
from ganger.core.exceptions import CacheError


@pytest_asyncio.fixture
async def cache(tmp_path):
    """Create a temporary cache for testing."""
    db_path = tmp_path / "test.db"
    cache = PersistentCache(db_path=db_path, ttl_seconds=3600)
    await cache.initialize()
    return cache


@pytest.fixture
def sample_repos():
    """Create sample repos for testing."""
    return [
        StarredRepo(
            id="1",
            full_name="octocat/Hello-World",
            name="Hello-World",
            owner="octocat",
            description="Test repo 1",
            stars_count=1000,
            language="Python",
            topics=["python", "test"],
        ),
        StarredRepo(
            id="2",
            full_name="test/repo2",
            name="repo2",
            owner="test",
            description="Test repo 2",
            stars_count=500,
            language="JavaScript",
            topics=["javascript", "web"],
        ),
    ]


@pytest.fixture
def sample_folder():
    """Create a sample virtual folder."""
    return VirtualFolder(
        id="folder1",
        name="Python Projects",
        auto_tags=["python"],
        description="Python-related repos",
        created_at=datetime.now(timezone.utc),
    )


class TestCacheInitialization:
    """Test cache initialization."""

    @pytest.mark.asyncio
    async def test_init_creates_tables(self, tmp_path):
        """Test that initialization creates all tables."""
        db_path = tmp_path / "test.db"
        cache = PersistentCache(db_path=db_path)
        await cache.initialize()

        assert db_path.exists()

        # Verify tables exist
        import aiosqlite

        async with aiosqlite.connect(db_path) as db:
            cursor = await db.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            )
            tables = [row[0] for row in await cursor.fetchall()]

            assert "starred_repos" in tables
            assert "virtual_folders" in tables
            assert "folder_repos" in tables
            assert "repo_metadata" in tables
            assert "metadata" in tables


class TestStarredReposOperations:
    """Test starred repos operations."""

    @pytest.mark.asyncio
    async def test_set_and_get_starred_repos(self, cache, sample_repos):
        """Test caching and retrieving starred repos."""
        await cache.set_starred_repos(sample_repos)

        repos = await cache.get_starred_repos()

        assert repos is not None
        assert len(repos) == 2
        assert repos[0].full_name == "octocat/Hello-World"
        assert repos[1].full_name == "test/repo2"

    @pytest.mark.asyncio
    async def test_get_starred_repos_empty(self, cache):
        """Test getting repos when cache is empty."""
        repos = await cache.get_starred_repos()
        assert repos is None

    @pytest.mark.asyncio
    async def test_get_single_repo(self, cache, sample_repos):
        """Test getting a single repo by ID."""
        await cache.set_starred_repos(sample_repos)

        repo = await cache.get_repo("1")

        assert repo is not None
        assert repo.full_name == "octocat/Hello-World"
        assert repo.language == "Python"

    @pytest.mark.asyncio
    async def test_get_repo_not_found(self, cache):
        """Test getting a non-existent repo."""
        repo = await cache.get_repo("nonexistent")
        assert repo is None

    @pytest.mark.asyncio
    async def test_invalidate_repos(self, cache, sample_repos):
        """Test invalidating repos cache."""
        await cache.set_starred_repos(sample_repos)

        repos = await cache.get_starred_repos()
        assert repos is not None

        await cache.invalidate_repos()

        repos = await cache.get_starred_repos()
        assert repos is None

    @pytest.mark.asyncio
    async def test_get_starred_repos_uses_sync_timestamp_for_freshness(self, cache, sample_repos):
        """Partial syncs should stay fresh based on the latest sync activity, not the oldest row."""
        await cache.upsert_starred_repos(sample_repos)

        old_timestamp = "2000-01-01T00:00:00"
        async with aiosqlite.connect(cache.db_path) as db:
            await db.execute(
                "UPDATE starred_repos SET cached_at = ?, accessed_at = ? WHERE id = ?",
                (old_timestamp, old_timestamp, sample_repos[0].id),
            )
            await db.commit()

        await cache.set_starred_sync_state(
            cached_count=len(sample_repos),
            total_count=10,
            cursor="cursor-2",
            complete=False,
        )

        repos = await cache.get_starred_repos()
        assert repos is not None
        assert len(repos) == len(sample_repos)

    @pytest.mark.asyncio
    async def test_set_starred_repos_preserves_existing_folder_links(
        self, cache, sample_repos, sample_folder
    ):
        """Refreshing cached repos should not drop folder membership for retained repos."""
        await cache.set_starred_repos(sample_repos)
        await cache.create_virtual_folder(sample_folder)
        await cache.add_repo_to_folder(sample_repos[0].id, sample_folder.id)

        refreshed_repo = StarredRepo(
            id=sample_repos[0].id,
            full_name=sample_repos[0].full_name,
            name=sample_repos[0].name,
            owner=sample_repos[0].owner,
            description=sample_repos[0].description,
            stars_count=sample_repos[0].stars_count + 100,
            language=sample_repos[0].language,
            topics=sample_repos[0].topics,
        )
        await cache.set_starred_repos([refreshed_repo, sample_repos[1]])

        folder_repos = await cache.get_folder_repos(sample_folder.id)
        assert [repo.id for repo in folder_repos] == [sample_repos[0].id]
        assert folder_repos[0].stars_count == sample_repos[0].stars_count + 100

    @pytest.mark.asyncio
    async def test_set_starred_repos_prunes_stale_folder_links(
        self, cache, sample_repos, sample_folder
    ):
        """Repos removed from the cache snapshot should be removed from folder links too."""
        await cache.set_starred_repos(sample_repos)
        await cache.create_virtual_folder(sample_folder)
        await cache.add_repo_to_folder(sample_repos[0].id, sample_folder.id)

        await cache.set_starred_repos([sample_repos[1]])

        folder_repos = await cache.get_folder_repos(sample_folder.id)
        assert folder_repos == []


class TestVirtualFoldersOperations:
    """Test virtual folders operations."""

    @pytest.mark.asyncio
    async def test_create_virtual_folder(self, cache, sample_folder):
        """Test creating a virtual folder."""
        created = await cache.create_virtual_folder(sample_folder)

        assert created.id == sample_folder.id
        assert created.name == sample_folder.name

        folders = await cache.get_virtual_folders()
        assert len(folders) == 1
        assert folders[0].name == "Python Projects"

    @pytest.mark.asyncio
    async def test_create_duplicate_folder(self, cache, sample_folder):
        """Test creating a folder with duplicate name."""
        await cache.create_virtual_folder(sample_folder)

        # Try to create another with same name
        duplicate = VirtualFolder(
            id="folder2",
            name="Python Projects",  # Same name
            auto_tags=["py"],
            created_at=datetime.now(timezone.utc),
        )

        with pytest.raises(CacheError, match="already exists"):
            await cache.create_virtual_folder(duplicate)

    @pytest.mark.asyncio
    async def test_delete_virtual_folder(self, cache, sample_folder):
        """Test deleting a virtual folder."""
        await cache.create_virtual_folder(sample_folder)

        folders = await cache.get_virtual_folders()
        assert len(folders) == 1

        await cache.delete_virtual_folder(sample_folder.id)

        folders = await cache.get_virtual_folders()
        assert len(folders) == 0

    @pytest.mark.asyncio
    async def test_delete_virtual_folder_refuses_non_empty_curated(self, cache, sample_repos):
        """A curated folder holding repos is refused, and its membership survives."""
        await cache.set_starred_repos(sample_repos)
        curated = VirtualFolder(
            id="curated1",
            name="Curated",
            auto_tags=[],
            kind="curated",
            created_at=datetime.now(timezone.utc),
        )
        await cache.create_virtual_folder(curated)
        await cache.add_repo_to_folder("1", curated.id)

        with pytest.raises(CacheError, match="contains 1 repo"):
            await cache.delete_virtual_folder(curated.id)

        assert [f.id for f in await cache.get_virtual_folders()] == [curated.id]
        assert [r.id for r in await cache.get_folder_repos(curated.id)] == ["1"]

    @pytest.mark.asyncio
    async def test_delete_virtual_folder_refuses_rule_folder_with_matches(
        self, cache, sample_repos, sample_folder
    ):
        """A rule folder with auto-matches is refused, matching the TUI rule."""
        await cache.set_starred_repos(sample_repos)
        sample_folder.kind = "rule"  # the fixture defaults to curated
        await cache.create_virtual_folder(sample_folder)

        with pytest.raises(CacheError, match="contains 1 repo"):
            await cache.delete_virtual_folder(sample_folder.id)

        assert [f.id for f in await cache.get_virtual_folders()] == [sample_folder.id]

    @pytest.mark.asyncio
    async def test_delete_virtual_folder_refuses_hybrid_folder(
        self, cache, sample_repos, sample_folder
    ):
        """A hybrid folder counts its manual and auto-matched repos together."""
        await cache.set_starred_repos(sample_repos)
        sample_folder.kind = "hybrid"
        await cache.create_virtual_folder(sample_folder)  # auto-matches repo 1
        await cache.add_repo_to_folder("2", sample_folder.id)  # manual link

        with pytest.raises(CacheError, match="contains 2 repo"):
            await cache.delete_virtual_folder(sample_folder.id)

        assert [f.id for f in await cache.get_virtual_folders()] == [sample_folder.id]

    @pytest.mark.asyncio
    async def test_delete_virtual_folder_refuses_hidden_manual_link(
        self, cache, sample_repos
    ):
        """A rule folder ignores folder_repos in its view; the guard must not.

        add_repo_to_folder does not promote rule -> hybrid (only the startup
        repair does), so the link is invisible to get_folder_repos until then.
        """
        await cache.set_starred_repos(sample_repos)
        rust = VirtualFolder(
            id="rust1", name="Rust", auto_tags=["rust"], kind="rule",
            created_at=datetime.now(timezone.utc),
        )
        await cache.create_virtual_folder(rust)
        await cache.add_repo_to_folder("1", rust.id)
        assert await cache.get_folder_repos(rust.id) == []  # premise: view is empty

        with pytest.raises(CacheError, match="contains 1 repo"):
            await cache.delete_virtual_folder(rust.id)

        async with aiosqlite.connect(cache.db_path) as db:
            cursor = await db.execute(
                "SELECT repo_id FROM folder_repos WHERE folder_id = ?", (rust.id,)
            )
            assert await cursor.fetchall() == [("1",)]

    @pytest.mark.asyncio
    async def test_delete_virtual_folder_refuses_system_folder_on_empty_cache(self, cache):
        """all-stars is refused even when no repos are cached (its view is empty)."""
        await cache.create_virtual_folder(
            VirtualFolder(id="all-stars", name="All Stars", auto_tags=[])
        )
        assert await cache.get_folder_repos("all-stars") == []  # premise

        with pytest.raises(CacheError, match="system folder"):
            await cache.delete_virtual_folder("all-stars")

        assert [f.id for f in await cache.get_virtual_folders()] == ["all-stars"]

    @pytest.mark.asyncio
    async def test_add_repo_to_folder(self, cache, sample_repos, sample_folder):
        """Test adding repos to folders."""
        await cache.set_starred_repos(sample_repos)
        await cache.create_virtual_folder(sample_folder)

        await cache.add_repo_to_folder(sample_repos[0].id, sample_folder.id)

        folder_repos = await cache.get_folder_repos(sample_folder.id)
        assert len(folder_repos) == 1
        assert folder_repos[0].full_name == "octocat/Hello-World"

    @pytest.mark.asyncio
    async def test_get_virtual_folders_reports_repo_count(self, cache, sample_repos, sample_folder):
        """Folder summaries should include the current repo count."""
        await cache.set_starred_repos(sample_repos)
        await cache.create_virtual_folder(sample_folder)
        await cache.add_repo_to_folder(sample_repos[0].id, sample_folder.id)

        folders = await cache.get_virtual_folders()

        assert len(folders) == 1
        assert folders[0].repo_count == 1

    @pytest.mark.asyncio
    async def test_all_stars_repo_count_comes_from_starred_repo_cache(self, cache, sample_repos):
        """The special All Stars folder should reflect cached repos immediately."""
        all_stars = VirtualFolder(id="all-stars", name="All Stars")
        await cache.create_virtual_folder(all_stars)
        await cache.set_starred_repos(sample_repos)

        folders = await cache.get_virtual_folders()

        assert len(folders) == 1
        assert folders[0].repo_count == len(sample_repos)

    @pytest.mark.asyncio
    async def test_all_stars_reads_repos_without_folder_links(self, cache, sample_repos):
        """All Stars should not depend on `folder_repos` rows to show cached stars."""
        all_stars = VirtualFolder(id="all-stars", name="All Stars")
        await cache.create_virtual_folder(all_stars)
        await cache.set_starred_repos(sample_repos)

        repos = await cache.get_folder_repos("all-stars")

        assert [repo.id for repo in repos] == [sample_repos[0].id, sample_repos[1].id]

    @pytest.mark.asyncio
    async def test_remove_repo_from_folder(self, cache, sample_repos, sample_folder):
        """Test removing repos from folders."""
        await cache.set_starred_repos(sample_repos)
        await cache.create_virtual_folder(sample_folder)

        await cache.add_repo_to_folder(sample_repos[0].id, sample_folder.id)

        folder_repos = await cache.get_folder_repos(sample_folder.id)
        assert len(folder_repos) == 1

        await cache.remove_repo_from_folder(sample_repos[0].id, sample_folder.id)

        folder_repos = await cache.get_folder_repos(sample_folder.id)
        assert len(folder_repos) == 0

    @pytest.mark.asyncio
    async def test_get_empty_folder_repos(self, cache, sample_folder):
        """Test getting repos from empty folder."""
        await cache.create_virtual_folder(sample_folder)

        repos = await cache.get_folder_repos(sample_folder.id)
        assert len(repos) == 0


class TestRepoMetadataOperations:
    """Test repo metadata operations."""

    @pytest.mark.asyncio
    async def test_set_and_get_metadata(self, cache):
        """Test caching and retrieving metadata."""
        metadata = RepoMetadata(
            repo_id="1",
            readme_content="# Hello World",
            readme_format="markdown",
            has_issues=True,
            open_issues_count=5,
            cached_at=datetime.now(timezone.utc),
        )

        await cache.set_repo_metadata(metadata)

        retrieved = await cache.get_repo_metadata("1")

        assert retrieved is not None
        assert retrieved.repo_id == "1"
        assert retrieved.readme_content == "# Hello World"
        assert retrieved.open_issues_count == 5

    @pytest.mark.asyncio
    async def test_get_metadata_not_found(self, cache):
        """Test getting metadata for non-existent repo."""
        metadata = await cache.get_repo_metadata("nonexistent")
        assert metadata is None


class TestCacheUtilities:
    """Test cache utility functions."""

    @pytest.mark.asyncio
    async def test_get_stats(self, cache, sample_repos, sample_folder):
        """Test getting cache statistics."""
        await cache.set_starred_repos(sample_repos)
        await cache.create_virtual_folder(sample_folder)

        metadata = RepoMetadata(
            repo_id="1",
            readme_content="# Test",
            cached_at=datetime.now(timezone.utc),
        )
        await cache.set_repo_metadata(metadata)

        stats = await cache.get_stats()

        assert stats["repos_count"] == 2
        assert stats["folders_count"] == 1
        assert stats["metadata_count"] == 1
        assert stats["ttl_seconds"] == 3600


class TestCacheCleanup:
    """Test cache cleanup operations."""

    @pytest.mark.asyncio
    async def test_cleanup_expired_repos(self, tmp_path, sample_repos):
        """Test cleanup of expired repos."""
        from datetime import datetime, timedelta

        # Create cache with very short TTL (1 second)
        db_path = tmp_path / "test.db"
        cache = PersistentCache(db_path=db_path, ttl_seconds=1)
        await cache.initialize()

        # Add repos
        await cache.set_starred_repos(sample_repos)

        # Wait for TTL to expire
        import asyncio
        await asyncio.sleep(1.1)

        # Cleanup expired
        count = await cache.cleanup_expired()

        # Should have cleaned up the repos
        assert count == 2

    @pytest.mark.asyncio
    async def test_delete_nonexistent_folder_raises(self, cache):
        """Deleting an unknown folder id raises instead of reporting success (G14)."""
        with pytest.raises(CacheError, match="not found"):
            await cache.delete_virtual_folder("nonexistent-folder-id")

        assert await cache.get_virtual_folders() == []

    @pytest.mark.asyncio
    async def test_delete_folder_removed_after_guard_raises(
        self, cache, sample_folder, monkeypatch
    ):
        """A folder deleted between the guard and the DELETE (TUI vs MCP) raises (G14)."""
        from contextlib import asynccontextmanager

        await cache.create_virtual_folder(sample_folder)
        real_connect = cache._connect

        class RacingConnection:
            """Deletes the row itself just before the cache's own DELETE runs."""

            def __init__(self, db):
                self._db = db

            def __getattr__(self, name):
                return getattr(self._db, name)

            async def execute(self, sql, *args):
                if sql.startswith("DELETE FROM virtual_folders"):
                    await self._db.execute(*((sql,) + args))
                    await self._db.commit()
                return await self._db.execute(sql, *args)

        @asynccontextmanager
        async def racing_connect(**kwargs):
            async with real_connect(**kwargs) as db:
                yield RacingConnection(db)

        monkeypatch.setattr(cache, "_connect", racing_connect)
        with pytest.raises(CacheError, match="not found"):
            await cache.delete_virtual_folder(sample_folder.id)

    @pytest.mark.asyncio
    async def test_delete_rowless_all_stars_is_system_folder(self, cache):
        """all-stars without a row is still the implicit system folder, not 'not found'."""
        with pytest.raises(CacheError, match="system folder"):
            await cache.delete_virtual_folder("all-stars")
