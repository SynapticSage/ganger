"""
Pure helpers over the folder tree (nested folders, schema v4).

Folders form an adjacency list: each VirtualFolder names its container in
``parent_id`` (None = top level). These functions take the flat list the
cache returns and do no I/O. A malformed tree (a parent id that is not in the
list, or a cycle) raises instead of being rendered partially.
"""

from collections import defaultdict
from typing import Dict, List, Optional, Sequence, Tuple

from ganger.core.models import VirtualFolder


def flatten_tree(folders: Sequence[VirtualFolder]) -> List[Tuple[VirtualFolder, int]]:
    """Return (folder, depth) pairs in pre-order, roots at depth 0.

    Siblings keep their input order (the cache returns created_at ASC).

    Raises:
        ValueError: if some folders cannot be reached from a top-level folder,
            which happens for a dangling parent id or a cycle.
    """
    children: Dict[Optional[str], List[VirtualFolder]] = defaultdict(list)
    for folder in folders:
        children[folder.parent_id].append(folder)

    out: List[Tuple[VirtualFolder, int]] = []
    stack = [(f, 0) for f in reversed(children[None])]
    while stack:
        folder, depth = stack.pop()
        out.append((folder, depth))
        stack.extend((c, depth + 1) for c in reversed(children[folder.id]))

    if len(out) != len(folders):
        reached = {f.id for f, _ in out}
        unreached = [f.id for f in folders if f.id not in reached]
        raise ValueError(
            f"Folders not reachable from the top level (dangling parent or cycle): {unreached}"
        )
    return out


def ancestors_of(folders: Sequence[VirtualFolder], folder_id: str) -> List[VirtualFolder]:
    """Return the folders containing ``folder_id``, top level first, excluding itself.

    Raises:
        KeyError: if ``folder_id`` or one of its ancestors' ids is not in ``folders``.
        ValueError: on a cycle.
    """
    by_id = {f.id: f for f in folders}
    chain: List[VirtualFolder] = []
    seen = {folder_id}
    parent_id = by_id[folder_id].parent_id
    while parent_id is not None:
        if parent_id in seen:
            raise ValueError(f"Folder parent cycle through {parent_id!r}")
        seen.add(parent_id)
        parent = by_id[parent_id]
        chain.append(parent)
        parent_id = parent.parent_id
    chain.reverse()
    return chain
