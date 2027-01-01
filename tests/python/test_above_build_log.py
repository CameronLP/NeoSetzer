#!/usr/bin/env python3
# Copyright (C) 2026-present Sam-Fic
# SPDX-License-Identifier: GPL-3.0-or-later
"""The build log pushes the text up instead of hiding it."""

import unittest

import gi
gi.require_version('Gtk', '4.0')
gi.require_version('Adw', '1')
from gi.repository import Adw, Gdk, GLib, Gtk

from setzer.workspace.build_log.above_build_log import (
    AboveBuildLog, keep_cursor_in_view)

# Gtk.init_check() can be true without a display, for example in CI.
HAS_DISPLAY = Gtk.init_check() and Gdk.Display.get_default() is not None


@unittest.skipUnless(HAS_DISPLAY, 'needs a display')
class AboveBuildLogTest(unittest.TestCase):

    def setUp(self):
        Adw.init()
        self.sheet = Adw.BottomSheet(
            modal=False, full_width=True, show_drag_handle=False)
        self.child = Gtk.Box()
        self.child.set_size_request(50, 100)
        self.content = AboveBuildLog(self.sheet, self.child)
        self.differences = []
        self.content.on_inset_changed = self.differences.append
        self.sheet.set_content(self.content)
        self.log = Gtk.Box()
        self.log.set_size_request(-1, 200)
        self.sheet.set_sheet(self.log)
        bar = Gtk.Box()
        bar.set_size_request(-1, 40)
        self.sheet.set_bottom_bar(bar)
        self.sheet.set_reveal_bottom_bar(False)
        self.window = Gtk.Window(default_width=400, default_height=600)
        self.window.set_child(self.sheet)
        self.window.present()
        self.addCleanup(self.window.destroy)
        self.settle()

    def settle(self):
        loop = GLib.MainLoop()
        GLib.timeout_add(500, loop.quit)
        loop.run()
        # Displays without a viewer (broadway) never draw a new frame.
        self.sheet.allocate(
            self.sheet.get_width(), self.sheet.get_height(), -1, None)

    def hidden(self):
        return self.sheet.get_height() - self.child.get_height()

    def test_content_ends_where_the_log_begins(self):
        self.assertEqual(self.hidden(), 0)
        self.sheet.set_open(True)
        self.settle()
        self.assertEqual(self.hidden(), self.sheet.get_sheet_height())
        self.assertGreaterEqual(self.hidden(), 200)
        self.sheet.set_open(False)
        self.sheet.set_reveal_bottom_bar(True)
        self.settle()
        self.assertEqual(self.hidden(), self.sheet.get_bottom_bar_height())
        self.sheet.set_reveal_bottom_bar(False)
        self.settle()
        self.assertEqual(self.hidden(), 0)

    def test_hidden_height(self):
        self.assertEqual(self.content.get_hidden_height(), 0)
        self.sheet.set_open(True)
        self.settle()
        self.assertEqual(self.content.get_hidden_height(), self.hidden())

    def test_callback_gets_every_change(self):
        self.sheet.set_open(True)
        self.settle()
        self.assertTrue(all(change > 0 for change in self.differences))
        self.assertEqual(sum(self.differences), self.content.inset)
        self.sheet.set_open(False)
        self.settle()
        self.assertEqual(sum(self.differences), 0)

    def test_window_can_still_become_as_small(self):
        smallest = self.content.measure(Gtk.Orientation.VERTICAL, -1)[0]
        self.sheet.set_open(True)
        self.settle()
        self.assertEqual(
            self.content.measure(Gtk.Orientation.VERTICAL, -1)[0], smallest)
        # The text keeps its smallest height; the log covers the rest.
        self.log.set_size_request(-1, 580)
        self.settle()
        self.assertGreaterEqual(self.child.get_height(), 100)

    def cursor_is_in_view_after_opening(self, line):
        text_view = Gtk.TextView()
        text_buffer = text_view.get_buffer()
        text_buffer.set_text('\n'.join(['text'] * 60))
        scrolled = Gtk.ScrolledWindow(child=text_view, vexpand=True)
        self.child.append(scrolled)
        self.content.on_inset_changed = (
            lambda difference: keep_cursor_in_view(text_view, difference))
        self.settle()
        text_buffer.place_cursor(text_buffer.get_iter_at_line(line)[1])
        adjustment = text_view.get_vadjustment()
        adjustment.set_value(adjustment.get_upper())
        self.settle()
        self.sheet.set_open(True)
        self.settle()
        cursor = text_view.get_iter_location(
            text_buffer.get_iter_at_mark(text_buffer.get_insert()))
        visible = text_view.get_visible_rect()
        return (visible.y <= cursor.y
                and cursor.y + cursor.height <= visible.y + visible.height)

    def test_cursor_stays_in_view(self):
        self.assertTrue(self.cursor_is_in_view_after_opening(50))

    def test_cursor_on_the_last_line_stays_in_view(self):
        self.assertTrue(self.cursor_is_in_view_after_opening(59))


if __name__ == '__main__':
    unittest.main()
