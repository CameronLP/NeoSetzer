#!/usr/bin/env python3
# coding: utf-8

# Copyright (C) 2026-present Sam-Fic
# SPDX-License-Identifier: GPL-3.0-or-later

import gi
gi.require_version('Gtk', '4.0')
from gi.repository import GLib, Gtk

from setzer.helpers import animation_prefs


class ControlsFader(object):
    '''Fades controls that float above the page out while they are not used.

    They come back when the pointer moves over ``host``, on scrolling and when
    they get the keyboard focus, and stay while they are being used.
    '''

    DELAY = 2000
    FADE_TIME = 250

    def __init__(self, host, controls):
        self.host = host
        self.controls = controls
        self.shown = True
        self._timeout_id = None
        self._position = None

        motion = Gtk.EventControllerMotion()
        motion.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        motion.connect('enter', self._on_motion)
        motion.connect('motion', self._on_motion)
        host.add_controller(motion)

        scroll = Gtk.EventControllerScroll.new(
            Gtk.EventControllerScrollFlags.BOTH_AXES)
        scroll.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        scroll.connect('scroll', self._on_scroll)
        host.add_controller(scroll)

        self._pointers = []
        for control in controls:
            pointer = Gtk.EventControllerMotion()
            control.add_controller(pointer)
            self._pointers.append(pointer)
            focus = Gtk.EventControllerFocus()
            focus.connect('enter', lambda controller: self.show())
            control.add_controller(focus)

        host.connect('map', lambda widget: self.show())
        host.connect('unmap', lambda widget: self._stop_timeout())

    def show(self):
        if not self.shown:
            self.shown = True
            self._fade_to(1.0)
        self._stop_timeout()
        self._timeout_id = GLib.timeout_add(self.DELAY, self._on_timeout)

    def _hide(self):
        self.shown = False
        self._fade_to(0.0)

    def _fade_to(self, opacity):
        for control in self.controls:
            # Nothing that cannot be seen should react to a click.
            control.set_can_target(self.shown)
            animation_prefs.fade_widget(control, opacity, self.FADE_TIME)

    def _on_motion(self, controller, x, y):
        # GTK also sends this when something moves under a resting pointer.
        if (x, y) != self._position:
            self._position = (x, y)
            self.show()

    def _on_scroll(self, controller, dx, dy):
        self.show()
        return False

    def _on_timeout(self):
        if self._is_in_use():
            return True
        self._timeout_id = None
        self._hide()
        return False

    def _is_in_use(self):
        if any(pointer.contains_pointer() for pointer in self._pointers):
            return True
        root = self.host.get_root()
        focus = root.get_focus() if root is not None else None
        if focus is None:
            return False
        # A clicked button keeps the focus, but is not in use any more. An
        # entry, the open zoom menu or keyboard navigation are.
        if not (isinstance(focus, Gtk.Text)
                or focus.get_ancestor(Gtk.Popover) is not None
                or root.get_focus_visible()):
            return False
        return any(focus is control or focus.is_ancestor(control)
                   for control in self.controls)

    def _stop_timeout(self):
        if self._timeout_id is not None:
            GLib.source_remove(self._timeout_id)
            self._timeout_id = None
