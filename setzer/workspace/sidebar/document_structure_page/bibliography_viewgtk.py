#!/usr/bin/env python3
# coding: utf-8

# Copyright (C) 2026-present Sam-Fic
# SPDX-License-Identifier: GPL-3.0-or-later

import gi
gi.require_version('Gtk', '4.0')
from gi.repository import Gdk, Gio, Gtk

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

        self._ctx_entry = None
        self.sidebar.set_menu_model(self._build_menu_model())
        self._register_context_actions()

    def _matches(self, item):
        data = getattr(item, 'item_data', None)
        return data is None or all(
            word in data[1]['search'] for word in self._words)

    def filter_items(self, query):
        self._words = (query or '').casefold().split()
        self._filter.changed(Gtk.FilterChange.DIFFERENT)
        self._apply_placeholder(query=bool(query))
        return sum(self._matches(item) for item in self._items)

    def populate(self):
        cited = list()
        unused = list()
        for file in self.model.files:
            for entry in file['entries']:
                group = cited if self.model.is_cited(entry) else unused
                group.append((file['filename'], entry))
        signature = tuple(
            tuple((filename, entry['label'], entry['title'], entry['subtitle'],
                   entry['line']) for filename, entry in group)
            for group in (cited, unused))
        if not self.populate_if_changed(signature):
            return
        self.clear_items()
        self._last_signature = signature
        # Without a second group there is nothing to tell apart.
        for name, title, group in (
                ('cited', _('Cited') if unused else '', cited),
                ('unused', _('Unused'), unused)):
            if not group:
                continue
            self.add_section(name, title)
            for filename, entry in group:
                item = self.make_item(
                    entry['label'],
                    tooltip=entry['title'] + '\n' + entry['subtitle'],
                    suffix=self._make_insert_button(entry))
                item.item_data = (filename, entry)
                self.append_item(name, item)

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
