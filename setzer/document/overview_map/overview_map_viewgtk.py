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

import gi
gi.require_version('Gtk', '4.0')
gi.require_version('GtkSource', '5')
from gi.repository import Gdk, GLib, Gtk, GtkSource

from setzer.app.ui_zoom import UIZoomManager
from setzer.helpers import a11y
from setzer.widgets.split_resize_handle import (
    KEYBOARD_FINE_STEP, KEYBOARD_STEP)


# Narrower than the other handles, because it covers a part of the map.
HANDLE_WIDTH = 6


class OverviewMapView(Gtk.Overlay):
    '''The map, with a transparent drag handle on its inner edge.'''

    def __init__(self, source_view):
        Gtk.Overlay.__init__(self)
        # on_resize(width, start_width, start_font_size), on_resize_done()
        # and on_reset() are set by OverviewMap.
        self.on_resize = None
        self.on_resize_done = None
        self.on_reset = None
        self._font_size = 0

        self.map = GtkSource.Map()
        self.map.set_view(source_view)
        # Taken over from the editor. The editor font is set in CSS for
        # textview.monospace and would replace the tiny font of the map.
        self.map.set_monospace(False)
        # The font-desc property only knows whole points.
        self._font_provider = Gtk.CssProvider()
        self.map.get_style_context().add_provider(
            self._font_provider, Gtk.STYLE_PROVIDER_PRIORITY_USER + 1)
        self.set_child(self.map)

        self.handle = OverviewMapResizeHandle(self)
        self.add_overlay(self.handle)

    def set_wrap(self, wrap):
        # Not taken over. Without it a long paragraph is one line in the map.
        self.map.set_wrap_mode(
            Gtk.WrapMode.WORD_CHAR if wrap else Gtk.WrapMode.NONE)

    def get_font_size(self):
        return self._font_size

    def set_font_size(self, font_size):
        if font_size == self._font_size:
            return
        self._font_size = font_size
        self._font_provider.load_from_string(
            'textview {{ font-size: {:.3f}pt; }}'.format(font_size))


class OverviewMapResizeHandle(Gtk.Box):

    def __init__(self, view):
        Gtk.Box.__init__(self)
        self._view = view
        self.set_size_request(UIZoomManager.scale_px(HANDLE_WIDTH), -1)
        # The side widget is at the end, so its start edge is next to the text.
        self.set_halign(Gtk.Align.START)
        self.set_focusable(True)
        self.set_cursor_from_name('col-resize')
        self.add_css_class('split-resize-handle')
        try:
            self.set_accessible_role(Gtk.AccessibleRole.SEPARATOR)
        except AttributeError:
            pass
        a11y.update_property(
            self, getattr(Gtk.AccessibleProperty, 'LABEL', None),
            _('Overview map width'))

        self._start = None
        self._pending_width = None
        self._moved = False
        self._tick_id = None

        drag = Gtk.GestureDrag()
        drag.set_button(1)
        drag.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        drag.connect('drag-begin', self._on_drag_begin)
        drag.connect('drag-update', self._on_drag_update)
        drag.connect('drag-end', self._on_drag_end)
        self.add_controller(drag)

        click = Gtk.GestureClick()
        click.set_button(1)
        click.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        click.connect('pressed', self._on_pressed)
        self.add_controller(click)
        # Without the group, claiming the drag would cancel the double click.
        click.group(drag)

        key = Gtk.EventControllerKey()
        key.connect('key-pressed', self._on_key_pressed)
        self.add_controller(key)

    @staticmethod
    def _pointer_surface_x(gesture):
        # The handle moves with the edge, so the offsets of GtkGestureDrag
        # are unusable. Surface coordinates only depend on the pointer.
        event = gesture.get_current_event()
        position = event.get_position() if event is not None else None
        if not position or not position[0]:
            return None
        return position[1]

    def _outwards(self, offset):
        '''Turn a movement to the right into a change of the width.'''
        if self.get_direction() == Gtk.TextDirection.RTL:
            return offset
        return -offset

    def _on_drag_begin(self, gesture, start_x, start_y):
        pointer_x = self._pointer_surface_x(gesture)
        if pointer_x is None:
            gesture.set_state(Gtk.EventSequenceState.DENIED)
            return
        self._start = (pointer_x, self._view.map.get_width(),
                       self._view.get_font_size())
        self._moved = False
        gesture.set_state(Gtk.EventSequenceState.CLAIMED)

    def _on_drag_update(self, gesture, offset_x, offset_y):
        if self._start is None:
            return
        pointer_x = self._pointer_surface_x(gesture)
        if pointer_x is None:
            return
        offset = pointer_x - self._start[0]
        if offset == 0 and not self._moved:
            return
        self._moved = True
        # Events can come faster than frames, so apply one width per frame.
        self._pending_width = self._start[1] + self._outwards(offset)
        if self._tick_id is None:
            self._tick_id = self.add_tick_callback(self._on_tick)

    def _on_tick(self, widget, frame_clock):
        self._tick_id = None
        self._apply_pending_width()
        return GLib.SOURCE_REMOVE

    def _apply_pending_width(self):
        width = self._pending_width
        self._pending_width = None
        if width is not None and self._start is not None:
            self._view.on_resize(width, self._start[1], self._start[2])

    def _on_drag_end(self, gesture, offset_x, offset_y):
        if self._tick_id is not None:
            self.remove_tick_callback(self._tick_id)
            self._tick_id = None
        self._apply_pending_width()
        moved = self._moved
        self._start = None
        self._moved = False
        if moved:
            self._view.on_resize_done()

    def _on_pressed(self, gesture, n_press, x, y):
        if n_press == 2:
            self._view.on_reset()

    def _on_key_pressed(self, controller, keyval, keycode, state):
        if keyval not in (Gdk.KEY_Left, Gdk.KEY_Right):
            return False
        step = UIZoomManager.scale_px(
            KEYBOARD_FINE_STEP
            if state & Gdk.ModifierType.SHIFT_MASK else KEYBOARD_STEP)
        width = self._view.map.get_width()
        self._view.on_resize(
            width + self._outwards(step if keyval == Gdk.KEY_Right else -step),
            width, self._view.get_font_size())
        self._view.on_resize_done()
        return True
