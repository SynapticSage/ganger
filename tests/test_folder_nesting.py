"""Nested folders, core (N1): reparenting, tree queries and the non-leaf delete guard.

The first test is the container-semantics contract: a folder's contents are
what its ``kind`` computes, never a function of where it sits in the tree, so
moving a folder never changes what is inside it.
"""
from __future__ import annotations

from datetime import datetime

import pytest
import pytest_asyncio

from ganger.core.cache import PersistentCache
from ganger.core.exceptions import CacheError
from ganger.core.folder_manager import FolderManager
from ganger.core.models import StarredRepo, VirtualFolder


@pytest_asyncio.fixture
async def cache(tmp_path):
    cache = PersistentCache(db_path=tmp_path / "t.db")
    await cache.initialize()
    return cache


def _repo(rid: str, topics: list[str], stars: int) -> StarredRepo:
    return StarredRepo(
        id=rid, full_name=f"o/{rid}", name=rid, owner="o",
        topics=topics, stars_count=stars,
    )


async def _folder(
    cache: PersistentCache,
    fid: str,
    *,
    day: int,
    kind: str = "curated",
    tags: list[str] | None = None,
) -> VirtualFolder:
    return await cache.create_virtual_folder(
        VirtualFolder(
            id=fid, name=f"F-{fid}", auto_tags=tags or [], kind=kind,
            created_at=datetime(2026, 1, day),
        )
    )


async def _state(cache: PersistentCache):
    """Everything a refused move must leave as it was."""
    return [
        (f.id, f.parent_id, f.updated_at, f.repo_count)
        for f in await cache.get_virtual_folders()
    ]


async def _parent_of(cache: PersistentCache, fid: str):
    return {f.id: f.parent_id for f in await cache.get_virtual_folders()}[fid]


# ==================== The container-semantics contract ====================


@pytest.mark.asyncio
async def test_reparenting_never_changes_any_folders_contents(cache) -> None:
    await cache.set_starred_repos([
        _repo("r1", ["python"], 300),
        _repo("r2", ["python", "ml"], 200),
        _repo("r3", ["javascript"], 100),
        _repo("r4", ["go"], 50),
    ])
    await _folder(cache, "rule", day=1, kind="rule", tags=["python"])
    await _folder(cache, "curated", day=2)
    await _folder(cache, "hybrid", day=3, kind="hybrid", tags=["ml"])
    for pos, rid in enumerate(["r4", "r1", "r3"]):
        await cache.add_repo_to_folder(rid, "curated")
        await cache.set_folder_repo_position("curated", rid, pos)
    await cache.add_repo_to_folder("r3", "hybrid")

    async def snapshot():
        return {
            f.id: ([r.id for r in await cache.get_folder_repos(f.id)], f.repo_count)
            for f in await cache.get_virtual_folders()
        }

    before = await snapshot()
    assert before == {
        "rule": (["r1", "r2"], 0),
        "curated": (["r4", "r1", "r3"], 3),
        "hybrid": (["r3", "r2"], 1),
    }

    ids = ["rule", "curated", "hybrid"]
    for fid in ids:
        for new_parent in [p for p in ids if p != fid]:
            await cache.set_folder_parent(fid, new_parent)
            assert await _parent_of(cache, fid) == new_parent
            assert await snapshot() == before, (fid, new_parent)
            await cache.set_folder_parent(fid, None)
            assert await _parent_of(cache, fid) is None
            assert await snapshot() == before, (fid, None)


# ==================== set_folder_parent ====================


@pytest.mark.asyncio
async def test_set_folder_parent_is_reflected_and_stamps_updated_at(cache) -> None:
    await _folder(cache, "a", day=1)
    await _folder(cache, "b", day=2)
    old = {f.id: f.updated_at for f in await cache.get_virtual_folders()}["b"]

    await cache.set_folder_parent("b", "a")

    folders = {f.id: f for f in await cache.get_virtual_folders()}
    assert folders["b"].parent_id == "a"
    assert folders["a"].parent_id is None
    assert folders["b"].updated_at != old


def test_to_dict_from_dict_round_trip_keeps_parent_id() -> None:
    folder = VirtualFolder(id="c", name="Child", parent_id="p")

    assert VirtualFolder.from_dict(folder.to_dict()).parent_id == "p"
    assert VirtualFolder.from_dict(VirtualFolder(id="r", name="R").to_dict()).parent_id is None


