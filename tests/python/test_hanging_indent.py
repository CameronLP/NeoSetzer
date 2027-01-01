#!/usr/bin/env python3
# Copyright (C) 2026-present Sam-Fic
# SPDX-License-Identifier: GPL-3.0-or-later
"""Further rows of a wrapped line start below its first character."""

from types import SimpleNamespace
import unittest

import gi
gi.require_version('Gtk', '4.0')
gi.require_version('GtkSource', '5')
from gi.repository import GLib, Gtk, GtkSource

from setzer.document.hanging_indent.hanging_indent import (
    HangingIndent, get_indent_size)

HAS_DISPLAY = Gtk.init_check()
LONG = 'words that go on until the line wraps ' * 8


class IndentSizeTest(unittest.TestCase):

    def test_size(self):
        for text, size in (
                ('', (0, 0)), ('a  b', (0, 0)), ('    x', (0, 4)),
                ('\tx', (1, 0)), ('  \tx', (1, 0)), ('     \t', (2, 0)),
                ('\t x', (1, 1)), ('   ', (0, 3))):
            self.assertEqual(get_indent_size(text, 4), size, repr(text))


@unittest.skipUnless(HAS_DISPLAY, 'needs a display')
class HangingIndentTest(unittest.TestCase):

    def setUp(self):
        self.buffer = GtkSource.Buffer()
        self.view = GtkSource.View(buffer=self.buffer, monospace=True)
        self.view.set_tab_width(4)
        self.view.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        self.window = Gtk.Window(default_width=600, default_height=400)
        self.window.set_child(Gtk.ScrolledWindow(child=self.view))
        self.window.present()
        self.addCleanup(self.window.destroy)
        self.pump()
        self.indent = HangingIndent(SimpleNamespace(
            source_view=self.view, source_buffer=self.buffer))
        self.addCleanup(self.indent.shutdown)

    def pump(self, milliseconds=100):
        loop = GLib.MainLoop()
        GLib.timeout_add(milliseconds, loop.quit)
        loop.run()

    def columns(self):
        result = []
        for line in range(self.buffer.get_line_count()):
            tags = [tag for tag in self.buffer.get_iter_at_line(line)[1].get_tags()
                    if tag in self.indent.size_by_tag]
            self.assertLessEqual(len(tags), 1)
            tab_stops, spaces = (
                self.indent.size_by_tag[tags[0]] if tags else (0, 0))
            result.append(tab_stops * self.view.get_tab_width() + spaces)
        return result

    def row_starts(self, line):
        '''x of the first two rows, without the white space of the first.'''
        self.pump()
        text_iter = self.buffer.get_iter_at_line(line)[1]
        row = text_iter.copy()
        while text_iter.get_char() in (' ', '\t'):
            text_iter.forward_char()
        self.assertTrue(self.view.forward_display_line(row))
        self.assertEqual(row.get_line(), line)
        return (self.view.get_iter_location(text_iter).x,
                self.view.get_iter_location(row).x)

    def insert(self, line, column, text):
        self.buffer.insert(
            self.buffer.get_iter_at_line_offset(line, column)[1], text)

    def delete(self, line, start, end):
        self.buffer.delete(
            self.buffer.get_iter_at_line_offset(line, start)[1],
            self.buffer.get_iter_at_line_offset(line, end)[1])

    def test_rows_line_up_with_spaces_and_tabs(self):
        self.buffer.set_text(LONG + '\n    ' + LONG + '\n\t\t' + LONG)
        self.assertEqual(self.columns(), [0, 4, 8])
        for line in range(3):
            first, second = self.row_starts(line)
            self.assertLessEqual(abs(first - second), 1)

    def test_follows_editing(self):
        self.buffer.set_text('one\n  two\n    three\n    ')
        self.assertEqual(self.columns(), [0, 2, 4, 4])
        self.insert(0, 0, '   ')
        self.insert(1, 0, '  ')
        self.assertEqual(self.columns(), [3, 4, 4, 4])
        self.delete(2, 0, 3)
        self.assertEqual(self.columns(), [3, 4, 1, 4])
        # New lines, and lines that are joined.
        self.insert(1, 6, '\n      more\n')
        self.assertEqual(self.columns(), [3, 4, 6, 0, 1, 4])
        self.buffer.delete(self.buffer.get_iter_at_line_offset(0, 1)[1],
                           self.buffer.get_iter_at_line_offset(2, 5)[1])
        self.assertEqual(self.columns(), [2, 0, 1, 4])

    def test_undo_and_the_saved_text_know_nothing_of_it(self):
        self.buffer.set_text('    item')
        self.buffer.set_modified(False)
        self.view.set_wrap_mode(Gtk.WrapMode.NONE)
        self.view.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        self.assertFalse(self.buffer.get_modified())
        self.delete(0, 0, 4)
        self.assertEqual(self.columns(), [0])
        self.buffer.undo()
        self.assertEqual(self.columns(), [4])
        self.assertEqual(
            self.buffer.get_text(*self.buffer.get_bounds(), True), '    item')

    def test_only_while_lines_are_wrapped(self):
        self.view.set_wrap_mode(Gtk.WrapMode.NONE)
        self.assertFalse(self.indent.is_active())
        self.buffer.set_text('    item')
        self.assertEqual(self.columns(), [0])
        self.view.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        self.assertEqual(self.columns(), [4])

    def test_tab_width(self):
        self.buffer.set_text('\t' + LONG)
        self.view.set_tab_width(8)
        self.assertEqual(self.columns(), [8])
        first, second = self.row_starts(0)
        self.assertLessEqual(abs(first - second), 1)

    def test_font_size(self):
        self.buffer.set_text('    ' + LONG)
        before = self.row_starts(0)[1]
        provider = Gtk.CssProvider()
        provider.load_from_string('textview { font-size: 30pt; }')
        self.view.get_style_context().add_provider(provider, 900)
        first, second = self.row_starts(0)
        self.assertGreater(second, before)
        self.assertLessEqual(abs(first - second), 1)

    def test_deep_indent_leaves_room_for_the_text(self):
        self.buffer.set_text(' ' * 60 + LONG)
        width = self.view.get_visible_rect().width
        self.assertLess(self.row_starts(0)[1], width / 2)


if __name__ == '__main__':
    unittest.main()
