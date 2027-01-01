#!/usr/bin/env python3
# Copyright (C) 2026-present Sam-Fic
# SPDX-License-Identifier: GPL-3.0-or-later

'''The active preview mode shows its name when there is room for it.'''

import builtins
import os
import sys
import time
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..'))
builtins._ = getattr(builtins, '_', lambda message: message)

import gi
gi.require_version('Gtk', '4.0')
gi.require_version('Adw', '1')
from gi.repository import Adw, Gdk, GLib, Gtk

gtk_ready = Gtk.init_check() and Gdk.Display.get_default() is not None

MODES = ('pdf', 'snippet', 'diff')


@unittest.skipUnless(gtk_ready, 'needs a display')
class PreviewTabNamesTest(unittest.TestCase):

    def setUp(self):
        Adw.init()
        from setzer.workspace.preview_panel.preview_panel_viewgtk import (
            PreviewPanelView)
        self.panel = PreviewPanelView()
        holder = Gtk.Fixed()
        holder.put(self.panel, 0, 0)
        window = Gtk.Window(child=holder)
        window.present()
        self.addCleanup(window.destroy)
        self.group = self.panel.mode_switch
        self.set_width(900)

    def set_width(self, width):
        self.panel.set_size_request(width, -1)
        context = GLib.MainContext.default()
        end = time.monotonic() + 3
        while self.panel.toolbar.get_width() != width:
            self.assertLess(time.monotonic(), end, 'no layout')
            context.iteration(False)
        while context.iteration(False):
            pass

    def buttons(self):
        return [child for child in self.group
                if isinstance(child, Gtk.ToggleButton)]

    def test_modes_are_icons_with_a_tooltip(self):
        for mode in MODES:
            self.group.set_active_name(mode)
            for index in range(self.group.get_n_toggles()):
                toggle = self.group.get_toggle(index)
                self.assertFalse(toggle.get_label())
                self.assertTrue(toggle.get_icon_name())
                self.assertTrue(toggle.get_tooltip())

    def test_switcher_never_changes_its_width(self):
        widths = set()
        for mode in MODES:
            self.group.set_active_name(mode)
            for width in (900, 901, 300):
                self.set_width(width)
                widths.add(self.group.get_width())
                self.assertEqual(
                    len({button.get_width() for button in self.buttons()}), 1)
        self.assertEqual(len(widths), 1)

    def test_new_changes_dot_stays_on_the_diff_icon(self):
        self.panel.set_diff_unread(True)
        for mode in MODES:
            self.group.set_active_name(mode)
            for width in (901, 201):
                self.set_width(width)
                button = self.buttons()[2]
                _found, bounds = button.compute_bounds(self.panel.diff_badge)
                x, _y = self.panel._diff_icon_corner()
                self.assertGreater(x, bounds.get_x())
                self.assertLess(x, bounds.get_x() + 34)


if __name__ == '__main__':
    unittest.main()
