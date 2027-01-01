#!/usr/bin/env python3
# Copyright (C) 2026-present Sam-Fic
# SPDX-License-Identifier: GPL-3.0-or-later

'''The build log flashes once when a build has errors.'''

import os
import sys
import unittest
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from setzer.workspace.build_log import build_log_states


class ShouldFlashTest(unittest.TestCase):

    def test_only_errors(self):
        self.assertTrue(build_log_states.should_flash(1, False, True, True))
        self.assertFalse(build_log_states.should_flash(0, False, True, True))

    def test_manual_build_with_the_log_already_open(self):
        self.assertTrue(build_log_states.should_flash(1, False, False, True))

    def test_automatic_build_only_when_the_log_appears(self):
        self.assertTrue(build_log_states.should_flash(1, True, True, True))
        self.assertFalse(build_log_states.should_flash(1, True, False, True))

    def test_not_while_the_log_stays_hidden(self):
        self.assertFalse(build_log_states.should_flash(1, False, False, False))


class AfterBuildTest(unittest.TestCase):

    def build(self, errors, warnings, state='hidden', mode='errors_warnings',
              strip_shown=False):
        from setzer.workspace.build_log.build_log import BuildLog
        workspace = SimpleNamespace(state=state, build_log_auto_shown=False)
        workspace.get_build_log_state = lambda: workspace.state

        def request(new_state, origin):
            workspace.state = new_state
        workspace.request_build_log_state = request
        build_system = mock.Mock(is_auto_build=False, build_log_data={'items': []})
        build_system.get_error_count.return_value = errors
        build_system.get_warning_count.return_value = warnings
        build_system.get_badbox_count.return_value = 0
        log = BuildLog.__new__(BuildLog)
        log.workspace = workspace
        log.document = SimpleNamespace(build_system=build_system)
        log.settings = mock.Mock()
        log.settings.get_value.return_value = mode
        log.signal_finish_adding = mock.Mock()
        log.view = mock.Mock()
        log.view.is_strip_shown.return_value = strip_shown
        log.update_items(just_built=True)
        return log

    def test_error_opens_and_flashes(self):
        log = self.build(errors=1, warnings=0)
        self.assertEqual(log.workspace.state, 'expanded')
        log.view.flash.assert_called_once_with()

    def test_warning_opens_without_flashing(self):
        log = self.build(errors=0, warnings=2)
        self.assertEqual(log.workspace.state, 'expanded')
        log.view.flash.assert_not_called()

    def test_no_flash_when_the_log_is_never_shown(self):
        self.build(errors=1, warnings=0, mode='never').view.flash.assert_not_called()

    def test_flash_when_the_strip_is_still_there(self):
        log = self.build(errors=1, warnings=0, mode='never', strip_shown=True)
        self.assertEqual(log.workspace.state, 'hidden')
        log.view.flash.assert_called_once_with()


class PanelFlashTest(unittest.TestCase):

    def panel(self):
        from setzer.workspace.build_log import build_log_panel
        panel = build_log_panel.BuildLogPanel.__new__(build_log_panel.BuildLogPanel)
        panel.view = mock.Mock()
        panel._flash_timeout_id = None
        return build_log_panel, panel

    def test_starts_and_ends(self):
        module, panel = self.panel()
        with mock.patch.object(module.animation_prefs, 'is_reduced', lambda: False), \
                mock.patch.object(module.GLib, 'timeout_add', return_value=7):
            panel.flash()
        for widget in (panel.view.flash_layer, panel.view.bottom_bar):
            widget.add_css_class.assert_called_once_with('build-log-flash')
            widget.remove_css_class.reset_mock()
        self.assertFalse(panel._on_flash_done())
        self.assertIsNone(panel._flash_timeout_id)
        panel.view.flash_layer.remove_css_class.assert_called_once_with('build-log-flash')

    def test_not_with_reduced_animations(self):
        module, panel = self.panel()
        with mock.patch.object(module.animation_prefs, 'is_reduced', lambda: True):
            panel.flash()
        panel.view.flash_layer.add_css_class.assert_not_called()


if __name__ == '__main__':
    unittest.main()
