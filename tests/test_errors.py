"""Тесты разбора вывода компилятора. Запуск: python3 tests/test_errors.py"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from pascaltui.errors import parse_output  # noqa: E402


class ParseOutputTests(unittest.TestCase):
    def one(self, text):
        diags = parse_output(text)
        self.assertEqual(len(diags), 1, text)
        return diags[0]

    def test_bracket_format(self):
        d = self.one("[1][5,12] prog.pas: Error: Unexpected symbol")
        self.assertEqual((d.file, d.line, d.col, d.severity), ("prog.pas", 5, 12, "error"))

    def test_bracket_format_without_position(self):
        d = self.one("[2] prog.pas: Error: Something global")
        self.assertEqual((d.line, d.col), (None, None))

    def test_paren_formats(self):
        d = self.one("C:\\x\\prog.pas(5,12) : Error : Unknown identifier 'x'")
        self.assertEqual((d.line, d.col, d.message), (5, 12, "Unknown identifier 'x'"))
        d = self.one("/home/u/prog.pas(9): Warning: unused variable")
        self.assertEqual((d.line, d.col, d.severity), (9, None, "warning"))

    def test_russian_severity(self):
        d = self.one("prog.pas(7,3): Ошибка: Неизвестное имя 'y'")
        self.assertEqual((d.line, d.severity), (7, "error"))
        d = self.one("prog.pas(7,3): Предупреждение: что-то")
        self.assertEqual(d.severity, "warning")

    def test_error_with_line_at_the_end(self):
        d = self.one("Error: Unknown identifier at line 14")
        self.assertEqual((d.line, d.col), (14, None))
        d = self.one("Error: ';' expected (line 14, column 3)")
        self.assertEqual((d.line, d.col), (14, 3))

    def test_noise_is_ignored_and_many_lines(self):
        text = "Compiling...\n\n[1][3,1] a.pas: Error: x\nDone\n[2][8,4] a.pas: Warning: y\n"
        diags = parse_output(text)
        self.assertEqual([(d.line, d.severity) for d in diags], [(3, "error"), (8, "warning")])


if __name__ == "__main__":
    unittest.main(verbosity=1)
