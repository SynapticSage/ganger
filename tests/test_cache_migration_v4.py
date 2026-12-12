"""Tests for the v3->v4 cache schema migration (N1, nested folders).

v4 adds ``virtual_folders.parent_id`` (NULL = top level) plus an index, and a
``_repair_folder_parents`` pass that runs on every ``initialize()``.

Covers:
- Fresh DB is stamped 4 and has the column and index.
- A hand-rolled v3 DB with every folder kind migrates to v4 with every
  folder at the top level and every folder's contents unchanged (the
  flat-data regression).
- initialize() twice is a no-op.
- The repair pass: dangling parent, system folder with a parent, child of a
  system folder, a hand-made cycle, and a legitimate chain left alone.
"""
from __future__ import annotations

import json
import logging
from datetime import datetime
from pathlib import Path

import aiosqlite
import pytest

from ganger.core.cache import PersistentCache
from ganger.core.models import VirtualFolder


async def _schema_version(db_path: Path) -> int:
    async with aiosqlite.connect(db_path) as db:
        cursor = await db.execute(
            "SELECT value FROM metadata WHERE key='schema_version'"
        )
        row = await cursor.fetchone()
        return int(row[0]) if row else 0


async def _columns(db: aiosqlite.Connection, table: str) -> set[str]:
    cursor = await db.execute(f"PRAGMA table_info({table})")
    return {row[1] for row in await cursor.fetchall()}


async def _parents(db_path: Path) -> dict[str, str | None]:
    async with aiosqlite.connect(db_path) as db:
        cursor = await db.execute("SELECT id, parent_id FROM virtual_folders")
        return {row[0]: row[1] for row in await cursor.fetchall()}


@pytest.mark.asyncio
async def test_fresh_db_lands_at_v4_with_parent_column_and_index(tmp_path: Path) -> None:
    db_path = tmp_path / "fresh.db"
    await PersistentCache(db_path=db_path).initialize()

    assert await _schema_version(db_path) == 4
    async with aiosqlite.connect(db_path) as db:
        assert "parent_id" in await _columns(db, "virtual_folders")
        cursor = await db.execute(
            "SELECT tbl_name FROM sqlite_master "
            "WHERE type='index' AND name='idx_virtual_folders_parent'"
        )
        assert await cursor.fetchone() == ("virtual_folders",)


