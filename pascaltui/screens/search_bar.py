"""Панель поиска (Ctrl+F): строка ввода, найти дальше / назад, счётчик совпадений."""
from __future__ import annotations

from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal
from textual.widgets import Button, Input, Label

from ..i18n import tr
from ..search import count_matches, find, find_all, match_index


class SearchBar(Horizontal):
    """Скрыта по умолчанию. Работает с редактором активной вкладки (его отдаёт get_editor)."""

    DEFAULT_CSS = """
    SearchBar {
        display: none;
        height: 3;
        background: $panel;
    }
    SearchBar Input {
        width: 1fr;
    }
    SearchBar #search_status {
        width: auto;
        min-width: 8;
        height: 3;
        content-align: center middle;
        padding: 0 1;
    }
    SearchBar Button {
        min-width: 5;
        width: 5;
    }
    """

    BINDINGS = [
        Binding("escape", "close_search", "Close", show=False),
        Binding("down", "next", "Next", show=False),
        Binding("up", "prev", "Prev", show=False),
    ]

    def __init__(self, get_editor, get_lang, **kwargs):
        super().__init__(**kwargs)
        self._get_editor = get_editor
        self._get_lang = get_lang

    def compose(self) -> ComposeResult:
        yield Input(id="search_query")
        yield Label("", id="search_status", markup=False)
        yield Button("▲", id="search_prev")
        yield Button("▼", id="search_next")
        yield Button("✖", id="search_close", variant="error")

    # ------------------------------------------------------
    def open(self) -> None:
        field = self.query_one("#search_query", Input)
        field.placeholder = tr(self._get_lang(), "search_ph")
        editor = self._get_editor()
        if editor is not None:
            selected = editor.selected_text
            if selected and "\n" not in selected:
                field.value = selected  # выделенное слово — сразу в поиск
        self.display = True
        field.focus()
        try:
            field.select_all()
        except Exception:  # noqa: BLE001 — в старых версиях метода нет
            pass
        self._run(forward=True, from_start=True)

    def action_close_search(self) -> None:
        self.display = False
        self._status("")
        editor = self._get_editor()
        if editor is not None:
            editor.clear_search_matches()
            editor.focus()

    def action_next(self) -> None:
        self._run(forward=True)

    def action_prev(self) -> None:
        self._run(forward=False)

    # ------------------------------------------------------
    def _status(self, text: str) -> None:
        self.query_one("#search_status", Label).update(text)

    def _run(self, forward: bool = True, from_start: bool = False) -> None:
        editor = self._get_editor()
        query = self.query_one("#search_query", Input).value
        if editor is None or not query:
            self._status("")
            if editor is not None:
                editor.clear_search_matches()
            return
        doc = editor.document
        lines = [doc.get_line(i) for i in range(doc.line_count)]
        sel = editor.selection
        first, last = sorted([tuple(sel.start), tuple(sel.end)])
        if forward:
            row, col = first if from_start else last
        else:
            row, col = first
        found = find(lines, query, row, col, forward)
        if found is None:
            self._status(tr(self._get_lang(), "search_none"))
            editor.clear_search_matches()
            return
        r, c1, c2 = found
        editor.move_cursor((r, c1))
        editor.move_cursor((r, c2), select=True)  # выделяем найденное
        try:
            editor.scroll_cursor_visible()
        except Exception:  # noqa: BLE001
            pass
        editor.set_search_matches(find_all(lines, query), found)  # все совпадения светятся, текущее ярче
        total = count_matches(lines, query)
        self._status(tr(self._get_lang(), "search_count", i=match_index(lines, query, r, c1), n=total))

    # ------------------------------------------------------
    def on_input_changed(self, event: Input.Changed) -> None:
        if event.input.id == "search_query":
            self._run(forward=True, from_start=True)  # поиск «по мере набора»: остаёмся на текущем совпадении

    def on_input_submitted(self, event: Input.Submitted) -> None:
        if event.input.id == "search_query":
            self._run(forward=True)  # Enter = дальше

    def on_button_pressed(self, event: Button.Pressed) -> None:
        bid = event.button.id
        if bid == "search_next":
            self._run(forward=True)
        elif bid == "search_prev":
            self._run(forward=False)
        elif bid == "search_close":
            self.action_close_search()
        event.stop()
