#!/usr/bin/env python3
# coding: utf-8

# Copyright (C) 2026-present Sam-Fic
# SPDX-License-Identifier: GPL-3.0-or-later

import gi
gi.require_version('Gtk', '4.0')
gi.require_version('Adw', '1')
from gi.repository import Gtk

from setzer.helpers import a11y, animation_prefs
from setzer.widgets.search_entry.search_entry import SearchEntry
from setzer.workspace.sidebar.sidebar_viewgtk import build_panel_switch_group
from setzer.workspace.sidebar.sidebar_viewgtk import (
    build_drag_area, build_tab_row, build_title_row)


class FilesPage(Gtk.Box):
    '''Sidebar page with the files of the project.

    Same rows as the other pages: search and the name, then the page tabs.
    The list below shows its own empty state.
    '''

    def __init__(self, files_view):
        Gtk.Box.__init__(self, orientation=Gtk.Orientation.VERTICAL)
        self.files_view = files_view

        self.search_button = Gtk.ToggleButton()
        self.search_button.set_icon_name('edit-find-symbolic')
        self.search_button.add_css_class('flat')
        self.search_button.set_tooltip_text(_('Search Files'))
        self.search_button.update_property(
            [Gtk.AccessibleProperty.LABEL], [_('Search Files')])
        self.toolbar = build_title_row('files', self.search_button)
        self.filter_button = Gtk.MenuButton(
            icon_name='filter-symbolic', menu_model=files_view.filter_menu)
        self.filter_button.add_css_class('flat')
        self.filter_button.set_tooltip_text(_('Filter'))
        a11y.label_widget(self.filter_button, _('Filter'))
        self.filter_button.insert_action_group('filter', files_view.filter_actions)
        self.toolbar.end_box.append(self.filter_button)
        self.append(build_drag_area(self.toolbar))

        self.switch_group = build_panel_switch_group()
        self.tab_toolbar = build_tab_row(self.switch_group)
        self.append(build_drag_area(self.tab_toolbar))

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

        files_view.on_filter_changed = self._sync_title
        self._sync_title()
        files_view.set_vexpand(True)
        self.append(files_view)

        self.search_button.connect('toggled', self.on_search_button_toggled)
        self.search_entry.connect('stop-search', self.on_search_stopped)
        self.search_entry.connect('changed', self.on_search_changed)

    def _sync_title(self):
        # The folder, or that not all files are shown.
        self.toolbar.title.set_subtitle(self.files_view.filter_text)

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
