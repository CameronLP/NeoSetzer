#!/usr/bin/env python3
# coding: utf-8

# Copyright (C) 2026-present Sam-Fic
# SPDX-License-Identifier: GPL-3.0-or-later

import gi
gi.require_version('Gtk', '4.0')
gi.require_version('Adw', '1')
from gi.repository import Gtk

from setzer.app.ui_zoom import UIZoomManager
from setzer.helpers import animation_prefs
from setzer.widgets.search_entry.search_entry import SearchEntry
from setzer.workspace.sidebar.sidebar_viewgtk import build_panel_switch_group
from setzer.workspace.sidebar.sidebar_viewgtk import name_panel_tabs


class FilesPage(Gtk.Box):
    '''Sidebar page with the files of the project.

    Same first row as the other pages: search on the left, the page switcher
    on the right. The list below shows its own empty state.
    '''

    def __init__(self, files_view):
        Gtk.Box.__init__(self, orientation=Gtk.Orientation.VERTICAL)
        self.files_view = files_view

        self.toolbar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL,
                               spacing=UIZoomManager.scale_px(6))
        self.toolbar.add_css_class('sidebar-toolbar')

        self.search_button = Gtk.ToggleButton()
        self.search_button.set_icon_name('edit-find-symbolic')
        self.search_button.add_css_class('flat')
        self.search_button.set_tooltip_text(_('Search Files'))
        self.search_button.update_property(
            [Gtk.AccessibleProperty.LABEL], [_('Search Files')])
        self.toolbar.append(self.search_button)

        spacer = Gtk.Box()
        spacer.set_hexpand(True)
        self.toolbar.append(spacer)

        self.switch_group = build_panel_switch_group()
        self.toolbar.append(name_panel_tabs(self.switch_group))

        # The empty part of the row moves the window, like a title bar.
        toolbar_handle = Gtk.WindowHandle()
        toolbar_handle.set_child(self.toolbar)
        self.append(toolbar_handle)

        self.search_entry = SearchEntry()
        self.search_entry.set_hexpand(True)
        search_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        search_box.add_css_class('sidebar-search-bar')
        search_box.append(self.search_entry)
        self.search_revealer = Gtk.Revealer()
        animation_prefs.set_transition(
            self.search_revealer, Gtk.RevealerTransitionType.SLIDE_DOWN, 250)
        self.search_revealer.set_child(search_box)
        self.append(self.search_revealer)

        files_view.set_vexpand(True)
        self.append(files_view)

        self.search_button.connect('toggled', self.on_search_button_toggled)
        self.search_entry.connect('stop-search', self.on_search_stopped)
        self.search_entry.connect('changed', self.on_search_changed)

    def on_search_button_toggled(self, button):
        active = button.get_active()
        self.search_entry.set_text('')
        self.search_revealer.set_reveal_child(active)
        if active:
            self.search_entry.grab_focus()

    def on_search_stopped(self, entry):
        self.search_button.set_active(False)

    def on_search_changed(self, entry):
        self.files_view.filter_items(entry.get_text())
