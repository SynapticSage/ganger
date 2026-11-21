"""Regression tests for the command/search input rendering bug family.

The user reported: "when I open the command dialogue and type, the text doesn't
show." Root causes found and fixed (all version-verified on Textual 0.47.1):

  1. A `border` inside a height:1 Input consumes one full row top AND bottom,
     leaving ZERO content rows, so the value text is never composited.
  2. A `margin-top` (command) / vertical layout (search) that pushed the input
     row out of the container's few available rows.
  3. A white-on-white `.input--cursor` override that hid the char under the cursor.
  4. A Tab handler that read `Input.suggestion` — an attribute that does NOT exist
     on Textual's Input (0.47.1 exposes only the private `_suggestion`) — so every
     Tab press raised AttributeError and crashed the app.
  5. A focus race: the Input is auto-focused while empty (cursor->0), then show()
     sets value=":" but the redundant focus() is a no-op, so the cursor stays at 0
     and the first keystrokes land BEFORE the ":", breaking the submit gate.

These assert against the COMPOSITED screen (what the user actually sees) rather
than Input.value, because Input.value is populated even when the text is invisible
— trusting it is exactly what let this bug hide.
"""

import pytest
from textual.app import App, ComposeResult

from ganger.tui.ui.command_input import CommandInput
from ganger.tui.ui.search_input import SearchInput


def composited_text(app: App) -> str:
    """Render the full screen and return it as plain text (WYSIWYG capture)."""
    strips = app.screen._compositor.render_strips()
    return "\n".join(strip.text for strip in strips)


class CommandInputApp(App[None]):
    def compose(self) -> ComposeResult:
        self.command_input = CommandInput(id="command-input")
        yield self.command_input


class SearchInputApp(App[None]):
    def compose(self) -> ComposeResult:
        self.search_input = SearchInput(id="search-input")
        yield self.search_input


@pytest.mark.asyncio
async def test_command_input_paints_typed_text_and_keeps_colon_prefix():
    """Typing in command mode must be VISIBLE and keep its ':' prefix."""
    app = CommandInputApp()
    async with app.run_test(size=(80, 6)) as pilot:
        app.command_input.show(":")
        await pilot.pause()
        for ch in "help":
            await pilot.press(ch)
        await pilot.pause()

        iw = app.command_input.input_widget
        # Prefix preserved -> on_input_submitted's startswith(":") gate passes.
        assert iw.value == ":help"
        # And it is genuinely painted, not merely held in .value.
        assert ":help" in composited_text(app), "typed command not composited"


@pytest.mark.asyncio
async def test_command_input_tab_completes_without_crashing():
    """Tab must accept the suggestion via `_suggestion` and never crash.

    The old code did `self.input_widget.suggestion` which raised
    AttributeError on every Tab press (there is no such attribute).
    """
    app = CommandInputApp()
    async with app.run_test(size=(80, 6)) as pilot:
        app.command_input.show(":")
        await pilot.pause()
        await pilot.press("h")  # ":h" -> suggester offers ":help"
        await pilot.pause()
        await pilot.press("tab")
        await pilot.pause()

        # No AttributeError (run_test would re-raise it at teardown), and the
        # suggestion was applied via the private `_suggestion` reactive.
        assert app.command_input.input_widget.value == ":help"


@pytest.mark.asyncio
async def test_search_input_paints_typed_text():
    """Typing a search query must be VISIBLE in the composited output."""
    app = SearchInputApp()
    async with app.run_test(size=(80, 6)) as pilot:
        app.search_input.show()
        await pilot.pause()
        for ch in "django":
            await pilot.press(ch)
        await pilot.pause()

        assert app.search_input.input_field.value == "django"
        assert "django" in composited_text(app), "typed query not composited"
