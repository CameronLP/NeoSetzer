#!/usr/bin/env python3
# Copyright (C) 2026-present Sam-Fic
# SPDX-License-Identifier: GPL-3.0-or-later

'''The to-dos in the sidebar are marked next to their lines.'''

import os
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..'))

import gi
gi.require_version('Gdk', '4.0')
gi.require_version('Gtk', '4.0')
gi.require_version('GtkSource', '5')
from gi.repository import GtkSource

from setzer.document.gutter.gutter import Gutter


class TodoMarksTest(unittest.TestCase):

    def setUp(self):
        self.buffer = GtkSource.Buffer()
        self.gutter = SimpleNamespace(
            source_buffer=self.buffer, todo_lines=set(),
            document=SimpleNamespace(
                parser=SimpleNamespace(symbols={'todos_with_offset': []}),
                add_change_code=Mock()),
            _schedule_refresh=Mock())
        self.gutter._update_todo_lines = (
            lambda: Gutter._update_todo_lines(self.gutter))

    def parse(self, text):
        self.buffer.set_text(text)
        todos = [['text', offset] for offset in range(len(text))
                 if text.startswith('\\todo', offset)]
        self.gutter.document.parser.symbols['todos_with_offset'] = todos
        Gutter.on_finished_parsing(self.gutter, self.gutter.document.parser)

    def test_lines_count_from_one(self):
        self.parse('\\todo{a}\næøå 😀\ntext \\todo{b} \\todo{c}\n')
        self.assertEqual(self.gutter.todo_lines, {1, 3})

    def test_marks_follow_the_text(self):
        self.parse('one\n\\todo{a}')
        self.parse('one\n\n\\todo{a}')
        self.assertEqual(self.gutter.todo_lines, {3})
        self.parse('one')
        self.assertEqual(self.gutter.todo_lines, set())

    def test_only_a_change_is_announced(self):
        self.parse('\\todo{a}')
        self.parse('\\todo{a} more')
        self.gutter.document.add_change_code.assert_called_once_with(
            'todo_marks_changed')
        self.gutter._schedule_refresh.assert_called_once_with()


if __name__ == '__main__':
    unittest.main()
