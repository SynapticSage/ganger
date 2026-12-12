"""Tests for the pure folder-tree helpers in ganger.core.folder_tree (N1)."""
from __future__ import annotations

import pytest

from ganger.core.folder_tree import ancestors_of, flatten_tree
from ganger.core.models import VirtualFolder


def _f(fid: str, parent: str | None = None) -> VirtualFolder:
    return VirtualFolder(id=fid, name=f"F-{fid}", parent_id=parent)


def _ids(pairs):
    return [(f.id, depth) for f, depth in pairs]


def test_flatten_flat_list_keeps_order_at_depth_zero() -> None:
    folders = [_f("c"), _f("a"), _f("b")]

    assert _ids(flatten_tree(folders)) == [("c", 0), ("a", 0), ("b", 0)]


def test_flatten_nested_is_preorder_with_sibling_order_and_depths() -> None:
    # Input order stands in for created_at ASC; children appear before and
    # after their parents in the input to prove the walk does not rely on it.
    folders = [
        _f("leaf2", "mid"),
        _f("root1"),
        _f("mid", "root1"),
        _f("root2"),
        _f("leaf1", "mid"),
        _f("kid", "root2"),
        _f("other", "root1"),
    ]

    assert _ids(flatten_tree(folders)) == [
        ("root1", 0),
        ("mid", 1),
        ("leaf2", 2),
        ("leaf1", 2),
        ("other", 1),
        ("root2", 0),
        ("kid", 1),
    ]


def test_flatten_dangling_parent_raises() -> None:
    with pytest.raises(ValueError, match="'b'"):
        flatten_tree([_f("a"), _f("b", "ghost")])


def test_flatten_cycle_raises() -> None:
    with pytest.raises(ValueError, match="'x'"):
        flatten_tree([_f("a"), _f("x", "y"), _f("y", "x")])


def test_ancestors_of_root_is_empty() -> None:
    assert ancestors_of([_f("a")], "a") == []


def test_ancestors_of_grandchild_is_root_first() -> None:
    folders = [_f("gc", "child"), _f("root"), _f("child", "root")]

    assert [f.id for f in ancestors_of(folders, "gc")] == ["root", "child"]


def test_ancestors_of_unknown_id_raises_keyerror() -> None:
    with pytest.raises(KeyError):
        ancestors_of([_f("a")], "nope")


def test_ancestors_of_dangling_parent_raises_keyerror() -> None:
    with pytest.raises(KeyError):
        ancestors_of([_f("a", "ghost")], "a")


def test_ancestors_of_cycle_raises_valueerror() -> None:
    with pytest.raises(ValueError, match="cycle"):
        ancestors_of([_f("x", "y"), _f("y", "x")], "x")
