#!/usr/bin/env python3
# Copyright (C) 2026-present Sam-Fic
# SPDX-License-Identifier: GPL-3.0-or-later

'''Files as a page of its own, statistics in a dialog instead of a tab.'''

import builtins
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
builtins._ = lambda s: s
builtins.ngettext = lambda s, p, n: s if n == 1 else p

import gi
gi.require_version('Gtk', '4.0')
gi.require_version('Gdk', '4.0')
gi.require_version('Adw', '1')
from gi.repository import Adw, Gdk, Gio, Gtk

gtk_ready = Gtk.init_check() and Gdk.Display.get_default() is not None


@unittest.skipUnless(gtk_ready, 'needs a display')
class SidebarLayoutTest(unittest.TestCase):

    def setUp(self):
        Adw.init()

    def test_tabs(self):
        from setzer.workspace.sidebar import sidebar_viewgtk
        from setzer.workspace.sidebar.document_structure_page import (
            document_structure_page)
        pages = [option[0] for option in sidebar_viewgtk.PANEL_SWITCH_OPTIONS]
        self.assertEqual(pages[:2], ['document_structure', 'files'])
        self.assertEqual(
            document_structure_page.SUBVIEWS,
            ('structure', 'bookmarks', 'labels', 'bibliography', 'todos'))

    def test_search_filters_the_files(self):
        from setzer.workspace.sidebar.files_page_viewgtk import FilesPage

        class FilesView(Gtk.Box):
            queries = []

            def filter_items(self, query):
                self.queries.append(query)

        view = FilesView()
        view.filter_menu, view.filter_actions = Gio.Menu(), Gio.SimpleActionGroup()
        view.filter_text = 'paper'
        page = FilesPage(view)
        self.assertEqual(page.toolbar.title.get_subtitle(), 'paper')
        page.search_button.set_active(True)
        self.assertTrue(page.search_revealer.get_reveal_child())
        page.search_entry.set_text('intro')
        self.assertEqual(view.queries[-1], 'intro')
        page.search_entry.emit('stop-search')
        self.assertFalse(page.search_button.get_active())
        self.assertEqual(view.queries[-1], '')

    def test_statistics_only_count_while_open(self):
        from setzer.workspace.sidebar.document_stats import document_stats
        workspace = mock.Mock()
        workspace.get_root_or_active_latex_document.return_value = None
        workspace.get_active_document.return_value = None
        stats = document_stats.DocumentStats(workspace)
        self.assertIsNone(stats._data_timeout_id)
        stats.on_new_active_document(workspace, None)
        workspace.get_root_or_active_latex_document.assert_not_called()
        stats.set_active(True)
        stats.set_active(True)
        workspace.get_root_or_active_latex_document.assert_called_once_with()
        self.assertIsNotNone(stats._data_timeout_id)
        stats.set_active(False)
        self.assertIsNone(stats._data_timeout_id)
        self.assertIsNone(stats._view_timeout_id)


@unittest.skipUnless(gtk_ready, 'needs a display')
class SidebarPageStateTest(unittest.TestCase):

    def setUp(self):
        from setzer.workspace.workspace import Workspace
        workspace = Workspace.__new__(Workspace)
        workspace.preview_presentation = False
        workspace.show_symbols = False
        workspace.show_document_structure = True
        workspace.show_ai_agent = False
        workspace.show_git = False
        workspace.sidebar_page = 'document_structure'
        workspace.settings = mock.Mock()
        workspace._persist_pane_state = mock.Mock()
        workspace.add_change_code = mock.Mock()
        self.workspace = workspace

    def test_switching_between_document_and_files(self):
        self.workspace.activate_sidebar_page('files')
        self.assertEqual(self.workspace.sidebar_page, 'files')
        self.assertTrue(self.workspace.show_document_structure)
        self.workspace.add_change_code.assert_called_once()
        self.workspace.activate_sidebar_page('document_structure')
        self.assertEqual(self.workspace.sidebar_page, 'document_structure')

    def test_files_come_back_after_hiding_the_sidebar(self):
        self.workspace.activate_sidebar_page('files')
        self.workspace.set_show_sidebar(False)
        self.assertFalse(self.workspace.show_document_structure)
        self.workspace.set_show_sidebar(True)
        self.assertTrue(self.workspace.show_document_structure)
        self.assertEqual(self.workspace.sidebar_page, 'files')


if __name__ == '__main__':
    unittest.main()
