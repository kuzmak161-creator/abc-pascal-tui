"""Редактор кода: TextArea + автодополнение + автозакрытие скобок + автоотступы."""
from __future__ import annotations

import time

from rich.text import Text
from textual import events
from textual.binding import Binding
from textual.widgets import OptionList, TextArea
from textual.widgets.option_list import Option

from .completions import (
    KIND_MARK,
    Completion,
    CompletionEngine,
    current_prefix,
    expand_snippet,
    leading_indent,
    opens_block,
    scan_context,
)
from .highlight import to_byte_offsets, tokenize

PASTE_GAP = 0.02
PASTE_HOLD = 0.3

PAIRS = {"(": ")", "[": "]", "{": "}", "'": "'"}
CLOSERS = {")", "]", "}", "'"}
_SAFE_NEXT = set(")]};,")


class CompletionPopup(OptionList):
    DEFAULT_CSS = """
    CompletionPopup {
        display: none;
        width: 100%;
        height: auto;
        max-height: 8;
        background: $panel;
        border: round $primary;
        padding: 0 1;
    }
    """
    can_focus = False


class CodeEditor(TextArea):
    BINDINGS = [
        Binding("ctrl+space,ctrl+@,f3", "complete", "Complete", show=False),
    ]

    def __init__(self, text: str, engine: CompletionEngine, settings: dict, **kwargs):
        # Атрибуты для подсветки должны быть созданы ДО super().__init__,
        # так как Textual вызывает _build_highlight_map() внутри него.
        self._s: dict = dict(settings)
        self._hl_sets = engine.word_sets()
        self._hl_broken = False
        self._diagnostics: list = []

        super().__init__(
            text,
            language=None,
            soft_wrap=bool(settings.get("soft_wrap", False)),
            show_line_numbers=bool(settings.get("show_line_numbers", True)),
            tab_behavior="indent" if settings.get("tab_inserts_indent", True) else "focus",
            **kwargs,
        )
        
        self.engine = engine
        self._popup: CompletionPopup | None = None
        self._items: list[Completion] = []
        self._refresh_pending = False
        self._skip_next = False
        self._force = False
        self._last_key_time = 0.0
        self._paste_until = 0.0
        self._broken = False
        self.indent_width = int(settings.get("tab_width", 2))

    def attach_popup(self, popup: CompletionPopup) -> None:
        self._popup = popup

    @property
    def unit(self) -> str:
        return " " * int(self._s.get("tab_width", 2))

    # ------------------------------------------------------
    # Диагностика (ошибки компиляции)
    # ------------------------------------------------------
    def set_diagnostics(self, diags: list) -> None:
        """Устанавливает список ошибок компиляции и перерисовывает."""
        self._diagnostics = list(diags)
        self._rehighlight()

    def clear_diagnostics(self) -> None:
        """Сбрасывает ошибки (например, при правке кода)."""
        if self._diagnostics:
            self._diagnostics = []
            self._rehighlight()

    def goto_line(self, line: int, col: int = 1) -> None:
        """Перемещает курсор на указанную строку (1-based) и колонку."""
        if line < 1:
            return
        row = min(line - 1, self.document.line_count - 1)
        text_line = self.document.get_line(row)
        col_idx = max(0, min(col - 1, len(text_line)))
        self.move_cursor((row, col_idx))
        try:
            self.scroll_cursor_visible()
        except Exception:
            pass
        self.focus()

    def apply_settings(self, settings: dict, editor_theme: str = "css") -> None:
        self._s = dict(settings)
        self.show_line_numbers = bool(settings.get("show_line_numbers", True))
        self.soft_wrap = bool(settings.get("soft_wrap", False))
        self.tab_behavior = "indent" if settings.get("tab_inserts_indent", True) else "focus"
        self.indent_width = int(settings.get("tab_width", 2))
        
        editor_theme = self._with_pascal_styles(editor_theme)

        try:
            self.theme = editor_theme
        except Exception:
            pass
            
        if not settings.get("autocomplete", True):
            self.hide_popup()
        self._rehighlight()

    def _with_pascal_styles(self, name: str) -> str:
        """Копия встроенной темы редактора с нашими стилями (в первую очередь "error").

        В готовых темах (vscode_dark, monokai, ...) стиля "error" может не быть — тогда
        подсвеченная ошибка остаётся невидимой. Возвращает имя зарегистрированной копии
        или исходное имя, если сделать копию не удалось.
        """
        try:
            from dataclasses import replace

            from rich.style import Style
            from textual.widgets.text_area import TextAreaTheme

            base = TextAreaTheme.get_builtin_theme(name)
            if base is None:  # своя/неизвестная тема — не трогаем
                return name
            styles = dict(base.syntax_styles)
            extra = {
                "keyword": Style(color="#b05ac8", bold=True),
                "type": Style(color="#2f9e9e"),
                "string": Style(color="#5a9e3c"),
                "comment": Style(color="#7a8a99", italic=True),
                "number": Style(color="#c27c2c"),
                "function.call": Style(color="#3a8fd8"),
                "boolean": Style(color="#c27c2c", bold=True),
                "error": Style(color="#ff5555", bold=True, underline=True),
            }
            for key, style in extra.items():
                styles.setdefault(key, style)
            new_name = f"{name}-pascal"
            self.register_theme(replace(base, name=new_name, syntax_styles=styles))
            return new_name
        except Exception:
            return name

    def _build_highlight_map(self) -> None:
        """Заполняем штатный _highlights Textual нашими спанами."""
        settings = getattr(self, "_s", {})
        hl_broken = getattr(self, "_hl_broken", False)
        
        if not settings.get("syntax_highlight", True) or hl_broken:
            try:
                self._highlights.clear()
            except Exception:
                pass
            return
            
        try:
            self._highlights.clear()
            hl_sets = getattr(self, "_hl_sets", None)
            if hl_sets is None:
                return
                
            lines = self.text.split("\n")
            spans_per_line = tokenize(lines, hl_sets)
            
            # Строим карту подсветки, но НЕ добавляем пересекающиеся спаны
            for row, spans in enumerate(spans_per_line):
                if spans:
                    self._highlights[row] = list(to_byte_offsets(lines[row], spans))

            # Ошибки: заменяем обычный спан на "error" ТОЛЬКО на участке ошибки,
            # не пересекаясь с остальными (Textual 8.2.8 не умеет накладывать).
            for d in getattr(self, "_diagnostics", []):
                if d.line is None or d.line < 1 or d.line > len(lines):
                    continue
                row = d.line - 1
                line = lines[row]
                if not line:
                    continue
                
                # Определяем участок ошибки
                if d.col is not None and 0 < d.col <= len(line):
                    start = d.col - 1
                else:
                    start = 0
                end = len(line)
                
                if start >= end:
                    continue
                
                # Превращаем в байты
                byte_start, byte_end, _ = to_byte_offsets(line, [(start, end, "")])[0]
                
                # Заменяем обычные спаны: на участке ошибки ставим "error",
                # остальные оставляем как есть.
                old_spans = self._highlights.get(row, [])
                new_spans: list[tuple[int, int, str]] = []
                inserted = False
                for s, e, kind in old_spans:
                    if e <= byte_start or s >= byte_end:
                        # спан вне ошибки — оставляем как есть
                        new_spans.append((s, e, kind))
                    else:
                        # спан пересекается с ошибкой — режем
                        if s < byte_start:
                            new_spans.append((s, byte_start, kind))
                        if not inserted:
                            new_spans.append((byte_start, byte_end, "error"))
                            inserted = True
                        if e > byte_end:
                            new_spans.append((byte_end, e, kind))
                if not inserted:
                    new_spans.append((byte_start, byte_end, "error"))
                
                new_spans.sort(key=lambda x: x[0])
                self._highlights[row] = new_spans
        except Exception:
            self._hl_broken = True

    def _clear_render_caches(self) -> None:
        for value in list(vars(self).values()):
            if type(value).__name__ in ("LRUCache", "FIFOCache"):
                try:
                    value.clear()
                except Exception:
                    pass

    def _repaint(self) -> None:
        self._clear_render_caches()
        self.refresh()

    def _rehighlight(self) -> None:
        try:
            self._build_highlight_map()
            self._clear_render_caches()
            self.refresh()
            self.call_after_refresh(self._repaint)
        except Exception:
            pass

    def on_text_area_changed(self, event: TextArea.Changed) -> None:
        self._rehighlight()
        self._schedule_refresh()
        self.clear_diagnostics()

    def _popup_open(self) -> bool:
        return bool(self._popup is not None and self._popup.display)

    def hide_popup(self) -> None:
        if self._popup is not None and self._popup.display:
            self._popup.display = False
        self._items = []

    @staticmethod
    def _render_item(c: Completion) -> Text:
        text = Text()
        text.append(f"{KIND_MARK.get(c.kind, '?')} ", style="dim")
        text.append(c.label)
        if c.detail:
            text.append("  " + c.detail, style="dim italic")
        return text

    def _fit_popup(self, rows: int) -> None:
        if self._popup is not None:
            limit = int(self._s.get("autocomplete_max_items", 8))
            self._popup.styles.max_height = min(rows, limit) + 2

    def _schedule_refresh(self, force: bool = False) -> None:
        self._force = self._force or force
        if self._refresh_pending:
            return
        self._refresh_pending = True
        self.call_after_refresh(self._do_refresh)

    def _do_refresh(self) -> None:
        self._refresh_pending = False
        force, self._force = self._force, False
        if self._broken:
            return
        try:
            self._refresh_inner(force)
        except Exception:
            self._broken = True
            try:
                self.hide_popup()
            except Exception:
                pass

    def _pasting(self) -> bool:
        return time.monotonic() < self._paste_until

    def _refresh_inner(self, force: bool) -> None:
        if self._pasting():
            self.hide_popup()
            return
        if self._skip_next:
            self._skip_next = False
            self.hide_popup()
            return
        s = self._s
        popup = self._popup
        if popup is None or not s.get("autocomplete", True) or self.read_only:
            return
        if not self.has_focus or not self.selection.is_empty:
            self.hide_popup()
            return
        row, col = self.cursor_location
        line = self.document.get_line(row)
        start, prefix = current_prefix(line, col)
        min_chars = 1 if force else int(s.get("autocomplete_min_chars", 2))
        if len(prefix) < min_chars or scan_context(line[:start]) != "code":
            self.hide_popup()
            return
        items = self.engine.suggest(
            prefix,
            self.text if s.get("autocomplete_buffer", True) else "",
            max_items=int(s.get("autocomplete_max_items", 8)),
            use_buffer=bool(s.get("autocomplete_buffer", True)),
            use_snippets=bool(s.get("autocomplete_snippets", True)),
        )
        if not items:
            self.hide_popup()
            return
        self._items = items
        popup.clear_options()
        popup.add_options([Option(self._render_item(c)) for c in items])
        popup.highlighted = 0
        self._fit_popup(len(items))
        popup.display = True

    def action_complete(self) -> None:
        self._schedule_refresh(force=True)

    def on_text_area_selection_changed(self, event: TextArea.SelectionChanged) -> None:
        self._schedule_refresh()

    def on_blur(self, event: events.Blur) -> None:
        self.set_timer(0.4, self._hide_if_unfocused)

    def _hide_if_unfocused(self) -> None:
        if not self.has_focus:
            self.hide_popup()

    def accept_completion(self, index: int | None) -> None:
        if index is None or not (0 <= index < len(self._items)):
            self.hide_popup()
            return
        item = self._items[index]
        row, col = self.cursor_location
        line = self.document.get_line(row)
        start, _prefix = current_prefix(line, col)
        text, rel_row, rel_col = expand_snippet(item.insert, leading_indent(line), self.unit)
        self._skip_next = True
        self.hide_popup()
        self.replace(text, (row, start), (row, col))
        if rel_row == 0:
            self.move_cursor((row, start + rel_col))
        else:
            self.move_cursor((row + rel_row, rel_col))
        self.focus()

    async def _on_key(self, event: events.Key) -> None:
        key = event.key
        now = time.monotonic()
        if now - self._last_key_time < PASTE_GAP:
            self._paste_until = now + PASTE_HOLD
        self._last_key_time = now
        if now < self._paste_until:
            self.hide_popup()
            return

        if self._popup_open() and self._popup is not None:
            if key == "down":
                self._popup.action_cursor_down()
                self._consume(event)
                return
            if key == "up":
                self._popup.action_cursor_up()
                self._consume(event)
                return
            if key == "tab" or (key == "enter" and self._s.get("autocomplete_accept_enter", False)):
                self.accept_completion(self._popup.highlighted)
                self._consume(event)
                return
            if key == "escape":
                self.hide_popup()
                self._consume(event)
                return

        if self.read_only or not self.selection.is_empty:
            return

        if key == "enter" and self._s.get("auto_indent", True):
            if self._smart_enter():
                self._consume(event)
            return

        if not self._s.get("auto_close_brackets", True):
            return
        if key == "backspace":
            if self._smart_backspace():
                self._consume(event)
            return
        ch = event.character
        if ch and len(ch) == 1 and self._handle_pair(ch):
            self._consume(event)

    @staticmethod
    def _consume(event: events.Key) -> None:
        event.stop()
        event.prevent_default()

    def _smart_enter(self) -> bool:
        row, col = self.cursor_location
        line = self.document.get_line(row)
        before, after = line[:col], line[col:]
        indent = leading_indent(before)
        extra = self.unit if opens_block(before) else ""
        skip = len(after) - len(after.lstrip(" \t"))
        self.replace("\n" + indent + extra, (row, col), (row, col + skip))
        self.move_cursor((row + 1, len(indent) + len(extra)))
        return True

    def _smart_backspace(self) -> bool:
        row, col = self.cursor_location
        if col == 0:
            return False
        line = self.document.get_line(row)
        prev = line[col - 1]
        nxt = line[col] if col < len(line) else ""
        if nxt and PAIRS.get(prev) == nxt:
            self.delete((row, col - 1), (row, col + 1))
            self.move_cursor((row, col - 1))
            return True
        return False

    def _handle_pair(self, ch: str) -> bool:
        row, col = self.cursor_location
        line = self.document.get_line(row)
        prev = line[col - 1] if col > 0 else ""
        nxt = line[col] if col < len(line) else ""
        ctx = scan_context(line[:col])

        if ctx == "comment":
            return False

        if ch in CLOSERS and nxt == ch:
            if ch != "'" or ctx == "string":
                self.move_cursor((row, col + 1))
                return True

        if ch == "'":
            if ctx == "string":
                return False
            if prev and (prev.isalnum() or prev == "_"):
                return False
        elif ch not in PAIRS:
            return False
        elif ctx != "code":
            return False

        if nxt and not nxt.isspace() and nxt not in _SAFE_NEXT:
            return False

        self.insert(ch + PAIRS[ch], (row, col))
        self.move_cursor((row, col + 1))
        return True


def make_editor(text: str, engine: CompletionEngine, settings: dict, **kwargs) -> CodeEditor:
    return CodeEditor(text, engine, settings, **kwargs)