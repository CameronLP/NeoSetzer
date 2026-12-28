#!/usr/bin/env python3
# coding: utf-8

# Copyright (C) 2026-present Sam-Fic
# SPDX-License-Identifier: GPL-3.0-or-later

r'''Search lists for \ref and \cite, opened from the shortcuts bar.'''

import time

import gi
gi.require_version('Gtk', '4.0')
from gi.repository import Gdk, Gio, GObject, Gtk, Pango

from setzer.app.service_locator import ServiceLocator
from setzer.app.ui_zoom import UIZoomManager
from setzer.document import insert_targets
from setzer.helpers import a11y
from setzer.widgets.search_entry.search_entry import SearchEntry


class _Target(GObject.Object):

    def __init__(self, target):
        GObject.Object.__init__(self)
        self.target = target


class InsertTargetPopover(object):
    '''Up and Down move in the list while the search entry has the focus,
    Return or a click inserts and closes.'''

    WIDTH = 380
    HEIGHT = 380
    ICONS = {
        'figure': 'image-x-generic-symbolic',
        'table': 'view-grid-symbolic',
        'equation': 'own-math-menu-symbolic',
        'section': 'catlog-symbolic',
        'source': 'library-symbolic',
        'other': 'tag-symbolic',
    }

    # A click on the toolbar button first closes the popover (autohide) and
    # then arrives as a click on the button, which would open it again.
    REOPEN_DELAY = 0.3

    def __init__(self, workspace, shortcutsbar, targets):
        self.workspace = workspace
        self.shortcutsbar = shortcutsbar
        self.targets = targets
        self.items = list()
        self.popover = None
        self.closed_at = None
        self.command_chosen = False

    # What the two kinds differ in.
    COMMANDS = ()

    def get_button(self):
        raise NotImplementedError

    def get_items(self, document):
        raise NotImplementedError

    def get_edit(self, before, after, key, command):
        raise NotImplementedError

    def get_empty_text(self):
        raise NotImplementedError

    def toggle(self):
        if self.popover is not None and self.popover.get_visible():
            self.popover.popdown()
            return
        if (self.closed_at is not None
                and time.monotonic() - self.closed_at < self.REOPEN_DELAY):
            return
        document = self.workspace.get_active_document()
        if document is None or not document.is_latex_document():
            return
        self.build()
        if not self.popover.get_parent().get_mapped():
            return
        self.update(document)
        self.point_to_button()
        self.popover.popup()
        self.search_entry.grab_focus()

    def update(self, document):
        self.items = self.get_items(document)
        if not self.command_chosen:
            command = self.targets.get_most_used_command(document, self.DEFAULTS)
            self.command_dropdown.set_selected(self.COMMANDS.index(command))
            self.command_chosen = False
        self.search_entry.set_text('')
        self.filter()

    def filter(self, *params):
        words = self.search_entry.get_text().casefold().split()
        found = [item for item in self.items if all(
            word in ' '.join((item['key'], item.get('title', ''),
                              item['description'], item.get('search', ''))).casefold()
            for word in words)]
        self.store.splice(0, self.store.get_n_items(), [_Target(item) for item in found])
        if found:
            self.selection.set_selected(0)
            self.list_view.scroll_to(0, Gtk.ListScrollFlags.NONE, None)
        self.empty_label.set_text(
            _('No Results') if self.items else self.get_empty_text())
        self.stack.set_visible_child_name('list' if found else 'empty')

    def point_to_button(self):
        '''Point at the button, or without room for it at the More button.'''
        anchor = self.popover.get_parent()
        for button in (self.get_button(), self.shortcutsbar.button_more):
            if button.get_mapped():
                found, bounds = button.compute_bounds(anchor)
                if found:
                    rect = Gdk.Rectangle()
                    rect.x, rect.y = int(bounds.get_x()), int(bounds.get_y())
                    rect.width = int(bounds.get_width())
                    rect.height = int(bounds.get_height())
                    self.popover.set_pointing_to(rect)
                    return
        self.popover.set_pointing_to(None)

    def build(self):
        if self.popover is not None:
            return
        self.search_entry = SearchEntry()
        self.search_entry.set_hexpand(True)
        self.command_dropdown = Gtk.DropDown.new_from_strings(self.COMMANDS)
        self.command_dropdown.set_tooltip_text(_('Command'))
        a11y.label_widget(self.command_dropdown, _('Command'))
        header = Gtk.Box(spacing=UIZoomManager.scale_px(6))
        header.append(self.search_entry)
        header.append(self.command_dropdown)

        self.store = Gio.ListStore.new(_Target)
        self.selection = Gtk.SingleSelection.new(self.store)
        factory = Gtk.SignalListItemFactory()
        factory.connect('setup', self.on_setup_row)
        factory.connect('bind', self.on_bind_row)
        self.list_view = Gtk.ListView.new(self.selection, factory)
        self.list_view.set_single_click_activate(True)
        self.list_view.add_css_class('navigation-sidebar')
        scrolled_window = Gtk.ScrolledWindow()
        scrolled_window.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scrolled_window.set_child(self.list_view)

        self.empty_label = Gtk.Label(wrap=True, justify=Gtk.Justification.CENTER)
        self.empty_label.add_css_class('dim-label')
        self.stack = Gtk.Stack()
        self.stack.set_vexpand(True)
        self.stack.add_named(scrolled_window, 'list')
        self.stack.add_named(self.empty_label, 'empty')

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL,
                      spacing=UIZoomManager.scale_px(6))
        box.set_size_request(UIZoomManager.scale_px(self.WIDTH),
                             UIZoomManager.scale_px(self.HEIGHT))
        box.append(header)
        box.append(self.stack)
        self.popover = Gtk.Popover()
        self.popover.set_child(box)
        # Not a child of the button: the toolbar cannot take the focus, and
        # that goes for everything in it, so the search entry could not either.
        self.popover.set_parent(
            ServiceLocator.get_main_window().shortcutsbar_anchor)

        self.popover.connect('closed', self.on_closed)
        self.command_dropdown.connect('notify::selected', self.on_command_chosen)
        self.search_entry.connect('changed', self.filter)
        self.search_entry.connect('activate', self.on_search_activate)
        self.search_entry.connect('stop-search', self.on_stop_search)
        self.list_view.connect('activate', self.on_list_activate)
        keys = Gtk.EventControllerKey()
        keys.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        keys.connect('key-pressed', self.on_search_key)
        self.search_entry.add_controller(keys)

    @staticmethod
    def on_setup_row(factory, list_item):
        icon = Gtk.Image()
        title = Gtk.Label(xalign=0, ellipsize=Pango.EllipsizeMode.END)
        detail = Gtk.Label(xalign=0, ellipsize=Pango.EllipsizeMode.END)
        detail.add_css_class('dim-label')
        detail.add_css_class('caption')
        texts = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True,
                        valign=Gtk.Align.CENTER)
        texts.append(title)
        texts.append(detail)
        row = Gtk.Box(spacing=UIZoomManager.scale_px(12))
        row.append(icon)
        row.append(texts)
        row.icon, row.title, row.detail = icon, title, detail
        list_item.set_child(row)

    def on_bind_row(self, factory, list_item):
        target = list_item.get_item().target
        row = list_item.get_child()
        row.icon.set_from_icon_name(self.ICONS[target['kind']])
        title = target.get('title') or target['key']
        row.title.set_text(title)
        row.detail.set_text(target['description'])
        row.detail.set_visible(bool(target['description']))
        row.set_tooltip_text('\n'.join(dict.fromkeys(
            text for text in (title, target['description'], target['key']) if text)))

    def on_command_chosen(self, dropdown, pspec):
        self.command_chosen = True

    def on_search_key(self, controller, keyval, keycode, state):
        step = {Gdk.KEY_Down: 1, Gdk.KEY_Up: -1}.get(keyval)
        if step is None or not self.store.get_n_items():
            return False
        position = min(max(self.selection.get_selected() + step, 0),
                       self.store.get_n_items() - 1)
        self.list_view.scroll_to(position, Gtk.ListScrollFlags.SELECT, None)
        return True

    def on_search_activate(self, entry):
        if self.store.get_n_items():
            self.insert(self.selection.get_selected_item().target)

    def on_list_activate(self, list_view, position):
        self.insert(self.store.get_item(position).target)

    def on_stop_search(self, entry):
        self.popover.popdown()

    def insert(self, target):
        self.popover.popdown()
        document = self.workspace.get_active_document()
        if document is None or not document.is_latex_document():
            return
        buffer = document.source_buffer
        with document.user_action_group():
            buffer.delete_selection(True, True)
            cursor = buffer.get_iter_at_mark(buffer.get_insert())
            start, end = cursor.copy(), cursor.copy()
            start.set_line_offset(0)
            if not end.ends_line():
                end.forward_to_line_end()
            move, text = self.get_edit(
                buffer.get_text(start, cursor, True),
                buffer.get_text(cursor, end, True), target['key'],
                self.COMMANDS[self.command_dropdown.get_selected()])
            cursor.forward_chars(move)
            buffer.insert(cursor, text)
        document.scroll_cursor_onscreen()

    def on_closed(self, popover):
        self.closed_at = time.monotonic()
        document = self.workspace.get_active_document()
        if document is not None and document.source_view.get_mapped():
            document.source_view.grab_focus()


class ReferencePopover(InsertTargetPopover):

    COMMANDS = ('\\ref', '\\eqref', '\\autoref', '\\cref', '\\pageref')
    # \eqref is only right for some of the labels.
    DEFAULTS = ('\\ref', '\\autoref', '\\cref')

    def get_button(self):
        return self.shortcutsbar.crossref_button

    def get_items(self, document):
        return self.targets.get_labels(document)

    def get_edit(self, *args):
        return insert_targets.get_reference_edit(*args)

    def get_empty_text(self):
        return _('No labels in this project yet')


class CitationPopover(InsertTargetPopover):

    COMMANDS = ('\\cite', '\\citep', '\\citet', '\\parencite', '\\textcite',
                '\\autocite')
    DEFAULTS = COMMANDS

    def get_button(self):
        return self.shortcutsbar.bibliography_button

    def get_items(self, document):
        return self.targets.get_sources(document)

    def get_edit(self, *args):
        return insert_targets.get_citation_edit(*args)

    def get_empty_text(self):
        return _('No sources in this project yet')
