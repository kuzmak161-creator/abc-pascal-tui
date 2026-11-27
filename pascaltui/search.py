"""Поиск по тексту (чистая логика, без UI). Регистр не учитывается, как и в Pascal."""
from __future__ import annotations


def _fold(line: str) -> str:
    low = line.lower()
    return low if len(low) == len(line) else line  # редкие символы меняют длину при lower() — не рискуем


def find(lines: list[str], query: str, row: int, col: int, forward: bool = True,
         wrap: bool = True) -> tuple[int, int, int] | None:
    """Ищет query от позиции (row, col) вперёд или назад. -> (строка, начало, конец) или None.

    Вперёд ищет совпадения, начинающиеся не раньше col; назад — начинающиеся строго раньше col.
    После конца (начала) текста продолжает с другого края, если wrap.
    """
    if not query or not lines:
        return None
    q = query.lower()
    n = len(lines)
    row = max(0, min(row, n - 1))
    low = [_fold(line) for line in lines]
    qlen = len(q)

    if forward:
        order = [(row, col)] + [(r, 0) for r in range(row + 1, n)]
        if wrap:
            order += [(r, 0) for r in range(0, row)] + [(row, 0)]
        for r, start in order:
            idx = low[r].find(q, max(0, start))
            if idx >= 0:
                return r, idx, idx + qlen
        return None

    order = [(row, col + qlen - 1)] + [(r, None) for r in range(row - 1, -1, -1)]
    if wrap:
        order += [(r, None) for r in range(n - 1, row, -1)] + [(row, None)]
    for r, end in order:
        idx = low[r].rfind(q, 0, end) if end is not None else low[r].rfind(q)
        if idx >= 0:
            return r, idx, idx + qlen
    return None


def count_matches(lines: list[str], query: str) -> int:
    """Сколько всего совпадений (непересекающихся) в тексте."""
    if not query:
        return 0
    q = query.lower()
    return sum(_fold(line).count(q) for line in lines)


def match_index(lines: list[str], query: str, row: int, col: int) -> int:
    """Номер совпадения, которое начинается в (row, col): 1, 2, 3, ..."""
    if not query:
        return 0
    q = query.lower()
    total = sum(_fold(lines[r]).count(q) for r in range(min(row, len(lines))))
    if row < len(lines):
        total += _fold(lines[row])[:col].count(q)
    return total + 1


def find_all(lines: list[str], query: str, limit: int = 2000) -> list[tuple[int, int, int]]:
    """Все совпадения (строка, начало, конец), непересекающиеся, по порядку. Не больше limit."""
    if not query:
        return []
    q = query.lower()
    qlen = len(q)
    result: list[tuple[int, int, int]] = []
    for row, line in enumerate(lines):
        low = _fold(line)
        idx = low.find(q)
        while idx >= 0:
            result.append((row, idx, idx + qlen))
            if len(result) >= limit:
                return result
            idx = low.find(q, idx + qlen)
    return result
