#!/usr/bin/env python3
# Copyright (C) 2026-present Sam-Fic
# SPDX-License-Identifier: GPL-3.0-or-later

'''The menu button that names what the PDF area shows.'''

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
class PreviewModeMenuTest(unittest.TestCase):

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

    def items(self):
        menu = self.group.get_menu_model()
        result = []
        for i in range(menu.get_n_items()):
            target = menu.get_item_attribute_value(i, 'target')
            result.append((
                menu.get_item_attribute_value(i, 'label').get_string(),
                target and target.get_string()))
        return result

    def test_menu_changes_the_mode_and_the_name(self):
        changes = []
        self.group.connect(
            'mode-changed', lambda group: changes.append(group.get_active_name()))
        for mode, title in (('snippet', 'TikZ Snippet'),
                            ('diff', 'Review Changes'), ('pdf', 'PDF')):
            self.assertIn((title, mode), self.items())
            self.group.activate_action(
                'preview-mode.show', GLib.Variant.new_string(mode))
            self.assertEqual(self.group.label.get_label(), title)
            self.assertEqual(self.group._action.get_state().get_string(), mode)
        self.assertEqual(changes, ['snippet', 'diff', 'pdf'])
        self.group.set_active_name('pdf')
        self.assertEqual(len(changes), 3)

    def test_no_review_without_a_toolchain(self):
        self.panel.set_diff_toggle_visible(False)
        self.assertEqual(self.items()[2], ('Review Changes', None))

    def test_new_changes_show_a_dot_and_say_so(self):
        self.assertFalse(self.panel.diff_badge.get_visible())
        self.panel.set_diff_unread(True)
        self.assertTrue(self.panel.diff_badge.get_visible())
        self.assertEqual(self.items()[2], ('Review Changes (New)', 'diff'))
        self.assertIn('New changes', self.group.get_tooltip_text())
        self.panel.set_diff_unread(False)
        self.assertFalse(self.panel.diff_badge.get_visible())
        self.assertEqual(self.items()[2][0], 'Review Changes')

    def test_fits_in_a_narrow_pane(self):
        for mode in MODES:
            self.group.set_active_name(mode)
            self.set_width(300)
            found, bounds = self.group.compute_bounds(self.panel.toolbar)
            self.assertTrue(found)
            self.assertLessEqual(bounds.get_x() + bounds.get_width(), 300)


if __name__ == '__main__':
    unittest.main()
