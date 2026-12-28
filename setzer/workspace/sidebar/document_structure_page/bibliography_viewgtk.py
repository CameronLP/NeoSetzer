#!/usr/bin/env python3
# coding: utf-8

# Copyright (C) 2026-present Sam-Fic
# SPDX-License-Identifier: GPL-3.0-or-later

from collections import Counter

import gi
gi.require_version('Gtk', '4.0')
gi.require_version('Adw', '1')
from gi.repository import Adw, Gdk, Gio, Gtk

import setzer.workspace.sidebar.document_structure_page.sidebar_list_viewgtk as sidebar_list_view
from setzer.app.service_locator import ServiceLocator
from setzer.helpers import a11y

_ACTIONS = ('bibliography-ctx-insert', 'bibliography-ctx-copy-key',
            'bibliography-ctx-show')


class BibliographySectionView(sidebar_list_view.SidebarListView):

    def __init__(self, model):
        sidebar_list_view.SidebarListView.__init__(self, model)
        self.set_placeholder_info(
            'library-symbolic',
            _('No Bibliography'),
            _('Add \\bibliography{...} or \\addbibresource{...} to see your sources here')
        )
        # Search in everything that is known of an entry, not only in what
        # the row has room for.
        self._words = list()
        self._filter = Gtk.CustomFilter.new(self._matches)
        self.sidebar.set_filter(self._filter)

        # Cited or unused: one of them at a time, as the second group would
        # be out of sight below a long first one.
        self.group_switch = Adw.ToggleGroup()
        self.group_switch.set_homogeneous(True)
        self.group_switch.set_hexpand(True)
        for name in ('cited', 'unused'):
            self.group_switch.add(Adw.Toggle(name=name))
        self.group_switch.connect('notify::active', self._on_group_changed)
        self.group_bar = Gtk.Box()
        self.group_bar.add_css_class('sidebar-toolbar')
        self.group_bar.add_css_class('subview-row')
        self.group_bar.append(self.group_switch)
        self.group_bar.set_visible(False)
        self.header_box.append(self.group_bar)

        self._ctx_entry = None
        self.sidebar.set_menu_model(self._build_menu_model())
        self._register_context_actions()

    def _matches(self, item):
        if not hasattr(item, 'item_data'):
            return True
        if self.group_bar.get_visible() and (
                item.group != self.group_switch.get_active_name()):
            return False
        return self._matches_search(item)

    def _matches_search(self, item):
        return all(word in item.item_data[1]['search'] for word in self._words)

    def _on_group_changed(self, group_switch, pspec):
        self._filter.changed(Gtk.FilterChange.DIFFERENT)

    def _update_groups(self):
        '''Show how many entries each group has, or has found.'''
        counts = Counter(
            item.group for item in self._items if self._matches_search(item))
        for name, label in (('cited', _('Cited')), ('unused', _('Unused'))):
            toggle = self.group_switch.get_toggle_by_name(name)
            toggle.set_label(f'{label} ({counts[name]})')
            toggle.set_enabled(counts[name] > 0)
        # Do not stay in an empty group when the other one has something.
        active = self.group_switch.get_active_name()
        if not counts[active] and counts:
            self.group_switch.set_active_name(next(iter(counts)))
        self._filter.changed(Gtk.FilterChange.DIFFERENT)
        return sum(counts.values())

    def filter_items(self, query):
        self._words = (query or '').casefold().split()
        self._apply_placeholder(query=bool(query))
        return self._update_groups()

    def populate(self):
        entries = [(file['filename'], entry, self.model.is_cited(entry))
                   for file in self.model.files for entry in file['entries']]
        knows_cited = self.model.cited_keys is not None
        signature = (knows_cited, tuple(
            (filename, entry['label'], entry['detail'], entry['title'],
             entry['subtitle'], entry['line'], entry['search'], is_cited)
            for filename, entry, is_cited in entries))
        if not self.populate_if_changed(signature):
            return
        self.clear_items()
        self._last_signature = signature
        self.group_bar.set_visible(bool(entries) and knows_cited)
        if entries:
            self.add_section('entries', '')
        for filename, entry, is_cited in entries:
            item = self.make_item(
                entry['label'], subtitle=entry['detail'],
                tooltip=entry['title'] + '\n' + entry['subtitle'],
                suffix=self._make_insert_button(entry))
            item.item_data = (filename, entry)
            item.group = 'cited' if is_cited else 'unused'
            self.append_item('entries', item)
        self._update_groups()

    def _make_insert_button(self, entry):
        button = Gtk.Button(icon_name='list-add-symbolic')
        button.add_css_class('flat')
        # Only visible on the row in use, see style_gtk.css.
        button.add_css_class('row-hover-button')
        button.set_valign(Gtk.Align.CENTER)
        button.set_tooltip_text(_('Insert Citation'))
        a11y.label_widget(button, _('Insert Citation'))
        button.connect(
            'clicked', lambda button: self.model.insert_citation(entry))
        return button

    def _build_menu_model(self):
        section = Gio.Menu()
        section.append(_('Insert Citation'), 'win.bibliography-ctx-insert')
        section.append(_('Copy Citation Key'), 'win.bibliography-ctx-copy-key')
        section.append(_('Show in BibTeX File'), 'win.bibliography-ctx-show')
        menu = Gio.Menu()
        menu.append_section(None, section)
        return menu

    def _register_context_actions(self):
        # On the window, like the menus of the other lists: a PopoverMenu
        # does not find actions that are only on itself.
        main_window = ServiceLocator.get_main_window()
        if main_window is None or main_window.lookup_action(_ACTIONS[0]) is not None:
            return
        for name, callback in zip(
                _ACTIONS, (self._insert, self._copy_key, self._show)):
            action = Gio.SimpleAction.new(name, None)
            action.connect('activate', callback)
            main_window.add_action(action)

    def _on_setup_menu(self, sidebar, item):
        self._register_context_actions()
        self._ctx_entry = getattr(item, 'item_data', None)
        main_window = ServiceLocator.get_main_window()
        if main_window is None:
            return
        for name in _ACTIONS:
            main_window.lookup_action(name).set_enabled(self._ctx_entry is not None)

    def _insert(self, action, parameter):
        if self._ctx_entry is not None:
            self.model.insert_citation(self._ctx_entry[1])

    def _copy_key(self, action, parameter):
        if self._ctx_entry is not None:
            Gdk.Display.get_default().get_clipboard().set(self._ctx_entry[1]['key'])

    def _show(self, action, parameter):
        if self._ctx_entry is not None:
            self.model.show_in_file(*self._ctx_entry)
