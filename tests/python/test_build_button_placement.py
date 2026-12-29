#!/usr/bin/env python3
# Copyright (C) 2026-present Sam-Fic
# SPDX-License-Identifier: GPL-3.0-or-later

'''The build button sits next to the build log button.'''

import os
import sys
import unittest
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

import gi
gi.require_version('Gtk', '4.0')
gi.require_version('Gdk', '4.0')
from gi.repository import Gdk, Gtk

gtk_ready = Gtk.init_check() and Gdk.Display.get_default() is not None

if gtk_ready:
    from setzer.workspace.headerbar import headerbar


@unittest.skipUnless(gtk_ready, 'needs a display')
class BuildButtonPlacementTest(unittest.TestCase):

    def setUp(self):
        self.in_header = Gtk.Box()
        self.in_toolbar = Gtk.Box()
        self.show_toolbar = True
        window = SimpleNamespace(
            shortcutsbar=SimpleNamespace(build_wrapper=self.in_toolbar))
        patch = mock.patch.object(
            headerbar.ServiceLocator, 'get_main_window', lambda: window)
        patch.start()
        self.addCleanup(patch.stop)
        self.document = self.make_document()
        self.bar = headerbar.HeaderBar.__new__(headerbar.HeaderBar)
        self.bar.view = SimpleNamespace(build_wrapper=self.in_header)
        self.bar.update_build_log_toggle_visibility = mock.Mock()
        self.bar.workspace = SimpleNamespace(
            settings=SimpleNamespace(get_value=lambda *args: self.show_toolbar),
            get_root_or_active_buildable_document=lambda: self.document)

    @staticmethod
    def make_document():
        return SimpleNamespace(build_widget=SimpleNamespace(view=Gtk.Button()))

    def children(self):
        return self.in_header.get_first_child(), self.in_toolbar.get_first_child()

    def test_in_the_toolbar(self):
        self.bar.set_build_button_state()
        self.assertEqual(self.children(), (None, self.document.build_widget.view))

    def test_moves_when_the_toolbar_is_hidden_and_shown(self):
        self.bar.set_build_button_state()
        button = self.document.build_widget.view
        self.show_toolbar = False
        self.bar.on_settings_changed(None, ('preferences', 'show_shortcuts_bar', False))
        self.assertEqual(self.children(), (button, None))
        self.show_toolbar = True
        self.bar.on_settings_changed(None, ('preferences', 'show_shortcuts_bar', True))
        self.assertEqual(self.children(), (None, button))

    def test_follows_the_document(self):
        self.bar.set_build_button_state()
        self.document = self.make_document()
        self.bar.set_build_button_state()
        self.assertEqual(self.children(), (None, self.document.build_widget.view))
        self.assertIsNone(self.document.build_widget.view.get_next_sibling())
        self.document = None
        self.bar.set_build_button_state()
        self.assertEqual(self.children(), (None, None))


if __name__ == '__main__':
    unittest.main()
