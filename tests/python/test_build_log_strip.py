#!/usr/bin/env python3
# coding: utf-8

# SPDX-License-Identifier: GPL-3.0-or-later

"""The strip of the closed build log in the PDF view."""

import builtins
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
builtins._ = getattr(builtins, '_', lambda text: text)
builtins.ngettext = getattr(
    builtins, 'ngettext', lambda one, many, n: one if n == 1 else many)

import gi
gi.require_version('Gtk', '4.0')
gi.require_version('Adw', '1')
from gi.repository import Adw, Gtk

gtk_ready = Gtk.init_check()
if gtk_ready:
    Adw.init()

from setzer.workspace.build_log.build_log_panel import BuildLogPanel
from setzer.workspace.build_log.build_log_panel_viewgtk import BuildLogBottomBar


class StripStateTest(unittest.TestCase):

    def setUp(self):
        self.counts = [2, 1]
        self.old_pdf = False
        self.state = 'hidden'
        self.shown = []
        build_system = SimpleNamespace(
            document_has_been_built=True,
            get_error_count=lambda: self.counts[0],
            get_warning_count=lambda: self.counts[1])
        panel = self.panel = BuildLogPanel.__new__(BuildLogPanel)
        panel.build_log = mock.Mock()
        panel.build_log.document = SimpleNamespace(build_system=build_system)
        panel.build_log.get_state = lambda: self.state
        panel.build_log.request_state = self._request
        panel.view = SimpleNamespace(shows_old_pdf=lambda: self.old_pdf)
        panel.presenter = None
        panel.host = mock.Mock()
        panel._syncing = False
        panel._dismissed_problems = None
        panel._apply_to_host = lambda host, state: self.shown.append(state)

    def _request(self, state, origin):
        self.state = state
        self.panel.apply_state(state, animate=False)

    def result(self):
        self.panel.refresh_strip()
        return self.shown[-1]

    def test_only_after_a_bad_build(self):
        self.assertEqual(self.result(), 'peek')
        self.counts[:] = [0, 0]
        self.assertEqual(self.result(), 'hidden')
        self.old_pdf = True
        self.assertEqual(self.result(), 'peek')
        self.assertEqual(self.state, 'hidden')

    def test_closed_until_the_numbers_change(self):
        self.result()
        self.panel.on_bar_close()
        self.assertEqual(self.shown[-1], 'hidden')
        self.assertEqual(self.result(), 'hidden')
        self.counts[0] = 3
        self.assertEqual(self.result(), 'peek')

    def test_the_same_numbers_count_again_after_a_clean_build(self):
        self.result()
        self.panel.on_bar_close()
        self.counts[:] = [0, 0]
        self.assertEqual(self.result(), 'hidden')
        self.counts[:] = [2, 1]
        self.assertEqual(self.result(), 'peek')

    def test_closing_the_open_log_closes_the_strip_too(self):
        self.state = 'expanded'
        self.panel.on_close_clicked(None)
        self.assertEqual(self.state, 'hidden')
        self.assertEqual(self.shown[-1], 'hidden')


@unittest.skipUnless(gtk_ready, 'GTK display not available')
class StripTextTest(unittest.TestCase):

    def test_text_and_color(self):
        bar = BuildLogBottomBar()
        for arguments, classes, words in (
                ((2, 1, True, True), {'build-status-pill', 'error'},
                 ('2 errors, 1 warning', 'Showing the previous PDF')),
                ((0, 1, True, False), {'build-status-pill'}, ('1 warning',)),
                ((0, 0, True, False), set(), ('Build Log',)),
                ((0, 0, False, False), set(), ('Build Log',))):
            with self.subTest(arguments=arguments):
                bar.set_summary(*arguments)
                self.assertEqual(
                    {name for name in ('build-status-pill', 'error')
                     if bar.status_box.has_css_class(name)}, classes)
                for word in words:
                    self.assertIn(word, bar.label.get_text())


if __name__ == '__main__':
    unittest.main()