@pytest.mark.asyncio
async def test_refuses_self_as_parent(cache) -> None:
    await _folder(cache, "a", day=1)
    before = await _state(cache)

    with pytest.raises(CacheError, match="own parent"):
        await cache.set_folder_parent("a", "a")

    assert await _state(cache) == before


@pytest.mark.asyncio
async def test_refuses_descendant_as_parent(cache) -> None:
    await _folder(cache, "a", day=1)
    await _folder(cache, "b", day=2)
    await _folder(cache, "c", day=3)
    await cache.set_folder_parent("b", "a")
    await cache.set_folder_parent("c", "b")
    before = await _state(cache)

    with pytest.raises(CacheError, match="cycle"):
        await cache.set_folder_parent("a", "c")
    with pytest.raises(CacheError, match="cycle"):
        await cache.set_folder_parent("a", "b")

    assert await _state(cache) == before


@pytest.mark.asyncio
async def test_refuses_unknown_folder(cache) -> None:
    await _folder(cache, "a", day=1)
    before = await _state(cache)

    with pytest.raises(CacheError, match="not found"):
        await cache.set_folder_parent("ghost", "a")

    assert await _state(cache) == before


@pytest.mark.asyncio
async def test_refuses_unknown_parent(cache) -> None:
    await _folder(cache, "a", day=1)
    before = await _state(cache)

    with pytest.raises(CacheError, match="parent .* not found"):
        await cache.set_folder_parent("a", "ghost")

    assert await _state(cache) == before


@pytest.mark.asyncio
@pytest.mark.parametrize("with_row", [False, True])
async def test_refuses_reparenting_all_stars(cache, with_row) -> None:
    await _folder(cache, "a", day=1)
    if with_row:
        await cache.create_virtual_folder(
            VirtualFolder(id="all-stars", name="All Stars"), _internal=True
        )
    before = await _state(cache)

    with pytest.raises(CacheError, match="cannot reparent system folder"):
        await cache.set_folder_parent("all-stars", "a")

    assert await _state(cache) == before


@pytest.mark.asyncio
@pytest.mark.parametrize("with_row", [False, True])
async def test_refuses_all_stars_as_parent(cache, with_row) -> None:
    await _folder(cache, "a", day=1)
    if with_row:
        await cache.create_virtual_folder(
            VirtualFolder(id="all-stars", name="All Stars"), _internal=True
        )
    before = await _state(cache)

    with pytest.raises(CacheError, match="system folder cannot take children"):
        await cache.set_folder_parent("a", "all-stars")

    assert await _state(cache) == before


@pytest.mark.asyncio
async def test_refuses_moving_or_parenting_under_any_system_row(cache) -> None:
    """kind='system' is refused by row, not only by the all-stars id."""
    await _folder(cache, "a", day=1)
    await cache.create_virtual_folder(
        VirtualFolder(id="sys", name="System", kind="system"), _internal=True
    )
    before = await _state(cache)

    with pytest.raises(CacheError, match="cannot reparent system folder 'sys'"):
        await cache.set_folder_parent("sys", "a")
    with pytest.raises(CacheError, match="system folder cannot take children: 'sys'"):
        await cache.set_folder_parent("a", "sys")

    assert await _state(cache) == before


# ==================== Tree queries ====================


@pytest.mark.asyncio
async def test_get_child_folder_ids_direct_children_in_created_order(cache) -> None:
    await _folder(cache, "root", day=1)
    await _folder(cache, "late", day=5)
    await _folder(cache, "early", day=2)
    await _folder(cache, "grandkid", day=3)
    await _folder(cache, "sibling", day=4)
    await cache.set_folder_parent("late", "root")
    await cache.set_folder_parent("early", "root")
    await cache.set_folder_parent("grandkid", "early")

    assert await cache.get_child_folder_ids("root") == ["early", "late"]
    assert await cache.get_child_folder_ids("sibling") == []


@pytest.mark.asyncio
async def test_get_child_folder_ids_ties_break_by_id(cache) -> None:
    await _folder(cache, "root", day=1)
    await _folder(cache, "b", day=2)
    await _folder(cache, "a", day=2)
    await cache.set_folder_parent("b", "root")
    await cache.set_folder_parent("a", "root")

    assert await cache.get_child_folder_ids("root") == ["a", "b"]


