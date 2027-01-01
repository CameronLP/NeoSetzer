#!/usr/bin/env python3
# Copyright (C) 2026-present Sam-Fic
# SPDX-License-Identifier: GPL-3.0-or-later
"""The overview map only exists while its setting is on."""

import builtins
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import setzer.document.overview_map.overview_map as overview_map

builtins._ = getattr(builtins, '_', lambda text: text)


class FakeSettings:

    def __init__(self, **values):
        self.values = values
        self.callbacks = []

    def get_value(self, section, item):
        return self.values[item]

    def set_value(self, section, item, value):
        self.values[item] = value
        for callback in list(self.callbacks):
            callback(self, (section, item, value))

    def connect(self, change_code, callback):
        self.callbacks.append(callback)

    def disconnect(self, change_code, callback):
        self.callbacks.remove(callback)


class OverviewMapTest(unittest.TestCase):

    def setUp(self):
        # No real widgets, so that the test runs without a display.
        self.create = Mock(side_effect=lambda source_view: Mock())
        patcher = patch.object(
            overview_map, 'overview_map_view',
            SimpleNamespace(OverviewMapView=self.create))
        patcher.start()
        self.addCleanup(patcher.stop)
        self.settings = FakeSettings(
            show_overview_map=False, enable_line_wrapping=False,
            overview_map_font_size=1.0)
        self.document_view = Mock()
        self.document = SimpleNamespace(
            view=self.document_view, settings=self.settings,
            connect=Mock(), disconnect=Mock())

    def create_shown(self):
        self.settings.values['show_overview_map'] = True
        return overview_map.OverviewMap(self.document)

    def test_off_creates_nothing(self):
        overview_map.OverviewMap(self.document)
        self.create.assert_not_called()
        self.document_view.set_side_widget.assert_not_called()

    def test_setting_adds_and_removes_the_map(self):
        overview = overview_map.OverviewMap(self.document)
        self.settings.set_value('preferences', 'show_overview_map', True)
        self.create.assert_called_once_with(self.document_view.source_view)
        self.document_view.set_side_widget.assert_called_once_with(overview.view)
        self.settings.set_value('preferences', 'show_overview_map', False)
        self.document_view.set_side_widget.assert_called_with(None)
        self.assertIsNone(overview.view)

    def test_map_wraps_like_the_editor(self):
        overview = self.create_shown()
        overview.view.set_wrap.assert_called_with(False)
        self.settings.set_value('preferences', 'enable_line_wrapping', True)
        overview.view.set_wrap.assert_called_with(True)
        self.create.assert_called_once()

    def test_drag_is_saved_once_and_reaches_the_other_maps(self):
        dragged = self.create_shown()
        other = overview_map.OverviewMap(self.document)
        dragged.view.on_resize(87, 58, 1.0)
        dragged.view.on_resize(116, 58, 1.0)
        dragged.view.set_font_size.assert_called_with(2.0)
        other.view.set_font_size.assert_called_with(1.0)
        self.assertEqual(self.settings.values['overview_map_font_size'], 1.0)
        dragged.view.on_resize_done()
        self.assertEqual(self.settings.values['overview_map_font_size'], 2.0)
        other.view.set_font_size.assert_called_with(2.0)

    def test_reset(self):
        self.settings.values['overview_map_font_size'] = 3.0
        overview = self.create_shown()
        overview.view.on_reset()
        self.assertEqual(self.settings.values['overview_map_font_size'], 1.0)

    def test_width_is_limited(self):
        size = overview_map.font_size_for_width
        self.assertEqual(size(-20, 58, 1.0), overview_map.MINIMUM_FONT_SIZE)
        self.assertEqual(size(5000, 58, 1.0), overview_map.MAXIMUM_FONT_SIZE)
        self.assertEqual(size(100, 0, 1.5), 1.5)

    def test_marks_are_followed_while_shown(self):
        overview = self.create_shown()
        view = overview.view
        codes = ['build_diagnostics_changed', 'git_marks_changed',
                 'todo_marks_changed']
        self.assertEqual(
            [call.args[0] for call in self.document.connect.mock_calls], codes)
        overview.on_marks_changed(self.document)
        view.queue_draw_marks.assert_called_once_with()
        overview.shutdown()
        self.assertEqual(self.document.disconnect.mock_calls,
                         self.document.connect.mock_calls)
        view.shutdown.assert_called_once_with()

    def test_line_marks(self):
        git = {'added': {1, 2, 3}, 'modified': {5}, 'deleted_after': {7},
               'degraded': False}
        self.assertEqual(
            overview_map.get_line_marks(
                git, {2, 3, 5, 6}, {2, 9}, {2, 3}, 2, 8),
            [(2, 'error'), (3, 'warning'), (5, 'todo'), (6, 'todo'),
             (7, 'deleted')])

    def test_line_marks_without_git(self):
        self.assertEqual(
            overview_map.get_line_marks(None, set(), {1}, set(), 1, 3),
            [(1, 'error')])
        self.assertEqual(
            overview_map.get_line_marks('untracked', set(), {1}, set(), 1, 2),
            [(1, 'error'), (2, 'added')])

    def test_shutdown_lets_go_of_settings_and_map(self):
        overview = self.create_shown()
        overview.shutdown()
        self.assertEqual(self.settings.callbacks, [])
        self.assertIsNone(overview.view)



