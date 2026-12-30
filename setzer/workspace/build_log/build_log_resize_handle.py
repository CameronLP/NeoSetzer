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

'''Transparent drag handle on the top edge of the build log panel.

Adw.BottomSheet has no resizable edge. This is the vertical counterpart of
SplitResizeHandle: it only reports the requested height, BuildLogPlacement
decides what is applied and saved. The drag handle built into the sheet can
only close it, and makes the header bar 36px taller.
'''

import gi
gi.require_version('Gtk', '4.0')
from gi.repository import Gdk, Gtk

from setzer.app.ui_zoom import UIZoomManager
from setzer.helpers import a11y
from setzer.widgets.split_resize_handle import (
    HANDLE_WIDTH, KEYBOARD_FINE_STEP, KEYBOARD_STEP)


class BuildLogResizeHandle(Gtk.Box):

    def __init__(self, get_height):
        Gtk.Box.__init__(self)
        self.set_size_request(-1, UIZoomManager.scale_px(HANDLE_WIDTH))
        self.set_valign(Gtk.Align.START)
        self.set_hexpand(True)
        self.set_can_focus(True)
        self.set_focusable(True)
        self.set_cursor_from_name('row-resize')
        self.add_css_class('split-resize-handle')
        try:
            self.set_accessible_role(Gtk.AccessibleRole.SEPARATOR)
        except AttributeError:
            pass
        a11y.update_property(
            self, getattr(Gtk.AccessibleProperty, 'LABEL', None), _('Build Log'))

        self._get_height = get_height
        # on_resize(height), on_resize_done() and on_reset() are set by
        # BuildLogPlacement.
        self.on_resize = None
        self.on_resize_done = None
        self.on_reset = None
        self._start_y = None
        self._start_height = 0
        self._moved = False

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
    def _pointer_surface_y(gesture):
        # The handle moves with the edge, so the offsets of GtkGestureDrag
        # are unusable. Surface coordinates only depend on the pointer.
        event = gesture.get_current_event()
        position = event.get_position() if event is not None else None
        if not position or not position[0]:
            return None
        return position[2]

    def _on_drag_begin(self, gesture, start_x, start_y):
        self._start_y = self._pointer_surface_y(gesture)
        if self._start_y is None:
            gesture.set_state(Gtk.EventSequenceState.DENIED)
            return
        self._start_height = self._get_height()
        self._moved = False
        # Also keeps the swipe-to-close gesture of the sheet out of the way.
        gesture.set_state(Gtk.EventSequenceState.CLAIMED)

    def _on_drag_update(self, gesture, offset_x, offset_y):
        if self._start_y is None:
            return
        pointer_y = self._pointer_surface_y(gesture)
        if pointer_y is None:
            return
        delta = self._start_y - pointer_y
        # A plain click must not turn the automatic height into a fixed one.
        if delta == 0 and not self._moved:
            return
        self._moved = True
        if self.on_resize is not None:
            self.on_resize(self._start_height + delta)

    def _on_drag_end(self, gesture, offset_x, offset_y):
        moved = self._moved
        self._start_y = None
        self._moved = False
        if moved and self.on_resize_done is not None:
            self.on_resize_done()

    def _on_pressed(self, gesture, n_press, x, y):
        if n_press == 2 and self.on_reset is not None:
            self.on_reset()

    def _on_key_pressed(self, controller, keyval, keycode, state):
        if keyval not in (Gdk.KEY_Up, Gdk.KEY_Down):
            return False
        step = UIZoomManager.scale_px(
            KEYBOARD_FINE_STEP
            if state & Gdk.ModifierType.SHIFT_MASK else KEYBOARD_STEP)
        if keyval == Gdk.KEY_Down:
            step = -step
        if self.on_resize is not None:
            self.on_resize(self._get_height() + step)
        if self.on_resize_done is not None:
            self.on_resize_done()
        return True
