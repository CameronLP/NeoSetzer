#!/usr/bin/env python3
# coding: utf-8

# Copyright (C) 2026-present Sam-Fic
# SPDX-License-Identifier: GPL-3.0-or-later

import gi
gi.require_version('Gtk', '4.0')
from gi.repository import Gio, GLib, GObject, Gtk, Pango

from setzer.app.ui_zoom import UIZoomManager
from setzer.helpers import a11y


class ModeMenu(Gtk.MenuButton):
    '''What the PDF area shows: a button with the name of the open mode.

    A menu and not icon tabs: those looked like the Editor/Split/PDF switch
    right above, and the PDF itself is what is open nearly all the time.
    '''

    __gsignals__ = {
        # Also after set_active_name(), like notify::active of a ToggleGroup.
        'mode-changed': (GObject.SignalFlags.RUN_FIRST, None, ()),
    }

    MODES = ('pdf', 'snippet', 'diff')

    def __init__(self):
        Gtk.MenuButton.__init__(self)
        self._name = 'pdf'
        self._diff_enabled = True
        self._unread = False

        self.label = Gtk.Label(ellipsize=Pango.EllipsizeMode.END)
        content = Gtk.Box(spacing=UIZoomManager.scale_px(6))
        content.append(self.label)
        content.append(Gtk.Image(icon_name='pan-down-symbolic'))
        self.set_child(content)
        self.add_css_class('flat')
        self.set_valign(Gtk.Align.CENTER)

        self._action = Gio.SimpleAction.new_stateful(
            'show', GLib.VariantType.new('s'), GLib.Variant.new_string('pdf'))
        self._action.connect(
            'activate', lambda action, name: self.set_active_name(name.get_string()))
        actions = Gio.SimpleActionGroup()
        actions.add_action(self._action)
        self.insert_action_group('preview-mode', actions)
        self._menu = Gio.Menu()
        self.set_menu_model(self._menu)
        self._update()

    def get_title(self, name):
        return {
            'pdf': _('PDF'),
            'snippet': _('TikZ Snippet'),
            'diff': _('Review Changes'),
        }[name]

    def has_mode(self, name):
        return name in self.MODES

    def get_active_name(self):
        return self._name

    def set_active_name(self, name):
        if not self.has_mode(name):
            raise ValueError(name)
        if name == self._name:
            return
        self._name = name
        self._action.set_state(GLib.Variant.new_string(name))
        self._update()
        self.emit('mode-changed')

    def set_diff_enabled(self, enabled):
        if enabled != self._diff_enabled:
            self._diff_enabled = enabled
            self._update()

    def get_diff_enabled(self):
        return self._diff_enabled

    def set_unread(self, unread):
        if unread != self._unread:
            self._unread = unread
            self._update()

    def _update(self):
        self.label.set_label(self.get_title(self._name))
        tooltip = _('Change View')
        if self._unread:
            tooltip += '\n' + _('New changes to review')
        self.set_tooltip_text(tooltip)
        a11y.label_widget(self, self.get_title(self._name) + ', ' + tooltip)
        self._menu.remove_all()
        for name in self.MODES:
            title = self.get_title(name)
            action = 'preview-mode.show::' + name
            if name == 'diff':
                if self._unread:
                    title = _('Review Changes (New)')
                if not self._diff_enabled:
                    # GTK greys out an item whose action does not exist.
                    action = 'preview-mode.unavailable'
            self._menu.append(title, action)
