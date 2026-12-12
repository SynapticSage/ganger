# GitHub Ranger (ganger) — Roadmap

## Goal

Status: **Phase 2B complete** (solid, tested backend — versioned cache, folder
kinds, user tags, MCP server, **279 passing tests**) with a **TUI that is ~70%
stubbed and over-advertised**. This roadmap was synthesized (2026-07-09) from a
two-agent cross-repo study against its sibling **yanger** (YouTube Ranger), which
shares ganger's lineage and has already debugged much of what ganger is about to
hit. Items are proposals, prioritized by leverage. Every claim below was checked
against live source (file:line) — nothing is trusted from transcript alone.

**Legend** — Impact = user-visible value (High / Med / Low). Effort = S (≤ ~½ day) ·
M (~1–3 days) · L (> 3 days). "Velocity unlock" = makes later work cheaper/safer.
Items tagged `[Cn]` / `[Bn]` trace to the cross-repo study's sections.

### Guiding theme

Ganger's biggest risk is **not a feature gap — it's a trust gap**. The backend is
real and tested, but the TUI advertises commands and keys it doesn't implement:
`app.py:718` returns *"Command '…' not yet implemented"* for `:sort`/`:filter`/
`:stats`/`:refresh` while the help text and docs present them as working, and
`action_undo`/`action_redo` (`app.py:630,635`) are `notify("… not yet
implemented")` stubs even though `dd`/`pp` already mutate state. The highest-value
work is therefore **finishing what's already advertised** (backends mostly exist —
these are wiring tasks, not builds), *then* borrowing yanger's paid-for overlay
and UX fixes, *then* the foundational tech-debt yanger's roadmap already mapped.

### Explicitly excluded — already banked in ganger (kept honest)

These are on yanger's roadmap but ganger already solved them; **do not re-import**:

- **Versioned cache migrations** — `cache.py:39 SCHEMA_VERSION=3` + migration
  dispatcher (`:413`), `test_cache_migration_v3.py`.
- **Folder kinds + user tags + stub-identity upgrade** in core, with dedicated
  tests. (Ganger's private-tagging subsystem is a *strength yanger lacks* — see
  below.)
- **Pilot test harness** — `tests/test_tui_inputs.py`, `test_tui_app.py`.

### Strengths worth exporting to yanger (reverse direction, for the record)

Recorded here so the cross-pollination isn't lost — these are **yanger** roadmap
candidates, not ganger tasks:

- **Local tags orthogonal to folders** (ganger has a full many-to-many tagging
  subsystem; yanger has no local labels — organization there is 100% playlist
  membership).
- **Markdown / "awesome-list" export** of a folder.
- (Smart folders — noted above; yanger deliberately defers, low-fit for YouTube.)

### Appendix — Built vs Intended (snapshot 2026-07-09)

| Area | Built & tested | Advertised but stubbed |
| --- | --- | --- |
| Backend (core) | starred-repo load, cache (v3 + migrations), folder kinds, user tags, auto-categorize, dd/yy/pp mutation | — |
| MCP server | list/get tools, `use_cache` | cache-coverage signaling (G10), elicitation gates (G11) |
| `:` palette | `:quit`, `:help` | `:sort` `:filter` `:refresh` `:cache` `:stats` `:auto` `:rate` (G1) |
| Keybindings | ~6 core chords, dd/yy/pp, `/` search | `gb` `ga` `G` `gR` `v/V` `n/N` `H/L` … (G2) |
| Miller view | folder → repo columns | README preview column (G3, `miller_view.py:468`) |
| Overlays | render correctly (input-fix pending review) | keyboard ownership → ModalScreen (G4); help search (G5) |
| Undo | `dd`/`pp` mutate | `u`/`U` are stubs (G6, `app.py:630,635`) |
| Runtime | Textual `^0.47.0` (pre-theme-system) | modern runtime `>=0.86` (G7) |

_This file is the C8 recommendation made concrete: a living roadmap with a
Built-vs-Intended appendix. Keep it updated as items land; move completed items to
a Changelog section (newest first) with the commit that shipped them._

## Roadmap

Converted 2026-11-19 from the source's own format. Source ids kept (GQ and GD, which
the grammar cannot read, became 1.1 and 1.2 by position in Tier 1). Source tiers are
kept as headings; no `(P<n>)` priorities were assigned.

- **Environment footgun:** always run tests via `poetry run pytest`. Bare `pytest`
  resolves to `/opt/homebrew/bin/pytest` (no textual), and the *system* python has a
  stray **textual 8.2.8** — a wrong-interpreter run silently tests against the wrong
  Textual entirely.

### Gates — human calls that hold work

- [ ] GATE-input-diff adjudicate: approve the pending, uncommitted TUI input-render fix (`command_input.py`, `search_input.py`, `tests/test_tui_inputs.py`) for commit? · on-approve: the diff is committed and G4 and G7 may start · blocks: G4 G7 · status: todo · deps: none
  From the source's "Just landed — pending human review (uncommitted)" section: **TUI input-render bug family — FIXED, awaiting review.**
  The `border`-inside-a
  `height:1` Input zero-content-row bug (typed text invisible), the white-on-white
  cursor, the `Input.suggestion` Tab-crash, and a ganger-only missing
  `.search-container { layout: horizontal; height: 1 }` rule. Verified on ganger's
  **actual** runtime (Python 3.11.14 / Textual 0.47.1) against composited output,
  not `Input.value`; full suite 262 pass + 3 new regression tests
  (`tests/test_tui_inputs.py`). The 0.47.1-correct cure differs from yanger's:
  `cursor_position = len(initial_text)` (not `select_on_focus=False`, which doesn't
  exist on 0.47.1). Files: `command_input.py`, `search_input.py`. **Not committed —
  diff awaits your review.**

  From the source's "Sequencing constraints (added 2026-07-12)":
  - **G4 and G7 are blocked on committing the pending input diff.** G4 rewrites
    `command_input.py` / `search_input.py` (`Container` → `ModalScreen` changes the
    CSS + `show()`/`hide()` contract the diff just repaired); G7 invalidates the
    diff's 0.47.1-specific semantics. Starting either would invalidate a human review
    in flight.

- [ ] GATE-D1 adjudicate: D1's docs tone — mark the stubs "coming soon" in help, or hold the "complete" claim until G1–G3 land? (rule with `verdict: approve — coming-soon` or `verdict: approve — hold-claim`) · on-approve: D1 reconciles `CLAUDE.md` and `PHASE_2B_COMPLETE.md` in the tone the verdict's note names · blocks: D1 · status: todo · deps: none
- [ ] GATE-D1-headers adjudicate: may the `Modified:` header lines in the TUI source be removed (they violate the global "git tracks this" standard)? · on-approve: D1.1 removes them · blocks: D1.1 · status: todo · deps: none

### Tier 1 — Finish what's advertised (trust bugs; backends already exist)

