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

MODES = {'pdf': 'PDF', 'snippet': 'TikZ', 'diff': 'Diff'}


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

    def names(self):
        toggles = [self.group.get_toggle(index)
                   for index in range(self.group.get_n_toggles())]
        return {toggle.get_name(): toggle.get_label() for toggle in toggles
                if toggle.get_label()}

    def test_only_the_active_mode_has_a_name(self):
        for mode, label in MODES.items():
            self.group.set_active_name(mode)
            self.assertEqual(self.names(), {mode: label})

    def test_name_goes_before_any_button(self):
        for mode in MODES:
            self.group.set_active_name(mode)
            self.set_width(900)
            seen_without_name = False
            for width in range(500, 200, -10):
                self.set_width(width)
                if self.panel.more_button.get_visible():
                    break
                seen_without_name |= not self.names()
            self.assertEqual(self.names(), {})
            self.assertTrue(seen_without_name)
            self.set_width(900)
            self.assertEqual(list(self.names()), [mode])

    def test_name_does_not_change_the_minimum_width(self):
        widths = set()
        for mode in MODES:
            self.group.set_active_name(mode)
            for width in (900, 200):
                self.set_width(width)
                widths.add(self.panel.core_minimum_width())
        self.assertEqual(len(widths), 1)

    def test_separate_window_shows_the_name(self):
        self.set_width(200)
        self.assertEqual(self.names(), {})
        self.panel.set_reflow_enabled(False)
        self.assertEqual(self.names(), {'pdf': 'PDF'})

    def test_new_changes_dot_stays_on_the_diff_icon(self):
        self.panel.set_diff_unread(True)
        for mode in MODES:
            self.group.set_active_name(mode)
            for width in (901, 201):
                self.set_width(width)
                button = [child for child in self.group
                          if isinstance(child, Gtk.ToggleButton)][2]
                _found, bounds = button.compute_bounds(self.panel.diff_badge)
                x, _y = self.panel._diff_icon_corner()
                self.assertGreater(x, bounds.get_x())
                # Not on the name, which comes after the icon.
                self.assertLess(x, bounds.get_x() + 34)


if __name__ == '__main__':
    unittest.main()
