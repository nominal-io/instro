"""Keyboard navigation and input controls for the connection form."""

from __future__ import annotations

from inspect import signature

from textual import events
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.widgets import Button, Collapsible, Input, Label, OptionList, Select, Static


class FormField(Horizontal, can_focus=True):
    """A form row whose text editor receives focus only on explicit activation."""

    BINDINGS = [
        Binding("enter", "activate", "Edit", show=False, priority=True),
        Binding("escape", "leave", "Finish editing", show=False),
    ]

    def __init__(self, label: str, editor: Input) -> None:
        editor.can_focus = False
        super().__init__(Label(label), editor, classes="field")
        self.editor = editor

    def action_activate(self) -> None:
        if self.has_focus:
            self.editor.can_focus = True
            self.screen.set_focus(self.editor)
        else:
            self.action_leave()
            if self.editor.id == "endpoint":
                self.screen.query_one("#discover", Button).press()

    def action_leave(self) -> None:
        self.screen.set_focus(self)

    def on_descendant_blur(self, event: events.DescendantBlur) -> None:
        if event.widget is self.editor and not self.editor.has_focus:
            self.editor.can_focus = False


class ConnectionForm(Vertical):
    """Navigate visible controls in form order, including expanded settings."""

    BINDINGS = [
        Binding("j,down", "step(1)", "Next", show=False, priority=True),
        Binding("k,up", "step(-1)", "Previous", show=False, priority=True),
        Binding("tab", "step(1, True)", "Next", show=False, priority=True),
        Binding("shift+tab", "step(-1, True)", "Previous", show=False, priority=True),
        Binding("l,right", "advanced(True)", "Expand", show=False),
        Binding("h,left", "advanced(False)", "Collapse", show=False),
    ]
    CONTROLS = "FormField, Button, Select, CollapsibleTitle"
    NAV_HINT = "j/k move · Enter edit/select · h/l close/open"

    def on_descendant_focus(self, event: events.DescendantFocus) -> None:
        hint = self.NAV_HINT
        if isinstance(event.widget, Input):
            hint = "Editing · Esc finish · Tab next field"
        elif isinstance(event.widget, OptionList):
            hint = "j/k choose · Enter select · Esc close"
        self.screen.query_one("#login-keys", Static).update(hint)

    def check_action(self, action: str, parameters: tuple[object, ...]) -> bool | None:
        if action == "step" and len(parameters) == 1:
            return not isinstance(self.screen.focused, (Input, OptionList))
        return super().check_action(action, parameters)

    def action_step(self, direction: int, leave: bool = False) -> None:
        focused = self.screen.focused
        if leave and isinstance(focused, Input) and isinstance(focused.parent, FormField):
            self.screen.set_focus(focused.parent)
        elif leave and isinstance(focused, OptionList) and isinstance(focused.parent, Select):
            focused.parent.expanded = False
            self.screen.set_focus(focused.parent)
        if direction > 0:
            self.screen.focus_next(self.CONTROLS)
        else:
            self.screen.focus_previous(self.CONTROLS)

    def action_advanced(self, expand: bool) -> None:
        focused = self.screen.focused
        if focused is not None and isinstance(focused.parent, Collapsible):
            focused.parent.collapsed = not expand


class PasswordInput(Input):
    """Keep password values out of clipboard actions and change notifications."""

    def __init__(self) -> None:
        super().__init__(password=True, id="password")
        self.disable_messages(Input.Changed, Input.Submitted)
        if hasattr(Input, "Blurred"):
            self.disable_messages(Input.Blurred)

    def action_copy(self) -> None:
        """Keep the password in the form."""

    def action_cut(self) -> None:
        """Keep the password in the form."""


class ChoiceSelect(Select[int]):
    """Navigate the discovered channels and identity choices with Vim keys."""

    BINDINGS = [
        Binding("l", "show_overlay", "Open", show=False, priority=True),
        Binding("h", "close_menu", "Close", show=False, priority=True),
        Binding("j", "move_choice(1)", "Down", show=False, priority=True),
        Binding("k", "move_choice(-1)", "Up", show=False, priority=True),
    ]

    def __init__(self, placeholder: str, *, id: str) -> None:
        options = [(placeholder, -1)]
        # Newer Textual releases capture printable keys for type-to-search.
        if "type_to_search" in signature(Select).parameters:
            super().__init__(options, allow_blank=False, type_to_search=False, id=id)
        else:
            super().__init__(options, allow_blank=False, id=id)

    def check_action(self, action: str, parameters: tuple[object, ...]) -> bool | None:
        if action in {"move_choice", "close_menu"}:
            return self.expanded
        return super().check_action(action, parameters)

    def action_move_choice(self, direction: int) -> None:
        if direction > 0:
            self.query_one(OptionList).action_cursor_down()
        else:
            self.query_one(OptionList).action_cursor_up()

    def action_close_menu(self) -> None:
        self.expanded = False
        self.focus()
