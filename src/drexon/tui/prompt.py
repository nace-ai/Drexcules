"""The prompt: a text box that edits as one does, as intern's does (`tui/widgets.py` on intern).

Enter sends, Shift+Enter or Ctrl+J starts a new line, a paste keeps its lines, and a click puts the cursor where it
lands. It grows with the text up to a few lines and scrolls past them. Shift with the arrows (or a drag) selects, a
double click selects a word and a triple click the line; typing, Backspace, Delete or a paste replace the selection.
Ctrl+C (Cmd+C where the terminal passes it on) copies what is selected, else clears the prompt. A command being typed
is completed in ghost text that → accepts, and the commands it could be are listed above the prompt (`matches`, drawn
by the app): ↑ and ↓ pick one, Tab takes it, and Enter takes it too where what is typed is not a command yet.
TextArea's own keys stay: F7 selects all, Ctrl+X cuts, Ctrl+Z and Ctrl+Y undo and redo, Ctrl+W or Alt+Backspace delete
a word, Ctrl+U and Ctrl+K delete to the line's ends.
"""

from __future__ import annotations

import ctypes
import functools
import os
import re
import sys
from collections.abc import Iterable
from typing import ClassVar

from textual import events
from textual.actions import SkipAction
from textual.binding import Binding, BindingType
from textual.message import Message
from textual.widgets import TextArea
from textual.widgets.text_area import Selection

NEWLINE_KEYS = ("shift+enter", "ctrl+j")
"""Start a new line: Shift+Enter where the terminal tells it from Enter, Ctrl+J everywhere."""
WORD = re.compile(r"[^\s]+")
"""What a double click selects: a run of characters between spaces, so a path is one word."""
SHIFT_MASK = 0x20000
"""`kCGEventFlagMaskShift`."""
HID_STATE = 1
"""`kCGEventSourceStateHIDSystemState`: the keyboard itself, whichever app has the focus."""


@functools.cache
def _core_graphics() -> ctypes.CDLL | None:
    if sys.platform != "darwin" or os.environ.get("SSH_CONNECTION") or os.environ.get("SSH_TTY"):
        return None  # over SSH the keys are typed on another machine
    try:
        library = ctypes.CDLL("/System/Library/Frameworks/CoreGraphics.framework/CoreGraphics")
        library.CGEventSourceFlagsState.restype = ctypes.c_uint64
        library.CGEventSourceFlagsState.argtypes = [ctypes.c_int32]
    except (OSError, AttributeError):
        return None
    return library


def shift_held() -> bool:
    """Whether Shift is down on this Mac's keyboard now. Shift+Enter reaches the app as a plain Enter where the
    terminal or a multiplexer between does not report it (Terminal.app, tmux), so an Enter with Shift down is read
    as Shift+Enter. False off a Mac, over SSH, or when it cannot ask."""
    library = _core_graphics()
    return library is not None and bool(library.CGEventSourceFlagsState(HID_STATE) & SHIFT_MASK)


