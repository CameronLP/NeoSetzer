#!/usr/bin/env python3
# Copyright (C) 2026-present Sam-Fic
# SPDX-License-Identifier: GPL-3.0-or-later

'''The editor toolbar and its actions for .bib files.'''

import builtins
import contextlib
import os
import sys
import unittest
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
builtins._ = lambda s: s

import gi
gi.require_version('Gtk', '4.0')
gi.require_version('Gdk', '4.0')
gi.require_version('Adw', '1')
gi.require_version('GtkSource', '5')
from gi.repository import Adw, Gdk, GLib, Gtk, GtkSource

gtk_ready = Gtk.init_check() and Gdk.Display.get_default() is not None

if gtk_ready:
    Adw.init()
    from setzer.keyboard_shortcuts import shortcut_tooltips
    from setzer.workspace.actions import actions
    from setzer.workspace.shortcutsbar import shortcutsbar
    from setzer.workspace.shortcutsbar.shortcutsbar_viewgtk import ShortcutsBar

TEXT = '@misc{b,\n  year = 2001\n}\n\n@misc{a,\n  year = 2002\n}\n'


@unittest.skipUnless(gtk_ready, 'needs a display')
class BibTeXToolbarTest(unittest.TestCase):

    def setUp(self):
        settings = SimpleNamespace(
            connect=lambda *args: None, get_value=lambda *args: None)
        patch = mock.patch.object(shortcut_tooltips, '_settings', settings)
        patch.start()
        self.addCleanup(patch.stop)

    def test_buttons_follow_the_document_type(self):
        view = ShortcutsBar()
        self.assertFalse(view.bibtex_box.get_visible())
        bar = shortcutsbar.ShortcutsBar.__new__(shortcutsbar.ShortcutsBar)
        bar.view = view
        bar.workspace = SimpleNamespace(
            get_root_or_active_buildable_document=lambda: None,
            get_show_build_log=lambda: False)
        for is_bibtex in (True, False):
            bar.document = SimpleNamespace(
                search=SimpleNamespace(search_bar_mode='none'),
                is_latex_document=lambda: not is_bibtex,
                is_bibtex_document=lambda: is_bibtex)
            bar.update_buttons()
            self.assertEqual(view.bibtex_box.get_visible(), is_bibtex)
            self.assertEqual(view.bold_button.get_visible(), not is_bibtex)


@unittest.skipUnless(gtk_ready, 'needs a display')
class BibTeXActionsTest(unittest.TestCase):

    def setUp(self):
        self.buffer = GtkSource.Buffer()
        self.buffer.set_text(TEXT)

        @contextlib.contextmanager
        def user_action_group():
            self.buffer.begin_user_action()
            yield
            self.buffer.end_user_action()
        self.document = mock.Mock(
            source_buffer=self.buffer, user_action_group=user_action_group)
        self.document.is_bibtex_document.return_value = True
        self.actions = actions.Actions.__new__(actions.Actions)
        self.actions.workspace = SimpleNamespace(
            get_active_document=lambda: self.document)
        patch = mock.patch.object(actions.toast, 'show')
        self.toast = patch.start()
        self.addCleanup(patch.stop)

    def text(self):
        return self.buffer.get_property('text')

    def test_sort_is_one_step_to_undo_and_keeps_the_cursor(self):
        self.buffer.place_cursor(self.buffer.get_iter_at_offset(TEXT.index('b,')))
        self.actions.sort_bibtex_entries(None, GLib.Variant('s', 'key'))
        self.assertTrue(self.text().startswith('@misc{a,'))
        self.assertEqual(self.buffer.get_property('cursor-position'),
                         self.text().index('b,'))
        self.buffer.undo()
        self.assertEqual(self.text(), TEXT)
        self.toast.assert_not_called()

    def test_nothing_to_do_says_so(self):
        self.actions.sort_bibtex_entries(None, GLib.Variant('s', 'year'))
        self.assertEqual(self.text(), TEXT)
        self.toast.assert_called_once()

    def test_format(self):
        self.buffer.set_text('@misc{b,year=1,title={T}}\n')
        self.actions.format_bibtex_entries()
        self.assertGreater(self.text().count('\n'), 2)

    def test_not_in_other_documents(self):
        self.document.is_bibtex_document.return_value = False
        self.actions.sort_bibtex_entries(None, GLib.Variant('s', 'key'))
        self.assertEqual(self.text(), TEXT)

    def test_new_entry_opens_the_form(self):
        dialog = mock.Mock()
        with mock.patch.object(actions.DialogLocator, 'get_dialog', return_value=dialog):
            self.actions.start_new_bibtex_entry()
        dialog.run.assert_called_once_with(self.document, new_entry=True)


if __name__ == '__main__':
    unittest.main()