async def _build_v3_db(db_path: Path) -> None:
    """Create a hand-rolled v3 DB: the base CREATE statements at ddbe871 (no parent_id)."""
    async with aiosqlite.connect(db_path) as db:
        await db.execute("PRAGMA foreign_keys = ON")
        await db.execute("""
            CREATE TABLE starred_repos (
                id TEXT PRIMARY KEY,
                full_name TEXT NOT NULL UNIQUE,
                name TEXT NOT NULL,
                owner TEXT NOT NULL,
                description TEXT,
                stars_count INTEGER DEFAULT 0,
                forks_count INTEGER DEFAULT 0,
                watchers_count INTEGER DEFAULT 0,
                language TEXT,
                topics TEXT,
                is_archived BOOLEAN DEFAULT 0,
                is_private BOOLEAN DEFAULT 0,
                is_fork BOOLEAN DEFAULT 0,
                created_at TEXT,
                updated_at TEXT,
                pushed_at TEXT,
                starred_at TEXT,
                url TEXT,
                clone_url TEXT,
                homepage TEXT,
                default_branch TEXT DEFAULT 'main',
                license TEXT,
                cached_at TEXT NOT NULL,
                accessed_at TEXT,
                is_stub BOOLEAN DEFAULT 0
            )
        """)
        await db.execute("""
            CREATE TABLE virtual_folders (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL UNIQUE,
                auto_tags TEXT,
                description TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT,
                kind TEXT NOT NULL DEFAULT 'curated'
            )
        """)
        await db.execute("""
            CREATE TABLE folder_repos (
                folder_id TEXT NOT NULL,
                repo_id TEXT NOT NULL,
                is_manual BOOLEAN DEFAULT 0,
                added_at TEXT NOT NULL,
                position INTEGER,
                PRIMARY KEY (folder_id, repo_id),
                FOREIGN KEY (folder_id) REFERENCES virtual_folders(id) ON DELETE CASCADE,
                FOREIGN KEY (repo_id) REFERENCES starred_repos(id) ON DELETE CASCADE
            )
        """)
        await db.execute("""
            CREATE TABLE user_tags (
                repo_id  TEXT NOT NULL,
                tag      TEXT NOT NULL,
                added_at TEXT NOT NULL,
                PRIMARY KEY (repo_id, tag),
                FOREIGN KEY (repo_id) REFERENCES starred_repos(id) ON DELETE CASCADE
            )
        """)
        await db.execute("""
            CREATE TABLE repo_metadata (
                repo_id TEXT PRIMARY KEY,
                readme_content TEXT,
                readme_format TEXT DEFAULT 'markdown',
                has_issues BOOLEAN DEFAULT 1,
                open_issues_count INTEGER DEFAULT 0,
                has_wiki BOOLEAN DEFAULT 0,
                has_projects BOOLEAN DEFAULT 0,
                has_pages BOOLEAN DEFAULT 0,
                cached_at TEXT NOT NULL
            )
        """)
        await db.execute("CREATE TABLE metadata (key TEXT PRIMARY KEY, value TEXT)")
        await db.execute(
            "INSERT INTO metadata (key, value) VALUES ('schema_version', '3')"
        )

        now = datetime.now().isoformat()
        repos = [
            ("r1", "o/py-a", ["python"], 300),
            ("r2", "o/py-b", ["python", "ml"], 200),
            ("r3", "o/js", ["javascript"], 100),
            ("r4", "o/go", ["go"], 50),
        ]
        for rid, full_name, topics, stars in repos:
            await db.execute(
                "INSERT INTO starred_repos (id, full_name, name, owner, topics, "
                "stars_count, cached_at) VALUES (?, ?, ?, 'o', ?, ?, ?)",
                (rid, full_name, full_name.split("/")[1], json.dumps(topics), stars, now),
            )
        folders = [
            ("all-stars", "All Stars", "[]", "system", "2026-01-01T00:00:00"),
            ("rule", "Python", '["python"]', "rule", "2026-01-02T00:00:00"),
            ("curated", "Picks", "[]", "curated", "2026-01-03T00:00:00"),
            ("hybrid", "ML", '["ml"]', "hybrid", "2026-01-04T00:00:00"),
        ]
        for fid, name, tags, kind, created in folders:
            await db.execute(
                "INSERT INTO virtual_folders (id, name, auto_tags, description, "
                "created_at, updated_at, kind) VALUES (?, ?, ?, '', ?, ?, ?)",
                (fid, name, tags, created, created, kind),
            )
        # Curated: positions deliberately against star order. Hybrid: one manual
        # link ahead of its auto matches.
        links = [
            ("curated", "r4", 0),
            ("curated", "r1", 1),
            ("curated", "r3", 2),
            ("hybrid", "r3", 0),
        ]
        for fid, rid, pos in links:
            await db.execute(
                "INSERT INTO folder_repos (folder_id, repo_id, is_manual, added_at, "
                "position) VALUES (?, ?, 1, ?, ?)",
                (fid, rid, now, pos),
            )
        await db.commit()


async def _snapshot(cache: PersistentCache) -> dict[str, tuple[list[str], int]]:
    """Per folder: (ordered repo ids from get_folder_repos, repo_count)."""
    folders = await cache.get_virtual_folders()
    return {
        f.id: ([r.id for r in await cache.get_folder_repos(f.id)], f.repo_count)
        for f in folders
    }


@pytest.mark.asyncio
async def test_v3_db_migrates_to_v4_with_flat_data_unchanged(tmp_path: Path) -> None:
    db_path = tmp_path / "v3.db"
    await _build_v3_db(db_path)
    cache = PersistentCache(db_path=db_path)
    before = await _snapshot(cache)

    await cache.initialize()

    assert await _schema_version(db_path) == 4
    assert await _parents(db_path) == {
        "all-stars": None, "rule": None, "curated": None, "hybrid": None,
    }
    assert {f.id: f.parent_id for f in await cache.get_virtual_folders()} == {
        "all-stars": None, "rule": None, "curated": None, "hybrid": None,
    }
    after = await _snapshot(cache)
    assert after == before
    # Guard against a vacuous comparison: the snapshot carries real content.
    assert before["curated"] == (["r4", "r1", "r3"], 3)
    assert before["hybrid"][0] == ["r3", "r2"]
    assert before["rule"][0] == ["r1", "r2"]
    assert before["all-stars"] == (["r1", "r2", "r3", "r4"], 4)