- [ ] G2 Wire the advertised-but-dead keybindings. `[B2/B4]` · status: todo · deps: G0 G1
  `[B2/B4]` **24 keys** (not
  ~15) are advertised by the registry and unbound: `G H L enter V v uv uV dD n N
  gm cw o gb gc gi gp gr gf gs gR gt ga`. Ground truth is three dispatch sites —
  `BINDINGS` (`app.py:73-81`, 9 keys), `MillerView.handle_navigation`
  (`miller_view.py:539-579`, only `h/j/k/l/space`), and the chord block
  (only `gg/gn/gd/dd/yy/pp`). Quick wins: `gb` open-in-browser, `ga` auto-categorize,
  `G` jump-to-bottom (`select_last()` exists, never invoked), `gR` refresh alias. Plus
  post the rate-limit meter (`RateLimitUpdate` is defined at `messages.py:152` and
  *handled* at `app.py:735`, but **nothing ever posts it**).
  **The seam is now `_dispatch_chord` (added by G0), not the old inline chord block.**
  Replace its `if/elif` body with a `CHORD_TO_COMMAND: dict[str, str]` → `HANDLERS`
  lookup; **`on_key` must not change**:
  ```python
  async def _dispatch_chord(self, chord: str) -> bool:
      handler = HANDLERS.get(CHORD_TO_COMMAND.get(chord, ""))
      if handler is None:
          return False
      await handler(self, [])       # a chord is a keyboard alias for a command
      return True
  ```
  That call convention (`HANDLERS[name](app, [])`) is what makes `ga` and `:auto`
  *literally the same function* — the "do NOT reimplement inline" rule made mechanical
  rather than aspirational. Two contracts to preserve: `_dispatch_chord` returns
  **recognized**, not *executed* (so context guards must live inside the handler, or a
  declining guard will make the app claim its own feature is unimplemented); and a dict
  is **introspectable** where an `if/elif` is not, which is what lets the help overlay
  derive implemented-ness (see `## Proposed`). Blocked on G0 (state machine) and G1
  (handlers). *Impact Med · Effort S each.*

  From the source's sequencing constraints:
  - **G0 → G1 → G2** is forced. G0 unblocks `:` (G1's only entry point); G2's `ga` /
    `gR` / `gb` must call G1's `HANDLERS` rather than reimplement them inline.

- [ ] G1 Wire the `:` command palette. `[B1]` · status: todo · deps: G0 1.1
  `[B1]` Only `:quit`/`:help` work;
  everything else hits the `:718` "not yet implemented" fallthrough. Start with
  commands whose backends already exist: `:refresh`, `:cache`, `:stats`, `:auto`
  (auto-categorize), `:rate`. G0 (its state machine) has shipped; **do GQ first** — it is
  one line, and G1 only adds more typing surface to that data-loss bug.
  *Impact High (trust) · Effort M.*
  - **Architecture (ruled 2026-07-12):** do **not** populate the `Command.handler`
    field — `keybindings.py:356` is an import-time singleton, and binding app
    methods into it leaks a `GangerApp` across the multiple app instances the tests
    construct per process. `help_overlay.py:166-176` never reads `handler` anyway.
    Instead add `tui/commands/` exposing `HANDLERS: dict[str, Callable[[GangerApp,
    list[str]], Awaitable[None]]]` — plain async free functions taking `app`
    explicitly. Registry keeps owning *what exists* (names/syntax/help); `HANDLERS`
    owns *what works*. **Delete the dead `Command.handler` field**
    (`keybindings.py:42`, kwarg at `:285`) — dead weight copied from yanger.
  - **`:q` is broken** — `execute_command` gates on `registry.get_command(name)`
    (`app.py:706-709`) *before* the `cmd_name == "q"` branch at `:712`, and the
    registry only has the key `"quit"`. So `:q` → *"Unknown command: q"* even though
    `keybindings.py:267` advertises it. That branch is unreachable dead code. Needs
    an alias mechanism + regression test. Cheapest trust win in the repo.
  - **Blocking prereqs** (a naive wiring ships an `AttributeError` where a polite
    "not yet implemented" used to be — *worse* than the status quo):
    `get_rate_limit_status()` (`github_client.py:451`) is a **sync, blocking network
    call** and swallows every error into `{"error": str(e)}` — wrap in
    `asyncio.to_thread` and check the `"error"` key, don't `try/except`.
    `self.api_client` is `None` on cold start/offline (`app.py:108`, set only at
    `:395`) — guard it. `:auto` has no app-level `DataLoader` and
    `auto_categorize_all(repos)` takes a list — pass **all** starred repos, not
    `current_repos` (that would categorize only the current folder's subset). `:auto`
    and `:cache clear` mutate folder membership → must invalidate
    `_folder_repos_cache` (`app.py:123`).
  - **Scope holds at 7 commands.** `:sort :filter :export :import :clone :move :tag
    :clear` have **no backend at all** (no `sort_repos`/`filter_repos`/`Export`
    anywhere in `src/`, contra `CLAUDE.md`). `:sort` looks like "just sort a list"
    and isn't — it needs persisted sort state plus a re-render path.
  - **In scope, not D1:** mark unimplemented commands in the help overlay. D1 is
    about *docs tone* in two markdown files; the help overlay is **runtime UI** and
    is the exact surface the guiding theme indicts. Wiring 7/15 and leaving 8
    advertised-unmarked would half-close the trust gap and call it done.

- [ ] G12 `github_client.get_readme` swallows rate-limit (403) and 5xx errors as "no README" — re-raise every non-404 `GithubException` so the preview shows an error state; closes G3's one unmet clause · touches: src/ganger/core/github_client.py, src/ganger/tui/ui/miller_view.py · status: todo · deps: none
  Filed 2026-11-19 from the G3 fan-out review (fixer dispositions 1 and 5). `get_readme` (`github_client.py:380-392`) turns every `GithubException` from `repo.get_readme()` into `readme_content=None`, so the pane cannot tell a real missing README from a failed fetch. G3 already never caches a `None` README, which limits the damage.

- [ ] G13 Give `FolderCreationModal` an Escape-to-dismiss binding — since 1.1 the only keyboard ways out are Tab to Cancel or `ctrl+c` (quits the app); `ctrl+q` does not fire inside any `ModalScreen` · touches: src/ganger/tui/ui/modals/folder_creation_modal.py · status: todo · deps: none
  Filed 2026-11-19 from the 1.1 (GQ) fan-out review. `Binding("ctrl+q", "force_quit")` at `app.py:81` is not a priority binding, so Textual's `_modal_binding_chain` drops it inside a modal; the modal has no BINDINGS, only a Cancel button (`folder_creation_modal.py:123,134`). This also corrects 1.1's note that "`ctrl+q` remains the force-quit escape hatch": true from the columns, not inside modals. Needs a `run_test()` pilot.

- [ ] G15 Fix the stale `_consume_key` docstring — `app.py:987-988` still says `q` is a priority binding that can never be consumed, false since 1.1 · touches: src/ganger/tui/app.py · status: todo · deps: none
  Filed 2026-11-19 from the 1.1 (GQ) fan-out review. Suggested text: "Priority bindings (e.g. Textual's default ctrl+c) are checked before the key is forwarded here at all, so they can never be consumed."

### Tier 2 — Overlay correctness + borrowed UX (yanger's paid-for fixes)

- [ ] G4 Convert CommandInput / HelpOverlay / SearchInput to `ModalScreen`s. `[C1]` · status: todo · deps: GATE-input-diff G7
  `[C1]` The border-render fix already landed (above), but all three are still
  display-toggled `Container`s (`help_overlay.py:18`, `search_input.py:22`,
  `command_input.py:70`), so they don't own the keyboard — HelpOverlay ignores
  arrow/`j`/`k` exactly the way yanger's did before its fix. Copy yanger's
  `ModalScreen` conversion (focus capture, key isolation, top-layer render) and its
  pilot-harness verification. Depends on / pairs well with G7's modern runtime.
  *Impact High · Effort M.*
  - **Also move key handling onto a `GangerScreen(Screen)`.** Key handling currently
    lives on the `App`, which is the root of *every* screen's bubble chain — and that one
    fact is the root cause of both oddities G0 had to work around: modal keys bubble
    through the App (hence G0's `len(self.screen_stack) > 1` guard), and the App is the
    last hop so `event.stop()` is a no-op there (hence `_consume_key` needing
    `prevent_default()`). Move `on_key` / `_dispatch_chord` / `_CHORD_PREFIXES` onto a
    base screen and **both dissolve by construction**: a pushed modal's keys bubble to the
    *modal*, never traversing the base screen, so the guard becomes unnecessary; and a
    bare `event.stop()` at the screen suffices, because the event then never reaches
    `App._on_key`. Not done in G0 because `GangerApp` composes directly into the default
    screen, so this touches `compose`/`on_mount` and every `self.miller_view` reference —
    a refactor that would have swamped G0's evidence. G4 already makes screen-ownership
    the app's operative model, so it belongs here.
  - **This also fixes the in-screen overlays.** Because `HelpOverlay`, `CommandInput` and
    `SearchInput` are `Container`s rather than `Screen`s, G0's `screen_stack` guard does
    **not** cover them: `j`/`k` and chords still drive the miller view *behind* an open
    help overlay. Converting them to `ModalScreen`s (this item's whole point) puts them on
    the screen stack and the guard starts covering them for free.

- [ ] G5 Port yanger's `less`-style help search. `[B5]` · status: todo · deps: G4
  `[B5]` `/` opens a search box,
  Enter jumps to the first match (all highlighted), `n`/`N` cycle. yanger's
  **worktree branch** (`worktree-roadmap-knockout`, `HelpOverlay`) is a ready-made,
  tested reference — a port, not a net-new design. Best done after G4 (needs the
  modal + a real content row). *Impact Med · Effort M.*

- [ ] G6 Undo/redo via a core `OperationStack`. `[B-depth / C5]` · status: todo · deps: none
  `[B-depth / C5]` `action_undo`/
  `action_redo` are stubs while `dd`/`pp` already mutate. Build the stack in
  **core** (not the TUI) so the MCP server gets undo parity for free — the same
  seam yanger uses. *Impact High · Effort M.*

### Tier 3 — Foundational / velocity unlocks (from yanger's roadmap tech-debt)

- [ ] G7 Bump Textual off the `^0.47.0` pin. `[C2]` · status: todo · deps: GATE-input-diff
  `[C2]` `pyproject.toml:18` pins
  pre-theme-system Textual (lock = 0.47.1). **Rationale corrected 2026-07-12:** the
  "free `ctrl+p` command palette" claim is **wrong** — 0.47.1 *already ships* the
  command palette (`App.ENABLE_COMMAND_PALETTE` is `True`). The real gain is the
  **theme system** only. And that palette could never replace G1 regardless: it is a
  fuzzy `Provider` API yielding **zero-arg callbacks**, so it cannot express
  `:sort <field> [order]` or `:move <repo> <folder>` — G1's handlers are not wasted
  work, and a future Provider can reuse them *provided* they are free functions and
  not app-bound singleton state.
  **Version bound is a trap:** a literal `>=0.86` resolves to **8.2.8** (current
  latest) — i.e. exactly the `8.x` the roadmap warns against. Use an explicit
  ceiling: `textual = ">=0.86,<1.0"`.
  **Blocked** on the pending input diff being reviewed + committed: that diff is
  calibrated to 0.47.1 semantics (`_suggestion` private reactive; `cursor_position`
  chosen because `select_on_focus` doesn't exist on 0.47.1). A bump would silently
  degrade the Tab handler to a dead no-op — `getattr(w, "_suggestion", "")` swallows
  the change rather than failing loudly. G7 **must** re-verify `tests/test_tui_inputs.py`
  **and `tests/test_tui_keys.py`** — the latter's `was_consumed()` reads the private
  `_no_default_action`, which is the same silent-degradation trap: if Textual renames it,
  the assertion becomes a false *pass*, not a failure. (The `TestThroughRealDispatch`
  class in that file uses no private attributes and is the version-proof half.)
  *Impact Med · Effort M · velocity unlock.*

- [ ] G8 Custom-command `:run` registry. `[C3]` · status: todo · deps: none
  `[C3]` Greenfield (no `run_command` in
  `src/` today) — and a bigger win for GitHub than for YouTube (`:run clone`,
  `:run gh-pr`, `:run gh-issue`). **Bake in yanger's CRITICAL injection lesson from
  the start:** validate `owner`/`repo` against a strict charset *before* shell
  substitution — a template that embeds `{id}` inside quotes defeats `shlex.quote`
  and a `$(…)` payload executes. Ship the MCP tool gated + opt-in, mirroring
  yanger's `mcp.allow_custom_commands`. *Impact High · Effort M-L.*

- [ ] G9 Narrow the 41 broad `except Exception`. `[C4]` · status: todo · deps: none
  `[C4]` 41 sites in `src/`
  swallow errors; bugs vanish instead of propagating. Replace with specific
  exceptions (GitHub API / rate-limit / IO) per site — the same discipline yanger
  applied to its handlers. *Impact Med (correctness) · Effort M · per-site
  judgment.*

- [ ] G11 MCP elicitation gates for mutating tools. `[C5]` · status: todo · deps: G6 G8
  `[C5]` Parity with yanger's
  gated-mutation approach: destructive MCP tools should elicit confirmation rather
  than act silently. Naturally follows G6 (undo) and G8 (custom commands).
  *Impact Med · Effort M.*

- [ ] G14 MCP `delete_virtual_folder` on an unknown folder id reports success — check `cursor.rowcount == 0` after the DELETE and raise `CacheError` · touches: src/ganger/core/cache.py, tests/test_cache.py · status: todo · deps: none
  Filed 2026-11-19 from the 1.2 (GD) fan-out review, fixer disposition 1 (rejected there as pre-existing and out of scope). Changes a pinned contract: `tests/test_cache.py::test_delete_nonexistent_folder` asserts the current no-error behavior and must be updated.

### Feature epic — Nested (hierarchical) folders (designed 2026-07-13)

Net-new feature, not a trust-gap fix. Design produced by a Fable architect pass against
live source; every claim below was code-verified. **Chosen design: adjacency list
(`parent_id`) + container semantics.** The alternatives (materialized path with
parent-scoped rules; closure table with union/rollup) were rejected — see the rationale
inline. Overall size **M**, sliced N1 → N2 → N3, each independently shippable and none
advertising what a later slice implements.

**The load-bearing decision — container semantics, not unions or scoped rules.** A
folder's repo set stays exactly what its `kind` computes today; children are
*navigational* (reached by descending), never merged into the parent. A child `rule`
folder evaluates against **all stars**, not the parent's members. The invariant this buys:
**moving a folder never changes what's inside it** — the behavior of every file manager,
and the one that keeps the app honest (a scoped-rule folder's own count would start lying
the moment you reparented it). Concretely it means `get_folder_repos` and all four kind
branches (`cache.py:1017-1167`) are **untouched** — that is what makes this an M and not
an L. Parent-scoped rules remain possible later as an explicit new `kind`; container
semantics doesn't foreclose them.

**Positions on the crux questions** (so a later implementer doesn't re-litigate): parent
*contains* children, never unions them (subtree rollup is an opt-in stat, not sidebar
truth). Rule scope is global, always. `all-stars` stays a pinned top-level `system` row —
the tree root is *implicit* (`parent_id IS NULL`); `all-stars` can neither be reparented
nor take children. Deletes **refuse** non-leaf/non-empty folders (cascade is ranger-native
but there is no undo yet — G6 is unlanded — so refusing is the only honest destructive
policy; revisit after G6). Folder clipboard: `dd`/`pp` on a folder = **move only**
(reparent); `yy` on a folder notifies "can't copy" (copying a rule folder duplicates a
live query; copying a curated one forks membership — both surprises).

Two code facts that shape the work (verified): `VirtualFolder.from_dict` does
`cls(**data)` (`models.py:256-261`), so **any new `virtual_folders` column crashes every
folder load unless the model field ships in the same commit** — schema + model are one
atomic slice. And `virtual_folders.name` is globally `UNIQUE` (`cache.py:347`), so
sibling-scoped names ("Archive" under two parents) need a table rebuild SQLite can't do
additively — **deferred** to a future v5, build only when a user asks for duplicate names.

**Sequencing / conflicts.** None of N1-N3 touches `command_input.py` / `search_input.py` /
`help_overlay.py`, so the uncommitted input diff blocking **G4/G7** is unaffected.
`FolderCreationModal` is already a `ModalScreen`, so N3's modal edit doesn't collide with
G4. **GQ still goes first** — N3 adds parent-folder-name typing surface to that
`q`-quits-and-loses-work bug. **GD pairs with N1** (same delete guard). Test discipline
follows G0's lesson: TUI behavior via `run_test()` pilots only, never by calling `on_key`
directly. New test files: `test_cache_migration_v4.py`, `test_folder_tree.py`,
`test_folder_nesting.py` (the reparent-is-inert-to-contents test *is* the container-
semantics contract), plus `test_mcp_server.py` / `test_tui_keys.py` additions incl. a
flat-data regression pilot (zero `parent_id`s → today's behavior exactly).

**Rejected cheaper alternative — `/`-delimited folder names, no schema change.** Renders
`python/ml` as an indented group for ~½ day, but it's wrong *here*: `name` surfaces raw in
MCP results (`tools.py:386`), the status bar (`app.py:794`), and modal validation, so a
naming convention becomes an unversioned protocol every consumer must parse; renaming a
parent becomes O(subtree) non-atomic UPDATEs racing the UNIQUE constraint; and it invites
LLMs to infer a hierarchy with no operations behind it (no move, no cycle safety, no delete
policy) — the exact advertise-what-isn't-real failure this roadmap exists to end. The real
change is one nullable column with zero membership-query changes, so the hack saves less
than it appears to.

- [ ] N1 Schema + core (the data model, fully tested before any UI) · status: todo · deps: 1.2
  *Effort S-M ·
  ships alone.* `SCHEMA_VERSION = 4`; `_migrate_v3_to_v4` adds one nullable column
  `virtual_folders.parent_id TEXT REFERENCES virtual_folders(id)` via the existing
  `_safe_add_column` + an index (additive, idempotent; pre-v4 folders keep `parent_id
  NULL` == top-level, so a flat layout renders identically). `_repair_folder_parents`
  runs every `initialize()` beside `_repair_folder_kinds` (`cache.py:449`): dangling
  parent → NULL, system-folder-with-parent → NULL, child-of-system → NULL, hand-edited
  cycle → cut + log. `VirtualFolder` gains `parent_id: Optional[str] = None` (+ `to_dict`).
  New cache methods: `set_folder_parent` (cycle-safe via a `WITH RECURSIVE` ancestor
  walk — refuse if the new parent is a descendant), `get_child_folder_ids`,
  `get_descendant_folder_ids`. New pure module `core/folder_tree.py` (`flatten_tree`,
  `ancestors_of` — no I/O, fully unit-testable). `folder_manager.reparent_folder` shaped
  as a single-call mutation so **G6**'s future `OperationStack` can wrap it. **Bundle
  GD's delete guard here** — N1's non-leaf guard lands in the same
  `cache.delete_virtual_folder`. MCP `list_folders` passes through `parent_id` + a derived
  `path`. TUI still renders flat (nothing hidden = nothing dishonest).

- [ ] N2 TUI read path · status: todo · deps: N1
  *Effort M (pilot tests dominate).* `FolderColumn` renders the
  tree flattened with indentation + `▸`/`▾` expand/collapse markers (`collapsed: set[str]`),
  `focused_column` **stays `{0,1,2}`** — repos never nest, so the whole hierarchy lives in
  column 0 and the typed three-column frame (load-bearing for search, status bar, the `gd`
  chord guard) survives. `h`/`l` gain tree semantics that **degrade to today's** when flat:
  `l` = expand, else move to repo column; `h` = collapse, else jump to parent. The
  parallel folder-index math in `on_search_query` (`app.py:879-889`) and `_select_folder`
  (`app.py:235-247`) moves behind new `FolderColumn` APIs (`apply_search`,
  `select_folder_by_id` which auto-expands ancestors) — a cleanup this code needs anyway.

- [ ] N3 Write paths · status: todo · deps: N2 1.1
  *Effort S-M.* `FolderCreationModal` takes an optional parent and
  shows a "Parent: …" line; `gn` in the folder column creates a *child* of the selection
  (ranger-native, and shown in the modal, so honest). Folder `dd`/`pp` = move-only, which
  also fixes a pre-existing quirk: `on_ranger_command` always reads the repo column
  (`app.py:920-949`), so `dd` with the folder column focused currently cuts the repo
  behind it — folder-clipboard work must branch on `focused_column`. MCP gains a
  `move_folder` tool + `parent_id` on create. **New chords plug into `_dispatch_chord`
  (`app.py:993`)** — if **G2**'s `CHORD_TO_COMMAND`/`HANDLERS` has landed they become
  `HANDLERS` entries, else two `elif`s pointing at G2.

### Docs

- [ ] D1 Reconcile the aspirational docs. `[C8]` · status: todo · deps: GATE-D1
  `[C8]` `CLAUDE.md` and
  `PHASE_2B_COMPLETE.md` present ganger as "fully functional" while the `:` palette
  is largely a facade and ~15 keys are dead. Decide the tone/scope: mark stubs
  "coming soon" in help, or hold the "complete" claim until G1–G3 land. Also: the
  TUI source carries `Modified:` header lines that violate the global
  "git tracks this" standard — a trivial cleanup gated only on your say-so.

- [ ] D1.1 Remove the `Modified:` header lines from the TUI source (the trivial cleanup inside source D1) · status: todo · deps: GATE-D1-headers

- [ ] R1 (P1) `gn` creates no folder: `FolderCreationModal` posts `FolderCreated` on itself and dismisses on the next line, so `GangerApp.on_folder_created` never runs · acceptance: a `run_test()` pilot over the real `GangerApp` presses `gn`, types a folder name, submits, and asserts the folder exists in the cache and in the folder column; the modal returns its values through `dismiss(result)` (or posts on the app), not a message on the dismissed screen · deps: none · status: todo
  Promoted 2026-12-12 from (S24) in `## Proposed` (ganger self-audit, 2026-12-10), which reproduced it on Textual 0.47.1 in three pilot trials. Code: `self.post_message(FolderCreated(...))` then `self.dismiss()` in `src/ganger/tui/ui/modals/folder_creation_modal.py`; handler `on_folder_created` at `src/ganger/tui/app.py:822`, pushed at `app.py:646`. Do before G13 (Escape closes the same modal) and N3 (nested-folder write paths, which extend this modal). Touches `folder_creation_modal.py` and `app.py`.

## Proposed

- **(S1) Help overlay should DERIVE implemented-ness from the dispatch tables.** The help overlay auto-generates from the registry (`help_overlay.py:134-176`), so it advertises everything registered whether or not it works — that is the trust gap, at its source. The obvious fix (add `implemented: bool` to `Keybinding`/`Command`) is **rejected**: it would be a *fourth* hand-maintained truth table alongside `BINDINGS`, `handle_navigation` and `_dispatch_chord`, and it can go stale in the direction that matters — claiming "implemented" when it isn't. Instead derive it: `key in CHORD_TO_COMMAND or key in NAV_KEYS or key in {b.key for b in BINDINGS}`. This is **unblocked by G2**, which turns `_dispatch_chord` into an enumerable dict — an `if/elif` cannot be introspected, so the help overlay can never ask it what works. Do it after G2, not before. (G0 already does the local version of this for chords: an honest `notify` when a chord is advertised but unimplemented.) · needs-human
- **(S2) D2 — Smart/dynamic folders — keep and deepen (unlike yanger).** yanger *deprioritizes* smart/auto playlists (low-fit for YouTube's messy metadata). The asymmetry is real and worth stating: GitHub's **structured** topics/language make rule-driven folders and auto-categorization a *core-right* fit for ganger. This is a "keep investing" note, not a build task — ganger already has the mechanism. · needs-human
- **(S3) A sync that returns nothing deletes every repo, membership and tag** (source: yanger-to-ganger consult, 2026-12-10): A GraphQL response with no `viewer` becomes an empty page, and the sync then prunes all non-stub repos; folder_repos and user_tags cascade. Treat a missing `viewer` as an error, and refuse to prune when the fetched count is zero or below `totalCount` while the cache holds repos. · premise: `_extract_starred_repositories_payload` in src/ganger/core/github_client.py returns `{}`, and `prune_starred_repos(repo_ids)` in `_load_starred_repos_incrementally`, src/ganger/core/data_loader.py · filed: 2026-12-10 by add-to-roadmap · needs-human
- **(S4) Auto-categorize overwrites manual links in hybrid folders** (source: yanger-to-ganger consult, 2026-12-10): `add_repo_to_folder` uses `INSERT OR REPLACE`, so a matching repo's manual row becomes `is_manual=0, position=NULL` on every start (reproduced). Use an upsert that never downgrades a manual row. · premise: `INSERT OR REPLACE INTO folder_repos` in src/ganger/core/cache.py · filed: 2026-12-10 by add-to-roadmap · needs-human
- **(S5) Folders and user tags live in a cache directory** (source: yanger-to-ganger consult, 2026-12-10): `~/.cache/ganger/ganger.db` is the only copy of local organisation data, in a directory XDG treats as disposable. Decide where it belongs (XDG data directory, or a second file), add one path resolver as yanger's config/paths.py did, and add `ganger export` / `ganger import` of folders, memberships and tags as JSON. · premise: `db_path: str = "~/.cache/ganger/ganger.db"` in src/ganger/config/settings.py · filed: 2026-12-10 by add-to-roadmap · needs-human
- **(S6) The REST fallback erases topics and star dates** (source: yanger-to-ganger consult, 2026-12-10): When the incremental sync fails, the REST fallback returns repos with no topics and no `starred_at`, and the upsert writes those over the cached values, emptying rule folders. Keep existing values when the incoming ones are empty, or fail the sync. · premise: `return self._get_starred_rest()` in `_get_starred_graphql`, src/ganger/core/github_client.py · filed: 2026-12-10 by add-to-roadmap · needs-human
- **(S7) `ganger mcp` can write to the protocol stream and read from it** (source: yanger-to-ganger consult, 2026-12-10): With no stored token the server builds a non-silent `GitHubAuth`, which prints a banner and may prompt for a token on stdin, the JSON-RPC pipe. Pass `silent=True` and fail fast with "run `ganger auth`", as yanger's `_ensure_auth` does. · premise: `auth = GitHubAuth(` without `silent=True` in src/ganger/mcp/server.py · filed: 2026-12-10 by add-to-roadmap · needs-human
- **(S8) MCP tool results are Python repr, not JSON, and unbounded** (source: yanger-to-ganger consult, 2026-12-10): `call_tool` returns `str(result)`; `list_starred_repos` returns every star. Return `json.dumps`, add `limit`/`offset` and a size budget with a `truncated` field, and test `call_tool` itself (tests call `_handle_tool_call` directly). · premise: `text=str(result)` in src/ganger/mcp/tools.py · filed: 2026-12-10 by add-to-roadmap · needs-human
- **(S9) The test suite creates the developer's real config and cache folders** (source: yanger-to-ganger consult, 2026-12-10): Add an autouse fixture that points HOME (or a GANGER_* override) at a temp folder, and a faithful fake GitHubAPIClient with a signature guard in place of MagicMock; drop the test-only `graphql.query` branch in github_client.py. · premise: `get_config_dir()` in tests/test_settings.py, and no `autouse` fixture in tests/conftest.py · filed: 2026-12-10 by add-to-roadmap · needs-human
- **(S10) Text in [brackets] vanishes or raises in the status bar, toasts and help** (source: yanger-to-ganger consult, 2026-12-10): The help overlay drops every `[optional]` argument (e.g. `:sort <field> [order]` shows as `:sort <field>`), and a folder named `[/]` raises MarkupError in a toast. Port yanger's ui/markup.py and escape folder names, error text, command syntax and context labels. · premise: `f"    [dim]{cmd.syntax}[/dim]"` in src/ganger/tui/ui/help_overlay.py · filed: 2026-12-10 by add-to-roadmap · needs-human
- **(S11) A rule folder's count is not its contents, and `dd` out of one does nothing** (source: yanger-to-ganger consult, 2026-12-10): The count reads folder_repos while a rule folder's contents come from a tag query (reproduced: count 0 with 2 repos shown). Count through the same query that lists the folder; refuse cut from rule and system folders with a message; stop writing `is_manual=0` rows that only the count reads. · premise: `SELECT COUNT(*) as count FROM folder_repos` in `get_virtual_folders`, src/ganger/core/cache.py · filed: 2026-12-10 by add-to-roadmap · needs-human
- **(S12) `auto_categorize_all` raises TypeError on every run and the error is dropped** (source: yanger-to-ganger consult, 2026-12-10): `sum(len(r) for r in categorized.values())` runs over ints; the TypeError is logged and dropped. Fix it, and let it lead G9 (narrow the broad excepts). · premise: `sum(len(r) for r in categorized.values())` in src/ganger/core/data_loader.py · filed: 2026-12-10 by add-to-roadmap · needs-human
- **(S13) Nine settings are read by nothing; MCP and TUI use different cache lifetimes** (source: yanger-to-ganger consult, 2026-12-10): Never read: github.cache_enabled, github.cache_ttl, cache.metadata_ttl, cache.load_on_startup, behavior.confirm_unstar, auto_refresh, sort_order, mcp.enable_session_state, mcp.max_history. `ganger mcp` always exports a 1 h cache lifetime, so MCP refetches all stars hourly while the TUI uses 24 h. Wire or remove each setting, add yanger's every-field-is-settable-or-listed test, and make the repos_ttl default agree. · premise: `os.environ["GANGER_CACHE_TTL"] = str(cache_ttl)` in src/ganger/cli.py, and `cache.get("repos_ttl", 3600)` in src/ganger/config/settings.py · filed: 2026-12-10 by add-to-roadmap · needs-human
- **(S14) The rate limit shown and checked is a local guess** (source: yanger-to-ganger consult, 2026-12-10): RateLimiter counts from 0 per process; `update_from_headers` and `get_rate_limit_status` have no callers and RateLimitUpdate is never posted, so the README pre-check can never fire. Read GitHub's own figures and post RateLimitUpdate. · premise: `grep -rn "update_from_headers\|RateLimitUpdate(" src/` matches only the definitions · filed: 2026-12-10 by add-to-roadmap · needs-human
- **(S15) User tags have no user** (source: yanger-to-ganger consult, 2026-12-10): The many-to-many user-tag tables exist only in core/cache.py: no TUI key and no MCP tool reads or writes a tag. Add TUI keys and MCP tools (tag_repo, untag_repo, list_tags, tags in repo results), and correct the roadmap's Strengths note. · premise: `grep -rn "add_user_tag\|set_user_tags" src/ganger/tui src/ganger/mcp` (no match) · filed: 2026-12-10 by add-to-roadmap · needs-human
- **(S16) Open the cache in WAL mode** (source: yanger-to-ganger consult, 2026-12-10): The TUI and the MCP server write the same SQLite file; set WAL and a busy timeout as yanger's cache does. · premise: `_connect` in src/ganger/core/cache.py sets only `foreign_keys` · filed: 2026-12-10 by add-to-roadmap · needs-human
- **(S17) Raise `mcp` to the version yanger runs** (source: yanger-to-ganger consult, 2026-12-10): Elicitation, sampling, resources and prompts need mcp >= 1.25; on 0.9.1 a confirm gate is inert. Prerequisite of G11 (MCP elicitation gates). · premise: `mcp = "^0.9.0"` in pyproject.toml · filed: 2026-12-10 by add-to-roadmap · needs-human
- **(S18) Search over stars: FTS5 on name, description, topics and README** (source: yanger-to-ganger consult, 2026-12-10): A cache migration, an MCP `search_stars` tool and a TUI `:grep`. Decide which migration number it takes relative to N1 (nested folders), which also claims schema version 4. · premise: none — new scope · filed: 2026-12-10 by add-to-roadmap · needs-human
- **(S19) Paced README backfill with a progress line** (source: yanger-to-ganger consult, 2026-12-10): Port yanger's fetch_gap paced batch and status-bar progress line; stop at the first rate-limit answer; cached repos cost nothing. · premise: none — new scope · filed: 2026-12-10 by add-to-roadmap · needs-human
- **(S20) `ganger table [repos|folders|tags]` and MCP `query_table`** (source: yanger-to-ganger consult, 2026-12-10): Flat exports over SQL views, as yanger's table_views.py. · premise: none — new scope · filed: 2026-12-10 by add-to-roadmap · needs-human
- **(S21) Obsidian export, one note per repo, plus an awesome-list Markdown export per folder** (source: yanger-to-ganger consult, 2026-12-10): `:export` is advertised with no backend. One note per repo with frontmatter (full_name, url, language, topics, user_tags, folders, starred_at) and a `## Notes` section kept across re-exports, as yanger 4.5/4.17. · premise: `":export <format> [filename]"` in src/ganger/tui/keybindings.py, and no export code in src/ · filed: 2026-12-10 by add-to-roadmap · needs-human
- **(S22) `yn` / `yp` copy owner/repo, URL or clone URL to the system clipboard** (source: yanger-to-ganger consult, 2026-12-10): Port yanger's core/system_clipboard.py. · premise: none — new scope · filed: 2026-12-10 by add-to-roadmap · needs-human
- **(S23) Unreachable or misleading surface** (source: yanger-to-ganger consult, 2026-12-10): The `ctrl+shift+r` binding (terminals cannot send it), the `logout --revoke` flag (ignored) and the hardcoded `status` text in cli.py, and `v:visual gb:browser` in the status-bar hints (neither implemented). · premise: `Binding("ctrl+shift+r"` in src/ganger/tui/app.py · filed: 2026-12-10 by add-to-roadmap · needs-human
- **(S24) `gn` creates no folder: the modal's message is dropped** (source: ganger self-audit, 2026-12-10): FolderCreationModal.create_folder posts FolderCreated on the modal and dismisses it on the next line; on Textual 0.47.1 GangerApp.on_folder_created never runs (pilot, three trials). Post on the app or return the values through dismiss(result), and add a pilot that types a name and asserts the folder exists. Do before G13 (Escape in the folder modal) and N3 (nested-folder write paths). · premise: `self.post_message(FolderCreated(name, description, auto_tags))` followed by `self.dismiss()` in src/ganger/tui/ui/modals/folder_creation_modal.py · filed: 2026-12-10 by add-to-roadmap · needs-human
- **(S25) An end-to-end pilot over the real GangerApp** (source: ganger self-audit, 2026-12-10): No test runs GangerApp.on_mount with a real cache; tui/app.py is at 34% coverage and on_folder_created, on_ranger_command, on_search_query and action_delete_folder are untested. Add a fixture that seeds a temp cache, starts the real app with no token, and drives create, copy, paste, delete and search. · premise: `grep -rn "on_folder_created\|on_ranger_command\|on_search_query" tests/` matches nothing · filed: 2026-12-10 by add-to-roadmap · needs-human
- **(S26) Nothing is selected at startup** (source: ganger self-audit, 2026-12-10): _select_folder assigns selected_index = 0, already 0, so no FolderSelected is posted and the repo column reads "Select a folder" until j then k; commit 1a93666 removed the explicit post. Load the selected folder explicitly after load_folders. · premise: `_select_folder` in src/ganger/tui/app.py posts no FolderSelected · filed: 2026-12-10 by add-to-roadmap · needs-human
- **(S27) A network error deletes the saved token** (source: ganger self-audit, 2026-12-10): _verify_token returns False for every exception and authenticate then unlinks the token file, so starting offline or during a GitHub outage forces re-authentication. Treat only a 401 as invalid; keep the file and report "could not reach GitHub" otherwise. · premise: `except Exception:` returning False in `_verify_token`, and `self.token_file.unlink()` in src/ganger/core/auth.py · filed: 2026-12-10 by add-to-roadmap · needs-human
- **(S28) MCP mutations: validate ids, make move atomic, flag errors** (source: ganger self-audit, 2026-12-10): move_repo_to_folder to an unknown folder removes the repo from the source and then fails; remove_repo_from_folder, get_folder_repos and get_folder_stats accept unknown ids; failures return as plain text with isError false. Check ids first, move in one transaction, raise so the SDK marks the result an error. Extends G14 (delete of an unknown folder reports success). · premise: `move_repo` in src/ganger/core/folder_manager.py calls remove_repo_from_folder then add_repo_to_folder; `text=f"Error: {str(e)}"` in src/ganger/mcp/tools.py · filed: 2026-12-10 by add-to-roadmap · reinforces: S8 · needs-human
- **(S29) MCP returns REST ids that its folder tools reject** (source: ganger self-audit, 2026-12-10): get_repo_details and search_repositories build repos from REST (id=str(repo.id)) while the cache is keyed by GraphQL node ids, so their ids fail in add_repo_to_folder and suggest_folders_for_repo, and READMEs cached by MCP are never found by the TUI. Resolve by full_name or return the node id. · premise: `id=str(repo.id)` in `from_github_response`, src/ganger/core/models.py · filed: 2026-12-10 by add-to-roadmap · needs-human
- **(S30) MCP star and unstar leave the cache stale** (source: ganger self-audit, 2026-12-10): After unstar_repository the repo stays in list_starred_repos and in folders until the next full sync (up to 24 h). Update or invalidate the cached row in the same call. · premise: the star_repository and unstar_repository branches of `_handle_tool_call` in src/ganger/mcp/tools.py call only github.star_repo / github.unstar_repo · filed: 2026-12-10 by add-to-roadmap · needs-human
- **(S31) Paste into a rule or system folder reports success and does nothing** (source: ganger self-audit, 2026-12-10): pp into "Python Projects" or All Stars writes a folder_repos row those folders ignore, raises the count, toasts "Copyd 1 repo(s)", and the stray row then blocks deleting the folder. Refuse with a message, and build the toast from whole words. · premise: `clipboard_paste` in src/ganger/core/folder_manager.py checks no folder kind; `capitalize()}d` in src/ganger/tui/app.py · filed: 2026-12-10 by add-to-roadmap · reinforces: S11 · needs-human
- **(S32) Serialise repo-column refreshes** (source: ganger self-audit, 2026-12-10): RepoColumn.set_repos awaits remove_children() then mount_all() with no lock, and the sync task and key handlers both call it; two concurrent calls show every repo twice. This race produced the April crash in error-message.txt on the older per-item mount. Add a lock or a generation counter. · premise: `set_repos` in src/ganger/tui/ui/miller_view.py holds no lock · filed: 2026-12-10 by add-to-roadmap · needs-human
- **(S33) A forced sync the user can reach, and honest offline messages** (source: ganger self-audit, 2026-12-10): The only sync trigger is ctrl+shift+r, which terminals cannot send to Textual 0.47.1; offline it toasts "Syncing with GitHub..." and stops; the status bar says "Ctrl+R to sync" though Ctrl+R only re-reads the cache; sign-in is never retried in a session. Bind a reachable key (gR), retry sign-in on it, and say when a sync cannot start. Overlaps G2 (wire the dead keys). · premise: `"Offline mode - Ctrl+R to sync"` in src/ganger/tui/app.py · filed: 2026-12-10 by add-to-roadmap · reinforces: S23 · needs-human
- **(S34) Search: clear it, keep it in step, move to the match** (source: ganger self-audit, 2026-12-10): An empty query is ignored and Esc does nothing, so highlights cannot be cleared; search_matches survives a folder change and marks unrelated rows; Enter never moves the cursor; a search from the preview column is silent. Fix these with n/N (in G2). · premise: `cancel_search` in src/ganger/tui/app.py is `pass`, and `if self.input_field and self.input_field.value:` in src/ganger/tui/ui/search_input.py · filed: 2026-12-10 by add-to-roadmap · needs-human
- **(S35) Help overlay and app disagree about whether help is open** (source: ganger self-audit, 2026-12-10): Esc hides the overlay without resetting show_help, so the next ? is swallowed; the overlay also drops every [repo]/[folder]/[search] context label. Have the overlay tell the app, or let G4 (convert overlays to modal screens) replace the flag. · premise: `on_key` in src/ganger/tui/ui/help_overlay.py calls self.hide() and never touches app.show_help · filed: 2026-12-10 by add-to-roadmap · needs-human
- **(S36) A resumed sync must not prune as if it were a full snapshot** (source: ganger self-audit, 2026-12-10): Resuming seeds the keep-set with every cached repo, so repos unstarred since stay, and the state is marked complete with cached_count above total_count. On resume, skip the prune and leave the sync incomplete, or restart from the first page. · premise: `repo_map = {repo.id: repo for repo in (existing_repos or [])}` before `prune_starred_repos(repo_ids)` in src/ganger/core/data_loader.py · filed: 2026-12-10 by add-to-roadmap · reinforces: S3 · needs-human
- **(S37) The REST fallback cannot write to a GraphQL-filled cache** (source: ganger self-audit, 2026-12-10): REST ids differ from node ids and the upsert conflicts only on id, so the write raises `UNIQUE constraint failed: starred_repos.full_name` and is dropped (reproduced); a reused repo name does the same. The fallback is dead rather than destructive: remove it or match on full_name. Corrects S6's mechanism. · premise: `ON CONFLICT(id) DO UPDATE` in `_upsert_starred_repos`, src/ganger/core/cache.py, with `full_name TEXT NOT NULL UNIQUE` · filed: 2026-12-10 by add-to-roadmap · supersedes: S6 · needs-human
- **(S38) Write a log file** (source: ganger self-audit, 2026-12-10): No logging handler is configured, so inside the TUI every logged error is lost; 43 `except Exception` sites rely on those logs. Configure a rotating file under the config directory and show its path in the failure toast. Prerequisite of G9 (narrow the broad excepts). · premise: `grep -rn "basicConfig\|addHandler" src/` matches nothing · filed: 2026-12-10 by add-to-roadmap · needs-human
- **(S39) The pre-April cache was left behind** (source: ganger self-audit, 2026-12-10): Commit 1d4983e moved the TUI cache from <config dir>/cache.db to ~/.cache/ganger/ganger.db with no migration, so folders made before April are stranded (a ~/.config/ganger/cache.db exists on this machine). On first start, detect the old file and import or announce it. · premise: `_resolve_cache_path` in src/ganger/tui/app.py never reads the config directory's cache.db · filed: 2026-12-10 by add-to-roadmap · reinforces: S5 · needs-human
- **(S40) Commit the lock file; fix the rate-limit read** (source: ganger self-audit, 2026-12-10): poetry.lock is gitignored, so installs float; on PyGithub 2.11 get_rate_limit() has no .core and get_rate_limit_status returns only an error dict. Track the lock and read .resources.core or .rate. Needed by G1's :rate. · premise: `core = rate_limit.core` in src/ganger/core/github_client.py, and `poetry.lock` in .gitignore · filed: 2026-12-10 by add-to-roadmap · reinforces: S14 · needs-human
- **(S41) Decide how a rule folder is deleted** (source: ganger self-audit, 2026-12-10): The 1.2 delete guard refuses any folder whose view is non-empty, so a rule folder that matches one repo, including all five defaults, can never be deleted from the TUI or MCP. Either allow deleting a rule folder with no manual rows, or say so and offer a forced delete. · premise: `repo_ids = {r.id for r in await self.get_folder_repos(folder_id)}` in `delete_virtual_folder`, src/ganger/core/cache.py · filed: 2026-12-10 by add-to-roadmap · needs-human
- **(S42) OAuth in the TUI: show the code or do not start the flow** (source: ganger self-audit, 2026-12-10): With GITHUB_OAUTH_CLIENT_ID set and no token, the TUI opens a browser and never shows the device code; OAuthModal exists and is unused. The env var is undocumented, so `ganger auth` falls back to a token prompt while the README calls OAuth recommended. Wire the modal or drop it, and document the variable. · premise: `grep -rn "OAuthModal(" src/` matches nothing · filed: 2026-12-10 by add-to-roadmap · needs-human
- **(S43) Retire error-message.txt and correct error-cause.txt** (source: ganger self-audit, 2026-12-10): The April crash was a RecursionError from about 480 queued per-item mount callbacks, reproduced on the pre-fix commit 71468f0 and fixed at HEAD by mount_all; error-cause.txt names markup as the top suspect, which is wrong. Delete the 3.9 MB untracked dump and fix or remove the tracked diagnosis. · premise: `git ls-files error-cause.txt` lists it, and error-message.txt is untracked at the repo root · filed: 2026-12-10 by add-to-roadmap · needs-human

## Open questions

None in the source.

## Changelog

- **G3 — README preview in the third Miller column, done except one clause.** Merged 2026-11-19 at `6e4d18e` (`6f509de`, `7272392`; fan-out run `20261119-1900`). `PreviewPane` fetches the README in an exclusive worker: cache first (keyed by the GraphQL node id), `asyncio.to_thread(get_readme)` after a 0.2s debounce, loading / no-README / error states, a 30s sign-in wait that ends in an error, a rate-limit pre-check, and truncation at 10,000 characters; `app.py` unchanged. **Unmet clause:** "a fetch error must show as an error state, never as an empty README" fails for rate-limit and 5xx errors, which `get_readme` swallows. Carried by G12. Reviewed by agents only (planner, plan critic, 2 reviewers, fixer); no human code review.
- **G10 — MCP cache-coverage signaling.** Merged 2026-11-19 at `7a68821` (`04c0c9a`, `c35cbad`). Five MCP read tools return a `cache` block (`source`, `synced_at`, `age_seconds`, `stale`, `complete`, counts) built from existing sync-state metadata; a live GitHub result is never stale, and an incomplete sync counts as stale. Agent-reviewed only.
- **1.2 — GD, the delete-non-empty-folder guard moved into the cache layer.** Merged 2026-11-19 at `7a68821` (`04c0c9a`, `c35cbad`). `cache.delete_virtual_folder` raises `CacheError` for a folder that holds repos (view members plus hidden manual links) or is the `system` folder `all-stars`, so the TUI and MCP agree; the guard block is where N1 adds its sub-folder check. Shipped ahead of N1, not together with it. Open design point: a rule folder matching any repo cannot be deleted from either caller. Agent-reviewed only.
- **1.1 — GQ, typing `q` no longer quits the app.** Merged 2026-11-19 at `62ae0a6` (`b00f9fb`). Dropped `priority=True` from the `q` binding at `app.py:73`; four `run_test()` pilots cover search, command mode, the new-folder modal, and `q` still quitting from the columns. Unplanned (one-line fix), agent-reviewed only. Follow-ups: G13, G15.
- **G0 · Repaired the chord-prefix state machine.** `b61e8fd` (2026-07-12) — `on_key` delegated to `miller_view.handle_navigation()` *before* checking `_pending_command`, and the handled path returned early **without clearing the prefix**. A stale prefix therefore survived a navigation key and desynchronized every chord that followed: after `d`,`j` a single `d` completed a mutating `dd` (clipboard cut) the user never asked for, and `gg` needed a third `g`. `on_key` now resolves a live prefix before navigation, clears it on every path (including the new modal-screen guard), and has a three-way outcome — implemented → dispatch · advertised-but-unimplemented → honest `notify` · not-a-chord → fall through untouched. Also: chords no longer fire *through* an open modal (`gn` used to push a second folder-creation modal on top of the first), and `_consume_key()` uses `prevent_default()` rather than the decorative `event.stop()`. 20 new tests in `tests/test_tui_keys.py`; suite 259 → 279 committed.

  > **A false claim was made and retracted the same day, recorded because the lesson is
  > worth more than the fix.** A discovery agent, an adversarial reviewer, and an initial
  > repro all asserted that a stale prefix "silently disables `?`, `:` and `/`" — which
  > would have made this a High-severity blocker of G1. **It is false.** The repro called
  > `GangerApp.on_key()` *directly*, bypassing Textual's dispatch. A real pilot shows all
  > three still fire: `Message.stop()` only halts **bubbling to a parent**, and the `App`
  > is the root of the chain — `GangerApp.on_key` and `App._on_key` (which runs
  > `check_bindings`) are *both* yielded by the same MRO walk (`message_pump.py:670`) and
  > invoked in one loop with no stop-check between them. Suppressing a binding needs
  > `prevent_default()`. **Never verify TUI behavior by calling a framework hook
  > directly** — handlers compose with their parents rather than replacing them, so
  > behavior is emergent from dispatch. Use `run_test()`.
