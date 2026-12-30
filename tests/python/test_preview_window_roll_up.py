#!/usr/bin/env python3
# Copyright (C) 2026-present Sam-Fic
# SPDX-License-Identifier: GPL-3.0-or-later

'''Rolling the separate PDF window up to its title bar and down again.'''

import time
import unittest
from types import SimpleNamespace
from unittest import mock

from test_pdf_preview_window_reparent import FakeWorkspace, gtk_ready

if gtk_ready:
    from gi.repository import Adw, Gdk, GLib, Gtk
    from setzer.workspace.pdf_preview_window import pdf_preview_window


def pump(condition=lambda: False, timeout=1.0):
    context = GLib.MainContext.default()
    end = time.monotonic() + timeout
    while not condition() and time.monotonic() < end:
        context.iteration(False)
        time.sleep(0.002)


@unittest.skipUnless(gtk_ready, 'needs a real GDK display')
class RollUpTest(unittest.TestCase):

    def setUp(self):
        self.parent = Adw.Window()
        self.window = pdf_preview_window.PdfPreviewWindow(FakeWorkspace(self.parent))
        self.window.ROLL_UP_SETTLE_TIME = 50
        self.panel = Gtk.Box()
        self.window.set_panel(self.panel)
        self.window.set_default_size(700, 600)
        self.window.present()
        pump(lambda: self.window.get_height() == 600)

    def tearDown(self):
        self.window.destroy()
        self.parent.destroy()

    def roll_up(self):
        self.window.roll_up()
        pump(lambda: self.window._settle_timeout_id is None)

    def test_only_the_title_bar_is_left(self):
        self.roll_up()
        self.assertTrue(self.window.rolled_up)
        self.assertFalse(self.panel.get_mapped())
        self.assertFalse(self.window.toolbar_start.get_visible())
        self.assertEqual(self.window.get_default_size(),
                         (700, self.window._get_bar_height()))
        pump(lambda: self.window.get_height() < 100, timeout=5)
        self.assertEqual(self.window.get_height(), self.window._get_bar_height())

    def test_rolling_down_gives_the_size_back(self):
        self.roll_up()
        self.window.toggle_rolled_up()
        self.assertFalse(self.window.rolled_up)
        self.assertTrue(self.window.content_box.get_visible())
        self.assertEqual(self.window.get_default_size(), (700, 600))

    def test_a_new_width_is_kept(self):
        self.roll_up()
        self.window.set_default_size(800, self.window._get_bar_height())
        self.window.roll_down()
        self.assertEqual(self.window.get_default_size(), (800, 600))

    def test_jumping_to_the_pdf_shows_it(self):
        self.roll_up()
        preview = mock.Mock()
        self.window._preview = preview
        self.window._on_synctex_forward(preview)
        self.assertFalse(self.window.rolled_up)
        # The layout for the new size would undo a jump made right away.
        preview.repeat_synctex_jump.assert_not_called()
        pump(lambda: self.window._jump_timeout_id is None, timeout=5)
        preview.repeat_synctex_jump.assert_called_once_with()

    def test_pulling_the_bar_open_keeps_the_new_height(self):
        self.roll_up()
        self.window.set_default_size(700, 400)
        self.assertFalse(self.window.rolled_up)
        self.assertEqual(self.window.get_default_size(), (700, 400))

    def test_opens_again_when_the_size_was_not_accepted(self):
        self.window.roll_up()
        self.window.set_default_size(700, 600)
        self.assertTrue(self.window.rolled_up)
        pump(lambda: self.window._settle_timeout_id is None)
        self.assertFalse(self.window.rolled_up)

    def test_returning_to_the_sidebar_rolls_down(self):
        self.roll_up()
        self.window.take_panel()
        self.assertFalse(self.window.rolled_up)
        self.assertTrue(self.window.toolbar_end.get_visible())
        self.assertEqual(self.window.get_default_size(), (700, 600))

    def test_not_while_maximized_or_tiled(self):
        for state in (Gdk.ToplevelState.MAXIMIZED, Gdk.ToplevelState.TILED,
                      Gdk.ToplevelState.FULLSCREEN):
            self.window.roll_down()
            self.window.roll_up()
            surface = SimpleNamespace(get_state=lambda state=state: state)
            with mock.patch.object(self.window, 'get_surface', lambda: surface):
                self.window._on_surface_state_changed(surface, None)
                self.assertFalse(self.window.rolled_up)
                self.assertFalse(self.window.roll_up_button.get_sensitive())
                self.window.roll_up()
                self.assertFalse(self.window.rolled_up)

    def test_button_says_what_it_does(self):
        self.assertIn('Roll Up Window', self.window.roll_up_button.get_tooltip_text())
        self.roll_up()
        self.assertIn('Show the PDF', self.window.roll_up_button.get_tooltip_text())


if __name__ == '__main__':
    unittest.main()