@pytest.mark.asyncio
async def test_initialize_twice_is_noop(tmp_path: Path) -> None:
    db_path = tmp_path / "v3.db"
    await _build_v3_db(db_path)
    cache = PersistentCache(db_path=db_path)
    await cache.initialize()
    first = (await _snapshot(cache), await _parents(db_path))

    await cache.initialize()

    assert await _schema_version(db_path) == 4
    assert (await _snapshot(cache), await _parents(db_path)) == first


# ==================== Repair pass ====================


async def _fresh_with_folders(db_path: Path, ids: list[str]) -> PersistentCache:
    cache = PersistentCache(db_path=db_path)
    await cache.initialize()
    for i, fid in enumerate(ids):
        await cache.create_virtual_folder(
            VirtualFolder(
                id=fid,
                name=f"F-{fid}",
                created_at=datetime(2026, 1, 1 + i),
            ),
            _internal=fid == "all-stars",
        )
    return cache


async def _raw_set_parents(db_path: Path, parents: dict[str, str | None]) -> None:
    """Write parent_id values bypassing every guard, as a hand-edit would."""
    async with aiosqlite.connect(db_path) as db:
        await db.execute("PRAGMA foreign_keys = OFF")
        for fid, pid in parents.items():
            await db.execute(
                "UPDATE virtual_folders SET parent_id = ? WHERE id = ?", (pid, fid)
            )
        await db.commit()


@pytest.mark.asyncio
async def test_repair_dangling_parent_becomes_null(tmp_path: Path, caplog) -> None:
    db_path = tmp_path / "t.db"
    cache = await _fresh_with_folders(db_path, ["a"])
    await _raw_set_parents(db_path, {"a": "ghost"})

    with caplog.at_level(logging.WARNING, logger="ganger.core.cache"):
        await cache.initialize()

    assert await _parents(db_path) == {"a": None}
    assert any("dangling" in r.getMessage() for r in caplog.records)


@pytest.mark.asyncio
async def test_repair_system_folder_with_parent_becomes_null(tmp_path: Path) -> None:
    db_path = tmp_path / "t.db"
    cache = await _fresh_with_folders(db_path, ["all-stars", "a"])
    await _raw_set_parents(db_path, {"all-stars": "a"})

    await cache.initialize()

    assert await _parents(db_path) == {"all-stars": None, "a": None}


@pytest.mark.asyncio
async def test_repair_child_of_system_folder_becomes_null(tmp_path: Path) -> None:
    db_path = tmp_path / "t.db"
    cache = await _fresh_with_folders(db_path, ["all-stars", "a"])
    await _raw_set_parents(db_path, {"a": "all-stars"})

    await cache.initialize()

    assert await _parents(db_path) == {"all-stars": None, "a": None}


@pytest.mark.asyncio
async def test_repair_cuts_cycle_at_lowest_id(tmp_path: Path, caplog) -> None:
    db_path = tmp_path / "t.db"
    cache = await _fresh_with_folders(db_path, ["b", "a"])
    await _raw_set_parents(db_path, {"a": "b", "b": "a"})

    with caplog.at_level(logging.WARNING, logger="ganger.core.cache"):
        await cache.initialize()

    # Exactly one member was cut, the lowest id; the other keeps its parent.
    assert await _parents(db_path) == {"a": None, "b": "a"}
    cuts = [r for r in caplog.records if "cycle" in r.getMessage()]
    assert len(cuts) == 1
    assert cuts[0].levelno == logging.WARNING
    assert "'a'" in cuts[0].getMessage()


@pytest.mark.asyncio
async def test_repair_leaves_legitimate_chain_untouched(tmp_path: Path, caplog) -> None:
    db_path = tmp_path / "t.db"
    cache = await _fresh_with_folders(db_path, ["root", "mid", "leaf"])
    await _raw_set_parents(db_path, {"mid": "root", "leaf": "mid"})

    with caplog.at_level(logging.WARNING, logger="ganger.core.cache"):
        await cache.initialize()

    assert await _parents(db_path) == {"root": None, "mid": "root", "leaf": "mid"}
    assert [r for r in caplog.records if r.levelno >= logging.WARNING] == []
