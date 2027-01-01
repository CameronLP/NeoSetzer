#!/usr/bin/env python3
# coding: utf-8

# Copyright (C) 2026-present Sam-Fic
# SPDX-License-Identifier: GPL-3.0-or-later

import os.path
import unicodedata
from collections import Counter

import gi
gi.require_version('Gtk', '4.0')
from gi.repository import Gdk, Gio, GLib, Gtk

import setzer.workspace.sidebar.document_structure_page.sidebar_list_viewgtk as sidebar_list_view
from setzer.app.service_locator import ServiceLocator
from setzer.document.bibtex import citations
from setzer.helpers import a11y
from setzer.workspace.sidebar.document_structure_page.item_details import (
    DetailsPopover, line_text, make_details_button)

_ACTIONS = ('bibliography-ctx-insert', 'bibliography-ctx-copy-key',
            'bibliography-ctx-show', 'bibliography-ctx-details')


def _get_initial(text):
    '''The letter under which ``text`` is listed: 'É' belongs to 'E'.'''
    first = unicodedata.normalize('NFD', text)[:1].upper()
    return first if first.isalpha() else '#'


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

        # 'all', 'cited' or 'unused'
        self.group = 'all'
        self.filter_menu = Gio.Menu()
        self._group_menu = Gio.Menu()
        self.filter_menu.append_section(None, self._group_menu)
        sort_menu = Gio.Menu()
        for name, label in (('author', _('Author')), ('year', _('Year')),
                            ('title', _('Title')), ('file', _('Order in File'))):
            sort_menu.append(label, 'filter.sort::' + name)
        self.filter_menu.append_section(_('Sort By'), sort_menu)
        self.add_filter_action('group', self.group, self._on_group_changed)
        self.add_filter_action('sort', self.model.sort_by, self.model.set_sort_by)

        self._ctx_entry = None
        self.sidebar.set_menu_model(self._build_menu_model())
        self._register_context_actions()

    def _sort(self, entries):
        '''Entries with the title of their section, in the chosen order.'''
        def by_name(row):
            return row[1]['sort']

        def by_title(row):
            return citations.get_sort_key(row[1]['title'])

        sort_by = self.model.sort_by
        if sort_by == 'year':
            # The newest first, and those without a year at the end.
            entries = sorted(entries, key=by_name)
            entries.sort(key=lambda row: row[1]['year'], reverse=True)
            return [(row[1]['year'] or _('No Year'), row) for row in entries]
        if sort_by == 'title':
            return [(_get_initial(row[1]['title']), row)
                    for row in sorted(entries, key=by_title)]
        if sort_by == 'file':
            files = [file['filename'] for file in self.model.files]
            entries = sorted(entries, key=lambda row: (
                files.index(row[0]), row[1]['line']))
            return [(os.path.basename(row[0]), row) for row in entries]
        return [(_get_initial(row[1]['label']), row)
                for row in sorted(entries, key=by_name)]

    def _matches(self, item):
        if not hasattr(item, 'item_data'):
            return True
        if (self.group != 'all' and self.model.cited_keys is not None
                and item.group != self.group):
            return False
        return self._matches_search(item)

    def _matches_search(self, item):
        return all(word in item.item_data[1]['search'] for word in self._words)

    def _on_group_changed(self, name):
        self.group = name
        self._update_groups()

    def _update_groups(self):
        '''Show how many entries each group has, or has found.'''
        counts = Counter(
            item.group for item in self._items if self._matches_search(item))
        labels = {'all': _('All'), 'cited': _('Cited'), 'unused': _('Unused')}
        counts['all'] = sum(counts.values())
        knows_cited = self.model.cited_keys is not None
        self._group_menu.remove_all()
        if knows_cited:
            for name, label in labels.items():
                self._group_menu.append(
                    f'{label} ({counts[name]})', 'filter.group::' + name)
        self.set_filter_text(
            labels[self.group] if knows_cited and self.group != 'all' else '')
        self._filter.changed(Gtk.FilterChange.DIFFERENT)
        return counts[self.group if knows_cited else 'all']

    def filter_items(self, query):
        self._words = (query or '').casefold().split()
        self._apply_placeholder(query=bool(query))
        return self._update_groups()

    def populate(self):
        entries = [(file['filename'], entry, self.model.is_cited(entry))
                   for file in self.model.files for entry in file['entries']]
        knows_cited = self.model.cited_keys is not None
        signature = (knows_cited, self.model.sort_by, tuple(
            (filename, entry['label'], entry['detail'], entry['title'],
             entry['subtitle'], entry['line'], entry['search'], is_cited)
            for filename, entry, is_cited in entries))
        if not self.populate_if_changed(signature):
            return
        self.clear_items()
        self._last_signature = signature
        for section, (filename, entry, is_cited) in self._sort(entries):
            if section not in self._sections:
                self.add_section(section, section)
            title, detail = entry['label'], entry['detail']
            if self.model.sort_by == 'title':
                title, detail = entry['title'], entry['label']
            item = self.make_item(
                title, subtitle=' · '.join(filter(None, (
                    line_text(entry['line']),
                    None if is_cited else _('Unused'), detail))),
                tooltip=entry['title'] + '\n' + entry['subtitle'])
            item.item_data = (filename, entry)
            item.details_button = make_details_button(
                lambda item=item: self._create_details(*item.item_data))
            item.set_suffix(self.make_suffix(
                item.details_button, self._make_insert_button(entry)))
            item.group = 'cited' if is_cited else 'unused'
            self.append_item(section, item)
        self._update_groups()

    def _create_details(self, filename, entry):
        popover = DetailsPopover(entry['title'])
        popover.add_row(_('Author'), entry['authors'])
        popover.add_row(_('Year'), entry['year'])
        popover.add_row(_('Source'), entry['source'])
        popover.add_row(_('Type'), entry['type'])
        popover.add_row(_('Citation Key'), entry['key'])
        doi = entry['doi'].removeprefix('https://doi.org/')
        popover.add_row(
            _('DOI'), doi, 'https://doi.org/' + GLib.Uri.escape_string(doi, '/', False))
        if entry['url'].startswith(('https://', 'http://')):
            popover.add_row(_('URL'), entry['url'], entry['url'])
        popover.add_row(_('File'), os.path.basename(filename) + ' · '
                        + line_text(entry['line']))
        popover.add_usages(self.model.get_usages(entry), self.model.show_usage)
        popover.add_button(
            _('Insert Citation'), lambda: self.model.insert_citation(entry))
        popover.add_button(
            _('Jump To'), lambda: self.model.show_in_file(filename, entry))
        return popover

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
        section.append(_('Details'), 'win.bibliography-ctx-details')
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
                _ACTIONS, (
                    self._insert, self._copy_key, self._show,
                    lambda *args: self.show_details())):
            action = Gio.SimpleAction.new(name, None)
            action.connect('activate', callback)
            main_window.add_action(action)

    def _on_setup_menu(self, sidebar, item):
        self._register_context_actions()
        self.set_details_item(item)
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
