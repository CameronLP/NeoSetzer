#!/usr/bin/env python3
# Copyright (C) 2026-present Sam-Fic
# SPDX-License-Identifier: GPL-3.0-or-later

'''The PDF/TikZ menu and the Review button of the PDF area.'''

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

    def test_menu_changes_the_mode_and_the_name(self):
        changes = []
        self.group.connect(
            'mode-changed', lambda group: changes.append(group.get_active_name()))
        self.group.set_has_tikz(True)
        for mode, title in (('snippet', 'TikZ Snippet'), ('pdf', 'PDF')):
            self.group.activate_action(
                'preview-mode.show', GLib.Variant.new_string(mode))
            self.assertEqual(self.group.menu_label.get_label(), title)
            self.assertEqual(self.group._action.get_state().get_string(), mode)
        self.assertEqual(changes, ['snippet', 'pdf'])
        self.group.set_active_name('pdf')
        self.assertEqual(len(changes), 2)

    def test_menu_is_only_there_for_tikz(self):
        menu = self.group.menu_button
        self.assertFalse(menu.get_visible())
        self.group.set_has_tikz(True)
        self.assertTrue(menu.get_visible())
        # Opened from the command palette: the menu is the way back.
        self.group.set_has_tikz(False)
        self.group.set_active_name('snippet')
        self.assertTrue(menu.get_visible())
        self.group.set_active_name('pdf')
        self.assertFalse(menu.get_visible())

    def test_review_is_a_button(self):
        changes = []
        self.group.connect(
            'mode-changed', lambda group: changes.append(group.get_active_name()))
        button = self.group.review_button
        button.set_active(True)
        self.assertEqual(self.group.get_active_name(), 'diff')
        button.set_active(False)
        self.assertEqual(self.group.get_active_name(), 'pdf')
        self.group.set_active_name('diff')
        self.assertTrue(button.get_active())
        # Leaving it for another view does not stop at the PDF.
        self.group.set_active_name('snippet')
        self.assertFalse(button.get_active())
        self.assertEqual(changes, ['diff', 'pdf', 'diff', 'snippet'])

    def test_no_review_without_a_toolchain(self):
        self.panel.set_diff_toggle_visible(False)
        self.assertFalse(self.group.review_button.get_sensitive())

    def test_new_changes_show_a_dot_and_say_so(self):
        self.assertFalse(self.group.badge.get_visible())
        self.panel.set_diff_unread(True)
        self.assertTrue(self.group.badge.get_visible())
        self.assertIn('New', self.group.review_button.get_tooltip_text())
        self.panel.set_diff_unread(False)
        self.assertFalse(self.group.badge.get_visible())

    def test_tikz_is_looked_for_in_the_open_file(self):
        from types import SimpleNamespace
        from setzer.workspace.preview_panel.preview_panel_presenter import (
            PreviewPanelPresenter)

        class Parser:
            def __init__(self, *environments):
                self.symbols = {'blocks': [
                    [0, 9, 0, 1, name] for name in environments]}
                self.callbacks = []

            def connect(self, signal, callback):
                self.callbacks.append(callback)

            def disconnect(self, signal, callback):
                self.callbacks.remove(callback)

        def document(parser):
            return SimpleNamespace(
                parser=parser, is_latex_document=lambda: True)

        presenter = PreviewPanelPresenter.__new__(PreviewPanelPresenter)
        presenter.view = self.panel
        presenter._watched_parser = None
        menu = self.group.menu_button
        plain, tikz = Parser('figure'), Parser('figure', 'tikzpicture')
        presenter._watch_tikz(document(tikz))
        self.assertTrue(menu.get_visible())
        presenter._watch_tikz(document(plain))
        self.assertFalse(menu.get_visible())
        self.assertEqual(tikz.callbacks, [])
        plain.symbols['blocks'].append([0, 9, 0, 1, 'tikzpicture'])
        plain.callbacks[0](plain)
        self.assertTrue(menu.get_visible())
        presenter._watch_tikz(None)
        self.assertFalse(menu.get_visible())
        self.assertEqual(plain.callbacks, [])

    def test_fits_in_a_narrow_pane(self):
        self.group.set_has_tikz(True)
        for mode in MODES:
            self.group.set_active_name(mode)
            self.set_width(300)
            found, bounds = self.group.compute_bounds(self.panel.toolbar)
            self.assertTrue(found)
            self.assertLessEqual(bounds.get_x() + bounds.get_width(), 300)


if __name__ == '__main__':
    unittest.main()
