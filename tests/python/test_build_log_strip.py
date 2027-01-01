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

from setzer.settings.settings import Settings
from setzer.workspace.build_log.build_log_panel import BuildLogPanel
from setzer.workspace.build_log.build_log_controller import (
    BuildLogPanelController)
from setzer.workspace.build_log.build_log_panel_viewgtk import BuildLogBottomBar
from setzer.workspace.build_log.build_log_presenter import (
    BuildLogPanelPresenter)
from setzer.workspace.build_log.build_log_states import (
    decide_state_after_build)


class StripStateTest(unittest.TestCase):

    def setUp(self):
        self.counts = [2, 1]
        self.state = 'hidden'
        self.shown = []
        build_system = self.build_system = SimpleNamespace(
            document_has_been_built=True,
            is_auto_build=False,
            build_log_data={},
            get_error_count=lambda: self.counts[0],
            get_warning_count=lambda: self.counts[1])
        panel = self.panel = BuildLogPanel.__new__(BuildLogPanel)
        panel.build_log = mock.Mock()
        panel.build_log.document = SimpleNamespace(build_system=build_system)
        panel.build_log.get_state = lambda: self.state
        panel.build_log.request_state = self._request
        panel.view = SimpleNamespace()
        panel.presenter = None
        panel.host = mock.Mock()
        panel._syncing = False
        panel._dismissed_problems = None
        panel._dismissed_build = None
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

    def test_closed_until_the_numbers_change(self):
        self.result()
        self.panel.on_bar_close()
        self.assertEqual(self.shown[-1], 'hidden')
        self.assertEqual(self.result(), 'hidden')
        self.counts[0] = 3
        self.assertEqual(self.result(), 'peek')

    def _build(self, auto=False):
        self.build_system.is_auto_build = auto
        self.build_system.build_log_data = {}
        return self.result()

    def test_back_after_every_failed_build(self):
        self.result()
        for _round in range(2):
            self.panel.on_bar_close()
            self.assertEqual(self.result(), 'hidden')
            self.assertEqual(self._build(), 'peek')

    def test_builds_while_typing_do_not_bring_it_back(self):
        self.result()
        self.panel.on_bar_close()
        self.assertEqual(self._build(auto=True), 'hidden')
        self.assertEqual(self._build(), 'peek')

    def test_warnings_alone_stay_closed(self):
        self.counts[:] = [0, 2]
        self.assertEqual(self.result(), 'peek')
        self.panel.on_bar_close()
        self.assertEqual(self._build(), 'hidden')

    def test_the_same_numbers_count_again_after_a_clean_build(self):
        self.result()
        self.panel.on_bar_close()
        self.counts[:] = [0, 0]
        self.assertEqual(self.result(), 'hidden')
        self.counts[:] = [2, 1]
        self.assertEqual(self.result(), 'peek')

    def test_a_failed_build_only_shows_the_strip_by_default(self):
        settings = Settings.__new__(Settings)
        settings.defaults = {}
        settings.set_defaults()
        for item in ('autoshow_build_log', 'auto_build_autoshow_log'):
            mode = settings.defaults['preferences'][item]
            self.assertIsNone(decide_state_after_build(
                state='hidden', auto_shown=False, is_auto=False,
                counts={'errors': 2}, mode=mode))
        self.assertEqual(self._build(), 'peek')
        self.assertEqual(self.state, 'hidden')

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
                ((2, 1, True), {'build-status-pill', 'error'},
                 ('2 errors, 1 warning',)),
                ((0, 1, True), {'build-status-pill'}, ('1 warning',)),
                ((0, 0, True), set(), ('Build Log',)),
                ((0, 0, False), set(), ('Build Log',))):
            with self.subTest(arguments=arguments):
                bar.set_summary(*arguments)
                self.assertEqual(
                    {name for name in ('build-status-pill', 'error')
                     if bar.status_box.has_css_class(name)}, classes)
                for word in words:
                    self.assertIn(word, bar.label.get_text())


    def test_first_error(self):
        presenter = BuildLogPanelPresenter.__new__(BuildLogPanelPresenter)
        main = '/home/user/main.tex'
        build_system = SimpleNamespace(
            document_has_been_built=True, get_error_count=lambda: 1,
            get_warning_count=lambda: 1)
        presenter.build_log = SimpleNamespace(document=SimpleNamespace(
            filename=main, build_system=build_system))
        bar = BuildLogBottomBar()
        presenter.view = SimpleNamespace(
            bottom_bar=bar)
        warning = ('Warning', 'LaTeX', main, 3, 'Some warning')
        for error, text, can_go_to in (
                (('Error', 'LaTeX', main, 42, 'Undefined control\nsequence'),
                 'Line 42: Undefined control sequence', True),
                (('Error', 'LaTeX', '/home/user/intro.tex', 7, 'Oops'),
                 'intro.tex, line 7: Oops', True),
                (('Error', 'LaTeX', main, -1, 'Emergency stop'),
                 'Emergency stop', False),
                (('Error', 'BibTeX', 'BibTeX', 5, 'No database'),
                 'BibTeX: No database', False),
                (None, '', False)):
            with self.subTest(error=error):
                presenter.build_log.items = [
                    item for item in (warning, error) if item is not None]
                presenter._update_status_summary()
                self.assertEqual(bar.message_label.get_text(), text)
                self.assertEqual(bar.error_button.get_visible(), can_go_to)

    def test_button_is_an_icon_in_a_narrow_strip(self):
        bar = BuildLogBottomBar()
        bar.set_summary(1, 0)
        bar.set_error('Line 42: ' + 'long text ' * 40, True)
        window = Gtk.Window(child=bar)
        self.addCleanup(window.destroy)
        for width in (900, 300, 900):
            height = bar.measure(Gtk.Orientation.VERTICAL, -1)[1]
            bar.allocate(width, height, -1, None)
            compact = width == 300
            self.assertEqual(bar.error_button_icon.get_visible(), compact)
            self.assertEqual(bar.error_button_label.get_visible(), not compact)


class GoToErrorTest(unittest.TestCase):

    def test_opens_the_line_of_the_first_error(self):
        for presenting in (False, True):
            controller = BuildLogPanelController.__new__(
                BuildLogPanelController)
            controller.build_log = mock.Mock()
            controller.presenter = mock.Mock()
            controller.presenter.get_first_error.return_value = (
                'Error', 'LaTeX', '/home/user/intro.tex', 7, 'Oops')
            workspace = controller.build_log.workspace
            workspace.is_preview_presentation.return_value = presenting
            document = workspace.get_document_by_filename.return_value
            document.source_buffer.get_iter_at_line.return_value = (
                True, mock.Mock())
            controller.go_to_first_error()
            workspace.get_document_by_filename.assert_called_once_with(
                '/home/user/intro.tex')
            document.reveal_line.assert_called_once_with(
                6, mode='center', grab_focus=True)
            self.assertEqual(
                workspace.set_preview_presentation.called, presenting)


if __name__ == '__main__':
    unittest.main()
