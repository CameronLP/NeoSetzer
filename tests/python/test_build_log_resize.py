#!/usr/bin/env python3
# coding: utf-8

# Copyright (C) 2026-present Sam-Fic
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with this program. If not, see <http://www.gnu.org/licenses/>.

'''The build log can be resized by dragging its top edge.

Uses the real panel in a real Adw.BottomSheet; skipped without a display.
'''

import builtins
import os
import sys
import unittest
from types import SimpleNamespace
from unittest import mock

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, REPO)

if not hasattr(builtins, '_'):
    builtins._ = lambda text: text

import gi
gi.require_version('Gtk', '4.0')
gi.require_version('Adw', '1')
from gi.repository import Adw, Gdk, GLib, Gtk

gtk_ready = Gdk.Display.get_default() is not None
if gtk_ready:
    Adw.init()


class FakeGesture:
    '''A drag gesture whose pointer position is set by the test.'''

    def __init__(self):
        self.y = 500.0
        self.state = None

    def get_current_event(self):
        return SimpleNamespace(get_position=lambda: (True, 10.0, self.y))

    def set_state(self, state):
        self.state = state


@unittest.skipUnless(gtk_ready, 'needs a display')
class BuildLogResizeTest(unittest.TestCase):

    def setUp(self):
        from setzer.workspace.build_log import build_log_placement
        from setzer.workspace.build_log.build_log_panel import configure_host
        from setzer.workspace.build_log.build_log_panel_viewgtk import (
            BuildLogPanelView)

        self.saved = {'build_log_height_fraction': 0}
        self.workspace = SimpleNamespace(
            connect=lambda *args: None,
            settings=SimpleNamespace(
                get_value=lambda section, key: self.saved[key],
                set_value=lambda section, key, value:
                    self.saved.__setitem__(key, value)))
        locator = mock.patch.object(
            build_log_placement.ServiceLocator, 'get_workspace',
            return_value=self.workspace)
        locator.start()
        self.addCleanup(locator.stop)

        self.view = BuildLogPanelView(None)
        self.host = Adw.BottomSheet()
        configure_host(self.host)
        self.host.set_content(Gtk.Box())
        self.host.set_sheet(self.view)
        # The sheet opens with a spring: its first heights are a bit too large.
        settings = Gtk.Settings.get_default()
        self.addCleanup(settings.set_property, 'gtk-enable-animations',
                        settings.get_property('gtk-enable-animations'))
        settings.set_property('gtk-enable-animations', False)
        self.window = Gtk.Window(default_width=600, default_height=800)
        self.window.set_child(self.host)
        self.addCleanup(self.window.destroy)
        self.placement = self.make_placement(build_log_placement)
        self.window.present()
        self.host.set_open(True)
        self.settle()

    def make_placement(self, module):
        placement = module.BuildLogPlacement.__new__(module.BuildLogPlacement)
        placement._last_budget = None
        placement._height_fraction = 0
        placement._workspace_signals_connected = False
        placement.refresh = placement.update_height_budget
        placement.attach_panel(SimpleNamespace(
            view=self.view, host=self.host,
            set_max_content_height=self.view.set_max_content_height,
            set_fixed_content_height=self.view.set_fixed_content_height))
        return placement

    def settle(self, milliseconds=250):
        loop = GLib.MainLoop()
        GLib.timeout_add(milliseconds, loop.quit)
        loop.run()
        # Displays without a viewer (broadway) never draw a new frame.
        self.host.allocate(
            self.host.get_width(), self.host.get_height(), -1, None)

    def drag(self, *distances):
        '''Drag upwards by each total distance in turn, then let go.'''
        handle, gesture = self.view.resize_handle, FakeGesture()
        handle._on_drag_begin(gesture, 0, 0)
        self.assertEqual(gesture.state, Gtk.EventSequenceState.CLAIMED)
        for distance in distances:
            gesture.y = 500.0 - distance
            handle._on_drag_update(gesture, 0, 0)
            self.settle(60)
        handle._on_drag_end(gesture, 0, 0)
        self.settle()

    def height(self):
        return self.view.scroller.get_height()

    def test_edge_follows_the_pointer_both_ways(self):
        start = self.height()
        self.drag(20, 60, 100)
        self.assertAlmostEqual(self.height(), start + 100, delta=1)
        self.drag(-30, -80)
        self.assertAlmostEqual(self.height(), start + 20, delta=1)

    def test_handle_is_on_the_top_edge(self):
        handle = self.view.resize_handle
        ok, bounds = handle.compute_bounds(self.view)
        self.assertTrue(ok)
        self.assertEqual(bounds.get_y(), 0)
        self.assertEqual(bounds.get_width(), self.view.get_width())
        picked = self.view.pick(
            self.view.get_width() / 2, 2, Gtk.PickFlags.DEFAULT)
        self.assertIs(picked, handle)

    def test_height_is_saved_and_restored(self):
        from setzer.workspace.build_log import build_log_placement
        self.drag(100)
        height = self.height()
        self.assertGreater(self.saved['build_log_height_fraction'], 0)
        self.view.set_fixed_content_height(None)
        self.settle()
        self.assertNotAlmostEqual(self.height(), height, delta=1)
        self.make_placement(build_log_placement)
        self.settle()
        self.assertAlmostEqual(self.height(), height, delta=1)

    def test_click_without_moving_keeps_the_automatic_height(self):
        self.drag(0)
        self.assertEqual(self.saved['build_log_height_fraction'], 0)

    def test_double_click_returns_to_the_automatic_height(self):
        start = self.height()
        self.drag(100)
        self.view.resize_handle._on_pressed(None, 2, 0, 0)
        self.settle()
        self.assertEqual(self.height(), start)
        self.assertEqual(self.saved['build_log_height_fraction'], 0)

    def test_arrow_keys_resize(self):
        start = self.height()
        press = self.view.resize_handle._on_key_pressed
        self.assertTrue(press(None, Gdk.KEY_Up, 0, 0))
        self.settle()
        self.assertGreater(self.height(), start)
        self.assertGreater(self.saved['build_log_height_fraction'], 0)
        self.assertFalse(press(None, Gdk.KEY_Left, 0, 0))

    def test_tall_log_does_not_stop_the_window_from_shrinking(self):
        minimum = self.host.measure(Gtk.Orientation.VERTICAL, -1)[0]
        self.drag(5000)
        self.assertLessEqual(self.view.get_height(), self.host.get_height())
        self.assertEqual(
            self.host.measure(Gtk.Orientation.VERTICAL, -1)[0], minimum)


if __name__ == '__main__':
    unittest.main()
