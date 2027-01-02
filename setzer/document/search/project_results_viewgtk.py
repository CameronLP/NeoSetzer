#!/usr/bin/env python3
# coding: utf-8

# Copyright (C) 2026-present Sam-Fic
# SPDX-License-Identifier: GPL-3.0-or-later

'''The list of results in all project files, above the search entry.'''

import gi
gi.require_version('Gtk', '4.0')
from gi.repository import Gio, GLib, GObject, Gtk, Pango

from setzer.app.ui_zoom import UIZoomManager


class _Item(GObject.Object):
    '''A match, or the name of a file above its matches.'''

    def __init__(self, match=None, index=None, name=None, count=0):
        GObject.Object.__init__(self)
        self.match = match
        self.index = index
        self.name = name
        self.count = count


class ProjectResultsView(Gtk.ScrolledWindow):

    __gsignals__ = {
        # The index of the match.
        'result-activated': (GObject.SignalFlags.RUN_FIRST, None, (int,)),
    }

    MAX_HEIGHT = 220

    def __init__(self):
        Gtk.ScrolledWindow.__init__(self)
        self.add_css_class('project-search-results')
        self.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.set_propagate_natural_height(True)
        self.set_max_content_height(UIZoomManager.scale_px(self.MAX_HEIGHT))
        self.set_margin_bottom(UIZoomManager.scale_px(6))

        self.store = Gio.ListStore.new(_Item)
        factory = Gtk.SignalListItemFactory()
        factory.connect('setup', self._on_setup)
        factory.connect('bind', self._on_bind)
        factory.connect('unbind', self._on_unbind)
        self.list_view = Gtk.ListView.new(Gtk.NoSelection.new(self.store), factory)
        self.list_view.set_single_click_activate(True)
        self.list_view.update_property(
            [Gtk.AccessibleProperty.LABEL], [_('Results in Project Files')])
        self.list_view.connect('activate', self._on_activate)
        self.set_child(self.list_view)

        self._results = None
        self._positions = list()
        self._current = None
        # The rows that are on the screen: list item -> row.
        self._bound = dict()

    def set_results(self, results, current=None):
        if results is not self._results:
            self._results = results
            self._positions = list()
            items = list()
            index = 0
            for filename, name, matches in results.files:
                items.append(_Item(name=name, count=len(matches)))
                for match in matches:
                    self._positions.append(len(items))
                    items.append(_Item(match=match, index=index))
                    index += 1
            self.store.splice(0, self.store.get_n_items(), items)
            self._current = None
        self.set_visible(bool(results.matches))
        self.set_current(current)

    def set_current(self, index):
        if index == self._current:
            return
        self._current = index
        for list_item, row in self._bound.items():
            self._update_current(row, list_item.get_item())
        if index is not None:
            # Together with the name of the file if it is its first match.
            position = self._positions[index]
            if self.store.get_item(position - 1).match is None:
                self.list_view.scroll_to(position - 1, Gtk.ListScrollFlags.NONE, None)
            self.list_view.scroll_to(position, Gtk.ListScrollFlags.NONE, None)

    def _update_current(self, row, item):
        if item.match is not None and item.index == self._current:
            row.add_css_class('current')
        else:
            row.remove_css_class('current')

    def _on_setup(self, factory, list_item):
        row = Gtk.Box(spacing=UIZoomManager.scale_px(12))
        row.add_css_class('project-search-row')
        row.line = Gtk.Label(xalign=1, width_chars=4)
        row.line.add_css_class('dimmed')
        row.line.add_css_class('numeric')
        row.text = Gtk.Label(xalign=0, hexpand=True, single_line_mode=True)
        row.text.set_ellipsize(Pango.EllipsizeMode.END)
        row.count = Gtk.Label()
        row.count.add_css_class('dimmed')
        row.count.add_css_class('numeric')
        row.append(row.line)
        row.append(row.text)
        row.append(row.count)
        list_item.set_child(row)

    def _on_bind(self, factory, list_item):
        item = list_item.get_item()
        row = list_item.get_child()
        is_file = item.match is None
        list_item.set_activatable(not is_file)
        list_item.set_focusable(not is_file)
        row.line.set_visible(not is_file)
        row.count.set_visible(is_file)
        if is_file:
            row.text.set_ellipsize(Pango.EllipsizeMode.START)
            row.text.set_text(item.name)
            row.text.add_css_class('heading')
            row.count.set_text(str(item.count))
        else:
            match = item.match
            escape = GLib.markup_escape_text
            row.line.set_text(str(match.line + 1))
            row.text.set_ellipsize(Pango.EllipsizeMode.END)
            row.text.remove_css_class('heading')
            row.text.set_markup(
                escape(match.text[:match.bold_start]) + '<b>'
                + escape(match.text[match.bold_start:match.bold_end]) + '</b>'
                + escape(match.text[match.bold_end:]))
        self._bound[list_item] = row
        self._update_current(row, item)

    def _on_unbind(self, factory, list_item):
        self._bound.pop(list_item, None)

    def _on_activate(self, list_view, position):
        item = self.store.get_item(position)
        if item is not None and item.match is not None:
            self.emit('result-activated', item.index)
