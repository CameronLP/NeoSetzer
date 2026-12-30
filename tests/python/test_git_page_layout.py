#!/usr/bin/env python3
# Copyright (C) 2026-present Sam-Fic
# SPDX-License-Identifier: GPL-3.0-or-later

'''The Git page: named views, and only the controls that can be of use.'''

import builtins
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
from gi.repository import Gdk, Gtk

gtk_ready = Gtk.init_check() and Gdk.Display.get_default() is not None

if gtk_ready:
    from setzer.workspace.sidebar.git import git_section
    from setzer.workspace.sidebar.git.git_page_viewgtk import GitPageView
    from setzer.workspace.sidebar.git.git_section_viewgtk import GitSectionView


@unittest.skipUnless(gtk_ready, 'needs a display')
class GitPageLayoutTest(unittest.TestCase):

    def setUp(self):
        self.view = GitSectionView()
        self.unsaved = []
        section = git_section.GitSection.__new__(git_section.GitSection)
        section.view = self.view
        section.repo = SimpleNamespace(root='/repo', is_write_busy=lambda: False)
        section.document = SimpleNamespace(get_filename=lambda: '/repo/main.tex')
        section.settings = SimpleNamespace(get_value=lambda *args: True)
        section._unsaved_repo_paths = lambda repo: self.unsaved
        section._commit_inflight = False
        section._message_generating = False
        section._remote_inflight = None
        self.section = section

    def update(self, changed=(), remotes=('origin',), upstream='origin/main',
               ahead=0, branch='main'):
        self.section.repo.state = {
            'branch': branch, 'ahead': ahead, 'behind': 0,
            'upstream': upstream, 'remotes': list(remotes), 'history': [],
            'changed_files': [{'path': path, 'status': ' M'} for path in changed]}
        with mock.patch.object(git_section, 'git_available', lambda: True):
            self.section.update_view()

    def test_views_have_names_and_need_a_repository(self):
        page = GitPageView(self.view)
        self.assertEqual(
            page.view_toggle.get_toggle_by_name('changes').get_label(), 'Changes')
        self.assertTrue(page.subview_toolbar_handle.get_visible())
        self.view.show_init()
        self.assertFalse(page.subview_toolbar_handle.get_visible())
        self.view.show_repository()
        page.view_toggle.set_active_name('commits')
        self.assertEqual(
            self.view.repo_view_stack.get_visible_child_name(), 'commits')

    def test_commit_area_only_with_something_to_commit(self):
        self.update()
        self.assertFalse(self.view.commit_row.get_visible())
        self.assertFalse(self.view.message_overlay.get_visible())
        self.update(changed=['main.tex'])
        self.assertTrue(self.view.commit_row.get_visible())
        self.assertTrue(self.view.message_overlay.get_visible())

    def test_commit_area_with_an_unsaved_document(self):
        self.unsaved = ['main.tex']
        self.update()
        self.assertTrue(self.view.commit_row.get_visible())

    def test_a_begun_message_stays_visible(self):
        self.view.message_text.get_buffer().set_text('Draft')
        self.update()
        self.assertTrue(self.view.message_overlay.get_visible())

    def test_push_only_with_something_to_push(self):
        self.update()
        self.assertFalse(self.view.button_push.get_visible())
        self.assertTrue(self.view.button_pull.get_visible())
        self.update(ahead=2)
        self.assertTrue(self.view.button_push.get_visible())
        self.assertTrue(self.view.button_push.get_sensitive())
        self.update(upstream=None)
        self.assertTrue(self.view.button_push.get_visible())

    def test_no_remote_no_buttons(self):
        self.update(remotes=(), upstream=None)
        self.assertFalse(self.view.button_push.get_visible())
        self.assertFalse(self.view.button_pull.get_visible())

    def test_whole_branch_name(self):
        name = 'feature/a-very-long-branch-name-that-needs-two-lines'
        self.update(branch=name)
        self.assertEqual(self.view.label_branch.get_text(), name)
        self.assertTrue(self.view.label_branch.get_wrap())


if __name__ == '__main__':
    unittest.main()