class ScrollDragTest(unittest.TestCase):
    '''Dragging the shaded area reaches both ends of the file.'''

    MAP_HEIGHT = 1000
    PAGE = 1000

    def drag(self, grab, content, slider, distance=10000):
        '''Drag from grab (0..1) of the shaded area; gives the position.'''
        from setzer.document.overview_map.overview_map_viewgtk import (
            OverviewMapView)
        value = []
        adjustment = SimpleNamespace(
            get_lower=lambda: 0, get_upper=lambda: content,
            get_page_size=lambda: self.PAGE, set_value=value.append)
        view = SimpleNamespace(
            get_height=lambda: self.MAP_HEIGHT,
            _source_view=SimpleNamespace(get_vadjustment=lambda: adjustment),
            _get_slider_area=lambda: (0, slider), _scroll_drag_moved=False)
        start = grab * slider
        view._slider_grab = OverviewMapView._get_slider_grab(view, start)
        gesture = SimpleNamespace(get_start_point=lambda: (True, 5, start))
        # The pointer stops at the lower edge of the map.
        OverviewMapView._on_scroll_drag_update(
            view, gesture, 0, min(distance, self.MAP_HEIGHT - start))
        return value[0] / (content - self.PAGE) if value else None

    def test_end_is_reached_wherever_the_slider_is_grabbed(self):
        for content, slider in ((40000, 190), (1500, 190)):
            for grab in (0, 0.5, 0.95, 1):
                self.assertEqual(self.drag(grab, content, slider), 1)

    def test_slider_follows_the_pointer(self):
        # It can go 1000 - 200 points.
        self.assertAlmostEqual(self.drag(0.9, 40000, 200, 80), 0.1)

    def test_nothing_to_scroll_or_only_a_click(self):
        self.assertIsNone(self.drag(0.5, 900, 200))
        self.assertIsNone(self.drag(0.5, 40000, 200, 3))



class ScaledMapTest(unittest.TestCase):
    '''The map is laid out at the size of the editor and drawn smaller.'''

    def setUp(self):
        import gi
        gi.require_version('Gtk', '4.0')
        gi.require_version('GtkSource', '5')
        from gi.repository import GLib, Gtk, GtkSource
        if not Gtk.init_check():
            self.skipTest('needs a display')
        from setzer.app.font_manager import FontManager
        from setzer.document.overview_map.overview_map_viewgtk import (
            OverviewMapView)
        self.GLib, self.Gtk = GLib, Gtk
        for name, value in (('font_string', 'monospace 12'), ('_font_desc', None)):
            patcher = patch.object(FontManager, name, value, create=True)
            patcher.start()
            self.addCleanup(patcher.stop)
        get_font_desc = patch.object(
            FontManager, 'get_font_desc', lambda: SimpleNamespace(
                get_size=lambda: 12 * 1024))
        get_font_desc.start()
        self.addCleanup(get_font_desc.stop)
        buffer = GtkSource.Buffer()
        buffer.set_text('\n'.join('line %d' % i for i in range(400)))
        self.source_view = GtkSource.View(buffer=buffer, hexpand=True)
        # The map follows the adjustments of the scrolled window.
        scrolled_window = Gtk.ScrolledWindow(
            child=self.source_view, hexpand=True)
        self.view = OverviewMapView(self.source_view)
        self.addCleanup(self.view.shutdown)
        box = Gtk.Box()
        box.append(scrolled_window)
        box.append(self.view)
        window = Gtk.Window(default_width=700, default_height=500, child=box)
        self.addCleanup(window.destroy)
        self.view.set_font_size(1.5)
        window.present()
        self.pump()

    def pump(self):
        loop = self.GLib.MainLoop()
        self.GLib.timeout_add(200, loop.quit)
        loop.run()

    def test_size_follows_the_scale(self):
        self.assertEqual(self.view.scaled_map.scale, 1.5 / 12)
        width = self.view.get_width()
        self.assertAlmostEqual(self.view.map.get_width() / 8, width, delta=1)
        self.view.set_font_size(3.0)
        self.pump()
        self.assertAlmostEqual(self.view.get_width(), width * 2, delta=8)

    def test_slider_and_click_use_sizes_on_the_screen(self):
        height = self.view.get_height()
        top, slider = self.view._get_slider_area()
        self.assertEqual(top, 0)
        self.assertLess(slider, height / 2)
        self.view._jump_to(height * 0.5)
        # Scrolling is animated.
        self.pump()
        self.pump()
        visible = self.source_view.get_visible_rect()
        middle = self.source_view.get_line_at_y(
            visible.y + visible.height // 2)[0].get_line()
        self.assertGreater(middle, 20)
        top, slider = self.view._get_slider_area()
        self.assertGreater(top, 0)
        self.assertLessEqual(top + slider, height + 1)


class OverviewMapMenuTest(unittest.TestCase):
    '''"Show Overview Map" in the right-click menu of the editor.'''

    def setUp(self):
        from gi.repository import Gio, GLib
        from setzer.workspace.actions.actions import Actions
        self.settings = FakeSettings(show_overview_map=False)
        self.action = Gio.SimpleAction.new_stateful(
            'toggle-overview-map', None, GLib.Variant.new_boolean(False))
        self.actions = SimpleNamespace(
            settings=self.settings, actions={'toggle-overview-map': self.action})
        self.action.connect('activate', lambda action, parameter:
                            Actions.toggle_overview_map(self.actions, action))
        self.settings.connect('settings_changed', lambda settings, parameter:
                              Actions.on_overview_map_setting_changed(
                                  self.actions, settings, parameter))

    def test_menu_switches_the_map_and_the_check_mark(self):
        for shown in (True, False):
            self.action.activate(None)
            self.assertEqual(self.settings.values['show_overview_map'], shown)
            self.assertEqual(self.action.get_state().get_boolean(), shown)

    def test_check_mark_follows_the_preferences(self):
        self.settings.set_value('preferences', 'show_overview_map', True)
        self.assertTrue(self.action.get_state().get_boolean())


if __name__ == '__main__':
    unittest.main()
