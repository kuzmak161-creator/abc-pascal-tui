"""Разбор вывода компилятора PascalABC.NET: ошибки и предупреждения с номерами строк.

Форматы вывода зависят от версии компилятора, поэтому пробуем несколько шаблонов подряд
(первый подошедший побеждает). Новый формат добавляется одной строкой в _PATTERNS.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

_SEV = r"(?P<sev>error|warning|fatal|ошибка|предупреждение)"

_PATTERNS = [
    # [1][5,12] prog.pas: Error: сообщение   (первое число — номер, [строка,колонка] необязательно)
    re.compile(
        r"^\[(?P<idx>\d+)\](?:\[(?P<line>\d+),(?P<col>\d+)\])?\s+(?P<file>[^\s:]+)\s*:\s*"
        + _SEV + r"?\s*:?\s*(?P<msg>.+)$",
        re.IGNORECASE,
    ),
    # prog.pas(5,12) : Error : сообщение   |   C:\x\prog.pas(5): Ошибка: сообщение
    re.compile(
        r"^(?P<file>.+?)\((?P<line>\d+)(?:,\s*(?P<col>\d+))?\)\s*:?\s*" + _SEV + r"?\s*:?\s*(?P<msg>.+)$",
        re.IGNORECASE,
    ),
    # [5,12] prog.pas: сообщение
    re.compile(
        r"^\[(?P<line>\d+),\s*(?P<col>\d+)\]\s*(?P<file>[^:]*?)\s*:\s*" + _SEV + r"?\s*:?\s*(?P<msg>.+)$",
        re.IGNORECASE,
    ),
    # Error: сообщение (line 5, column 12)  |  Error: сообщение at line 5
    re.compile(
        r"^" + _SEV + r"\s*:\s*(?P<msg>.+?)\s*[(\[]?\s*(?:at\s+)?(?:line|строка)\s+(?P<line>\d+)"
        r"(?:\s*,?\s*(?:column|col|колонка)\s+(?P<col>\d+))?\s*[)\]]?\s*$",
        re.IGNORECASE,
    ),
]

_SEVERITY = {
    "error": "error", "fatal": "error", "ошибка": "error",
    "warning": "warning", "предупреждение": "warning",
}


@dataclass
class Diagnostic:
    """Одна ошибка/предупреждение компилятора."""
    file: str
    line: int | None
    col: int | None
    severity: str
    message: str


def parse_output(text: str) -> list[Diagnostic]:
    """Парсит вывод компилятора и возвращает список диагностик."""
    result: list[Diagnostic] = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        for pattern in _PATTERNS:
            m = pattern.match(line)
            if not m:
                continue
            g = m.groupdict()
            result.append(Diagnostic(
                file=(g.get("file") or "").strip(),
                line=int(g["line"]) if g.get("line") else None,
                col=int(g["col"]) if g.get("col") else None,
                severity=_SEVERITY.get((g.get("sev") or "error").lower(), "error"),
                message=(g.get("msg") or "").strip(),
            ))
            break
    return result