class Prompt(TextArea):
    BINDINGS: ClassVar[list[BindingType]] = [
        Binding("ctrl+c,super+c", "copy_or_clear", "Clear", show=False),
        # TextArea's own keys stay; these add the Mac's, where the terminal passes Cmd and Option on.
        Binding("super+a", "select_all", "Select all", show=False),
        Binding("super+shift+z,ctrl+shift+z", "redo", "Redo", show=False),
        Binding("ctrl+delete", "delete_word_right", "Delete word right", show=False),
        Binding("super+delete", "delete_to_end_of_line", "Delete to line end", show=False),
        Binding("alt+left", "cursor_word_left", "Word left", show=False),
        Binding("alt+right", "cursor_word_right", "Word right", show=False),
        Binding("alt+shift+left", "cursor_word_left(True)", "Select word left", show=False),
        Binding("alt+shift+right", "cursor_word_right(True)", "Select word right", show=False),
        Binding("super+left", "cursor_line_start", "Line start", show=False),
        Binding("super+right", "cursor_line_end", "Line end", show=False),
        Binding("super+shift+left", "cursor_line_start(True)", "Select to line start", show=False),
        Binding("super+shift+right", "cursor_line_end(True)", "Select to line end", show=False),
        Binding("super+up", "cursor_document_start", "Start", show=False),
        Binding("super+shift+up", "cursor_document_start(True)", "Select to start", show=False),
        Binding("super+down", "cursor_document_end", "End", show=False),
        Binding("super+shift+down", "cursor_document_end(True)", "Select to end", show=False),
    ]

    class Submitted(Message):
        def __init__(self, prompt: Prompt, value: str) -> None:
            super().__init__()
            self.prompt = prompt
            self.value = value

        @property
        def control(self) -> Prompt:
            return self.prompt

    class Completing(Message):
        """The commands that complete what is typed have changed, or the one picked among them has."""

        def __init__(self, prompt: Prompt) -> None:
            super().__init__()
            self.prompt = prompt

        @property
        def control(self) -> Prompt:
            return self.prompt

    def __init__(self, *, placeholder: str, id: str, commands: Iterable[str] = ()) -> None:
        super().__init__(placeholder=placeholder, id=id, soft_wrap=True, highlight_cursor_line=False)
        self.commands = tuple(commands)
        self.matches: tuple[str, ...] = ()
        """The commands what is typed could be, while a command is being typed; the one typed, once its argument is."""
        self.picked = 0
        """Which of `matches` the ghost text completes and Tab takes."""
        self.sent: list[str] = []  # the messages sent, oldest first: Up in an empty prompt brings them back
        self.back = 0  # how many messages back Up has gone; 0: the prompt is the user's own

    def remember(self, text: str) -> None:
        if not self.sent or self.sent[-1] != text:
            self.sent.append(text)
        self.back = 0

    @property
    def recalled(self) -> bool:
        """Whether the prompt shows a message Up brought back, as it was sent: once edited, it is a draft."""
        return bool(self.back) and self.text == self.sent[-self.back]

    def recall(self, back: int) -> None:
        self.back = back
        self.text = self.sent[-back] if back else ""
        self.move_cursor(self.document.end)

    def action_cursor_up(self, select: bool = False) -> None:
        """On the first line, the message sent before the one shown, as a shell does; never over a draft."""
        if select or self.cursor_location[0] > 0 or self.back >= len(self.sent) or (self.text and not self.recalled):
            super().action_cursor_up(select)
        else:
            self.recall(self.back + 1)

    def action_cursor_down(self, select: bool = False) -> None:
        if select or not self.recalled or self.cursor_location[0] < self.document.line_count - 1:
            super().action_cursor_down(select)
        else:
            self.recall(self.back - 1)

    def action_copy_or_clear(self) -> None:
        if self.selected_text:
            self.action_copy()
        elif self.text:
            self.clear()
        else:
            raise SkipAction()  # nothing to clear: the app's own Ctrl+C says how to quit

    def take_paste(self, text: str) -> None:
        """A paste that reached the app while the prompt did not have the focus: it lands as if pasted here."""
        self.focus()
        if result := self._replace_via_keyboard(text, *self.selection):
            self.move_cursor(result.end_location)

    def _delete_selection(self) -> bool:
        start, end = self.selection
        if start == end:
            return False
        self._delete_via_keyboard(start, end)
        return True

    def action_delete_to_start_of_line(self) -> None:
        if not self._delete_selection():
            super().action_delete_to_start_of_line()

    def action_delete_to_end_of_line(self) -> None:
        if not self._delete_selection():
            super().action_delete_to_end_of_line()

    def action_cursor_document_start(self, select: bool = False) -> None:
        self.move_cursor((0, 0), select=select)

    def action_cursor_document_end(self, select: bool = False) -> None:
        self.move_cursor(self.document.end, select=select)

    async def _on_click(self, event: events.Click) -> None:
        """A double click selects the word under the pointer, a triple click its line."""
        if event.chain == 2:
            row, column = self.cursor_location
            for match in WORD.finditer(self.document[row]):
                if match.start() <= column <= match.end():
                    self.selection = Selection((row, match.start()), (row, match.end()))
                    break
        elif event.chain >= 3:
            self.select_line(self.cursor_location[0])

    @property
    def completing(self) -> bool:
        """Whether a command is being typed that the list above the prompt could complete."""
        return bool(self.matches) and " " not in self.text

    def take_match(self) -> None:
        """The command picked in the list replaces what is typed."""
        self.replace(self.matches[self.picked], (0, 0), self.document.end)
        self.move_cursor(self.document.end)

    async def _on_key(self, event: events.Key) -> None:
        if self.completing and (event.key == "tab" or (event.key in ("up", "down") and not self.recalled)):
            event.stop()
            event.prevent_default()
            if event.key == "tab":
                self.take_match()
            else:
                self.picked = (self.picked + (1 if event.key == "down" else -1)) % len(self.matches)
                self.update_suggestion()
            return
        if event.key == "enter" or event.key in NEWLINE_KEYS:
            event.stop()
            event.prevent_default()
            # A headless pilot sends synthetic keys. Never mix in keyboard state from another app.
            if event.key != "enter" or (not self.app.is_headless and shift_held()):
                self.replace("\n", *self.selection)
            elif self.completing and self.text.casefold() not in self.commands:
                self.take_match()  # `/th` is no command yet: Enter completes it, and the next one sends it
            else:
                # Emptied here, not when the app reads the message: a second Enter before it does sent the same
                # message twice, and the agent did the work twice
                text = self.text
                self.clear()
                self.post_message(self.Submitted(self, text))
            return
        await super()._on_key(event)

    def update_suggestion(self) -> None:
        text = self.text
        word, space, _ = text.partition(" ")
        typed = word.casefold()
        if not text.startswith("/") or "\n" in text:
            matches: tuple[str, ...] = ()
        elif space:
            matches = tuple(c for c in self.commands if c == typed)  # its line stays while its argument is typed
        else:
            matches = tuple(c for c in self.commands if c.startswith(typed))
        if matches != self.matches:
            self.matches, self.picked = matches, 0
        command = matches[self.picked] if matches and not space else ""
        self.suggestion = command[len(text) :] if command.startswith(typed) else ""
        self.post_message(self.Completing(self))
