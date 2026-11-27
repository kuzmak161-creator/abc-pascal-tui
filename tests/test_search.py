"""Тесты поиска по тексту. Запуск: python3 tests/test_search.py"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from pascaltui.search import count_matches, find, find_all, match_index  # noqa: E402

LINES = ["program Test;", "var tmp, TEMP: integer;", "begin", "  tmp := 1; // tmp", "end."]


class FindTests(unittest.TestCase):
    def test_forward_same_line_then_next_lines(self):
        self.assertEqual(find(LINES, "tmp", 0, 0), (1, 4, 7))
        self.assertEqual(find(LINES, "tmp", 1, 7), (3, 2, 5))   # вперёд от конца предыдущего
        self.assertEqual(find(LINES, "tmp", 3, 5), (3, 15, 18))

    def test_case_insensitive(self):
        self.assertEqual(find(LINES, "temp", 0, 0), (1, 9, 13))
        self.assertEqual(find(LINES, "BEGIN", 0, 0), (2, 0, 5))

    def test_wrap_forward_and_backward(self):
        self.assertEqual(find(LINES, "tmp", 3, 18), (1, 4, 7))                 # конец -> начало
        self.assertEqual(find(LINES, "tmp", 1, 4, forward=False), (3, 15, 18))  # начало -> конец
        self.assertIsNone(find(LINES, "tmp", 3, 18, wrap=False))

    def test_backward_strictly_before(self):
        self.assertEqual(find(LINES, "tmp", 3, 15, forward=False), (3, 2, 5))
        self.assertEqual(find(LINES, "tmp", 3, 2, forward=False), (1, 4, 7))

    def test_single_match_finds_itself_after_wrap(self):
        self.assertEqual(find(LINES, "program", 0, 7), (0, 0, 7))
        self.assertEqual(find(LINES, "program", 0, 0, forward=False), (0, 0, 7))

    def test_not_found_and_empty(self):
        self.assertIsNone(find(LINES, "zzz", 0, 0))
        self.assertIsNone(find(LINES, "", 0, 0))
        self.assertIsNone(find([], "a", 0, 0))

    def test_cyrillic_and_out_of_range_row(self):
        lines = ["writeln('Привет');", "// привет мир"]
        self.assertEqual(find(lines, "ПРИВЕТ", 0, 0), (0, 9, 15))
        self.assertEqual(find(lines, "привет", 0, 15), (1, 3, 9))
        self.assertEqual(find(lines, "мир", 99, 0), (1, 10, 13))   # строка за пределами -> последняя

    def test_walk_visits_every_match_exactly_once(self):
        row, col, seen = 0, 0, []
        for _ in range(count_matches(LINES, "tmp")):
            r, c1, c2 = find(LINES, "tmp", row, col)
            seen.append((r, c1))
            row, col = r, c2
        self.assertEqual(seen, [(1, 4), (3, 2), (3, 15)])
        self.assertEqual(find(LINES, "tmp", row, col), (1, 4, 7))   # и снова с начала


class FindAllTests(unittest.TestCase):
    def test_all_matches_in_order(self):
        self.assertEqual(find_all(LINES, "tmp"), [(1, 4, 7), (3, 2, 5), (3, 15, 18)])

    def test_consistent_with_count(self):
        for q in ("tmp", "e", "TEMP", "zzz", " "):
            self.assertEqual(len(find_all(LINES, q)), count_matches(LINES, q), q)

    def test_non_overlapping_and_limit(self):
        self.assertEqual(find_all(["aaaa"], "aa"), [(0, 0, 2), (0, 2, 4)])
        self.assertEqual(len(find_all(["a" * 100], "a", limit=10)), 10)
        self.assertEqual(find_all(LINES, ""), [])


class CountTests(unittest.TestCase):
    def test_count(self):
        self.assertEqual(count_matches(LINES, "tmp"), 3)
        self.assertEqual(count_matches(LINES, "TMP"), 3)
        self.assertEqual(count_matches(LINES, ""), 0)

    def test_match_index(self):
        self.assertEqual(match_index(LINES, "tmp", 1, 4), 1)
        self.assertEqual(match_index(LINES, "tmp", 3, 2), 2)
        self.assertEqual(match_index(LINES, "tmp", 3, 15), 3)


if __name__ == "__main__":
    unittest.main(verbosity=1)