@pytest.mark.asyncio
async def test_get_child_folder_ids_none_lists_top_level(cache) -> None:
    await _folder(cache, "top2", day=2)
    await _folder(cache, "top1", day=1)
    await _folder(cache, "kid", day=3)
    await cache.set_folder_parent("kid", "top1")

    assert await cache.get_child_folder_ids(None) == ["top1", "top2"]


@pytest.mark.asyncio
async def test_get_descendant_folder_ids_whole_subtree_only(cache) -> None:
    for day, fid in enumerate(["root", "a", "b", "a1", "a1x", "other"], start=1):
        await _folder(cache, fid, day=day)
    await cache.set_folder_parent("a", "root")
    await cache.set_folder_parent("b", "root")
    await cache.set_folder_parent("a1", "a")
    await cache.set_folder_parent("a1x", "a1")

    assert sorted(await cache.get_descendant_folder_ids("root")) == ["a", "a1", "a1x", "b"]
    assert sorted(await cache.get_descendant_folder_ids("a")) == ["a1", "a1x"]
    assert await cache.get_descendant_folder_ids("a1x") == []
    assert await cache.get_descendant_folder_ids("other") == []


# ==================== Delete guard and create ====================


@pytest.mark.asyncio
async def test_delete_refuses_folder_with_sub_folders(cache) -> None:
    await _folder(cache, "parent", day=1)
    await _folder(cache, "child", day=2)
    await cache.set_folder_parent("child", "parent")

    with pytest.raises(CacheError, match="sub-folder"):
        await cache.delete_virtual_folder("parent")
    assert {f.id for f in await cache.get_virtual_folders()} == {"parent", "child"}

    await cache.delete_virtual_folder("child")
    await cache.delete_virtual_folder("parent")
    assert await cache.get_virtual_folders() == []


@pytest.mark.asyncio
async def test_delete_locks_out_a_child_added_after_the_guard(cache, monkeypatch) -> None:
    """Another process cannot add a sub-folder between the guard and the DELETE.

    The racer inserts a child just before the cache's DELETE runs. Without the
    write lock it lands, and the DELETE fails on the parent_id foreign key with
    a raw IntegrityError instead of a CacheError.
    """
    import sqlite3
    from contextlib import asynccontextmanager

    await _folder(cache, "parent", day=1)
    real_connect = cache._connect
    racer: list[str] = []

    class RacingConnection:
        def __init__(self, db):
            self._db = db

        def __getattr__(self, name):
            return getattr(self._db, name)

        async def execute(self, sql, *args):
            if sql.startswith("DELETE FROM virtual_folders"):
                other = sqlite3.connect(cache.db_path, timeout=0)
                try:
                    other.execute(
                        "INSERT INTO virtual_folders (id, name, created_at, parent_id)"
                        " VALUES ('late', 'Late', '2026-01-02', 'parent')"
                    )
                    other.commit()
                    racer.append("inserted")
                except sqlite3.OperationalError as e:
                    racer.append(str(e))
                finally:
                    other.close()
            return await self._db.execute(sql, *args)

    @asynccontextmanager
    async def racing_connect(**kwargs):
        async with real_connect(**kwargs) as db:
            yield RacingConnection(db)

    monkeypatch.setattr(cache, "_connect", racing_connect)
    await cache.delete_virtual_folder("parent")

    assert racer == ["database is locked"]
    monkeypatch.undo()
    assert await cache.get_virtual_folders() == []


@pytest.mark.asyncio
async def test_create_with_parent_id_is_refused(cache) -> None:
    await _folder(cache, "p", day=1)

    with pytest.raises(CacheError, match="set_folder_parent"):
        await cache.create_virtual_folder(
            VirtualFolder(id="c", name="Child", parent_id="p")
        )

    assert [f.id for f in await cache.get_virtual_folders()] == ["p"]


# ==================== FolderManager ====================


@pytest.mark.asyncio
async def test_folder_manager_reparent_folder(cache) -> None:
    mgr = FolderManager(cache)
    parent = await mgr.create_folder(name="Lang")
    child = await mgr.create_folder(name="Python", auto_tags=["python"])

    await mgr.reparent_folder(child.id, parent.id)
    assert {f.id: f.parent_id for f in await mgr.get_all_folders()} == {
        parent.id: None, child.id: parent.id,
    }

    with pytest.raises(CacheError, match="cycle"):
        await mgr.reparent_folder(parent.id, child.id)

    await mgr.reparent_folder(child.id, None)
    assert {f.id: f.parent_id for f in await mgr.get_all_folders()} == {
        parent.id: None, child.id: None,
    }
