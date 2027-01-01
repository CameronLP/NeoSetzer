#!/usr/bin/env python3
# coding: utf-8

# Copyright (C) 2026-present Sam-Fic
# SPDX-License-Identifier: GPL-3.0-or-later

import gi
gi.require_version('Gtk', '4.0')
from gi.repository import Gio, GLib, GObject, Gtk, Pango

from setzer.app.ui_zoom import UIZoomManager
from setzer.helpers import a11y


class ModeSwitch(Gtk.Box):
    '''What the PDF area shows: a menu for PDF or TikZ, and a Review button.

    Reviewing is a button of its own: it shows the same PDF, with the changes
    marked in it. The menu is only there when there is something to choose,
    so not in a document without TikZ pictures.
    '''

    __gsignals__ = {
        # Also after set_active_name(), like notify::active of a ToggleGroup.
        'mode-changed': (GObject.SignalFlags.RUN_FIRST, None, ()),
    }

    MODES = ('pdf', 'snippet', 'diff')

    def __init__(self):
        Gtk.Box.__init__(self, spacing=UIZoomManager.scale_px(6))
        self.set_valign(Gtk.Align.CENTER)
        self._name = 'pdf'
        self._has_tikz = False

        self._action = Gio.SimpleAction.new_stateful(
            'show', GLib.VariantType.new('s'), GLib.Variant.new_string('pdf'))
        self._action.connect(
            'activate', lambda action, name: self.set_active_name(name.get_string()))
        actions = Gio.SimpleActionGroup()
        actions.add_action(self._action)
        self.insert_action_group('preview-mode', actions)

        menu = Gio.Menu()
        for name in ('pdf', 'snippet'):
            menu.append(self._get_title(name), 'preview-mode.show::' + name)
        self.menu_label = Gtk.Label(ellipsize=Pango.EllipsizeMode.END)
        content = Gtk.Box(spacing=UIZoomManager.scale_px(6))
        content.append(self.menu_label)
        content.append(Gtk.Image(icon_name='pan-down-symbolic'))
        self.menu_button = Gtk.MenuButton(child=content, menu_model=menu)
        self.menu_button.add_css_class('flat')
        self.menu_button.set_tooltip_text(_('Change View'))
        self.append(self.menu_button)

        self.review_button = Gtk.ToggleButton(label=_('Review'))
        # Toolbars make buttons flat; a lone word would look like a label.
        self.review_button.add_css_class('raised')
        self.review_button.connect('toggled', self._on_review_toggled)
        # A dot in the corner: there are changes that nobody has looked at.
        self.badge = Gtk.Box()
        self.badge.set_halign(Gtk.Align.END)
        self.badge.set_valign(Gtk.Align.START)
        self.badge.set_can_target(False)
        self.badge.add_css_class('diff-unread-badge')
        overlay = Gtk.Overlay(child=self.review_button)
        overlay.add_overlay(self.badge)
        self.append(overlay)

        self.set_unread(False)
        self._update()

    @staticmethod
    def _get_title(name):
        return {'pdf': _('PDF'), 'snippet': _('TikZ Snippet')}[name]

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
        self._update()
        self.emit('mode-changed')

    def set_has_tikz(self, has_tikz):
        self._has_tikz = has_tikz
        self._update()

    def set_review_enabled(self, enabled):
        self.review_button.set_sensitive(enabled)

    def set_unread(self, unread):
        self.badge.set_visible(unread)
        tooltip = _('Review Changes')
        if unread:
            tooltip = _('Review Changes (New)')
        self.review_button.set_tooltip_text(tooltip)
        a11y.label_widget(self.review_button, tooltip)

    def _on_review_toggled(self, button):
        if button.get_active() != (self._name == 'diff'):
            self.set_active_name('diff' if button.get_active() else 'pdf')

    def _update(self):
        in_menu = 'snippet' if self._name == 'snippet' else 'pdf'
        self._action.set_state(GLib.Variant.new_string(in_menu))
        title = self._get_title(in_menu)
        self.menu_label.set_label(title)
        a11y.label_widget(self.menu_button, title + ', ' + _('Change View'))
        # The command palette opens the TikZ view in any document. The menu
        # is then the way back.
        self.menu_button.set_visible(self._has_tikz or self._name == 'snippet')
        self.review_button.set_active(self._name == 'diff')
