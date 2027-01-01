#!/usr/bin/env python3
# coding: utf-8

# Copyright (C) 2026-present Sam-Fic
# SPDX-License-Identifier: GPL-3.0-or-later

'''The loading page covers the window only while a whole workspace loads.'''

import builtins
from types import SimpleNamespace
import unittest

builtins._ = getattr(builtins, '_', lambda text: text)
builtins.ngettext = getattr(
    builtins, 'ngettext', lambda one, many, n: one if n == 1 else many)

import gi
gi.require_version('Gtk', '4.0')
gi.require_version('Adw', '1')
gi.require_version('GtkSource', '5')

from setzer.workspace.workspace_viewgtk import MainWindow


class _Stack:

    def __init__(self, name):
        self.name = name

    def get_visible_child_name(self):
        return self.name

    def set_visible_child_name(self, name):
        self.name = name


class LoadingPageTest(unittest.TestCase):

    def show(self, page, mapped=True, hide_pending=False, **arguments):
        window = SimpleNamespace(
            _content_stack=_Stack(page), _spinner_hide_pending=hide_pending,
            get_mapped=lambda: mapped)
        MainWindow.show_loading_spinner(window, **arguments)
        return window

    def test_opening_one_file_keeps_the_window_as_it_is(self):
        self.assertEqual(self.show('content')._content_stack.name, 'content')

    def test_loading_a_workspace_shows_the_page(self):
        window = self.show('content', whole_workspace=True)
        self.assertEqual(window._content_stack.name, 'loading')

    def test_page_shows_before_the_window_does(self):
        self.assertEqual(
            self.show('content', mapped=False)._content_stack.name, 'loading')

    def test_page_that_is_shown_stays_until_the_document_is_ready(self):
        window = self.show('loading', hide_pending=True)
        self.assertEqual(window._content_stack.name, 'loading')
        self.assertFalse(window._spinner_hide_pending)


if __name__ == '__main__':
    unittest.main()
