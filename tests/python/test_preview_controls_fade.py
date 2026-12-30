#!/usr/bin/env python3
# Copyright (C) 2026-present Sam-Fic
# SPDX-License-Identifier: GPL-3.0-or-later

'''Zoom and page controls above the PDF fade out while they are not used.'''

import os
import sys
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

import gi
gi.require_version('Gtk', '4.0')
gi.require_version('Gdk', '4.0')
from gi.repository import Gdk, GLib, Gtk

gtk_ready = Gtk.init_check() and Gdk.Display.get_default() is not None

if gtk_ready:
    from setzer.workspace.preview_panel import controls_fader


def pump(condition, timeout=3.0):
    context = GLib.MainContext.default()
    end = time.monotonic() + timeout
    while not condition() and time.monotonic() < end:
        context.iteration(False)
        time.sleep(0.002)


@unittest.skipUnless(gtk_ready, 'needs a display')
class ControlsFaderTest(unittest.TestCase):

    def setUp(self):
        for name, value in (('DELAY', 30), ('FADE_TIME', 10)):
            patch = mock.patch.object(controls_fader.ControlsFader, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        self.window = Gtk.Window()
        self.host = Gtk.Overlay()
        self.entry = Gtk.Entry()
        self.button = Gtk.Button(label='+')
        self.zoom = Gtk.Box()
        self.zoom.append(self.button)
        self.page = Gtk.Box()
        self.page.append(self.entry)
        self.host.set_child(Gtk.Button(label='page'))
        self.host.add_overlay(self.zoom)
        self.host.add_overlay(self.page)
        self.window.set_child(self.host)
        self.fader = controls_fader.ControlsFader(self.host, (self.zoom, self.page))
        self.window.present()
        self.window.set_focus(None)

    def tearDown(self):
        self.window.destroy()

    def wait_until_hidden(self):
        pump(lambda: self.zoom.get_opacity() == 0 and self.page.get_opacity() == 0)

    def test_fade_out_when_idle(self):
        self.wait_until_hidden()
        self.assertFalse(self.fader.shown)
        self.assertEqual(self.zoom.get_opacity(), 0)
        self.assertEqual(self.page.get_opacity(), 0)
        self.assertFalse(self.zoom.get_can_target())

    def test_pointer_brings_them_back(self):
        self.wait_until_hidden()
        self.fader._on_motion(None, 5, 5)
        self.assertTrue(self.fader.shown)
        self.assertTrue(self.zoom.get_can_target())
        # Drawing is slow on a virtual display: do not hide them again yet.
        self.fader._stop_timeout()
        pump(lambda: self.zoom.get_opacity() == 1)
        self.assertEqual(self.zoom.get_opacity(), 1)
        self.fader.show()
        self.wait_until_hidden()
        self.fader._on_motion(None, 5, 5)
        self.assertFalse(self.fader.shown)

    def test_scrolling_brings_them_back(self):
        self.wait_until_hidden()
        self.assertFalse(self.fader._on_scroll(None, 0, 1))
        self.assertTrue(self.fader.shown)

    def test_stay_while_typing_a_page_number(self):
        self.entry.grab_focus()
        pump(lambda: False, timeout=0.2)
        self.assertTrue(self.fader.shown)
        self.window.set_focus(None)
        self.wait_until_hidden()
        self.assertFalse(self.fader.shown)

    def test_a_clicked_button_does_not_keep_them(self):
        self.button.grab_focus()
        self.window.set_focus_visible(False)
        self.wait_until_hidden()
        self.assertFalse(self.fader.shown)

    def test_stay_under_the_pointer(self):
        pointer = mock.Mock()
        pointer.contains_pointer.return_value = True
        self.fader._pointers = [pointer]
        pump(lambda: False, timeout=0.2)
        self.assertTrue(self.fader.shown)


if __name__ == '__main__':
    unittest.main()
