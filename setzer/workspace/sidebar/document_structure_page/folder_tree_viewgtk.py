#!/usr/bin/env python3
# coding: utf-8

# Copyright (C) 2026-present Sam-Fic
# SPDX-License-Identifier: GPL-3.0-or-later

import os.path

import gi
gi.require_version('Gtk', '4.0')
gi.require_version('Adw', '1')
from gi.repository import Adw, Gdk, Gio, GLib, GObject, Gtk, Pango

from setzer.helpers import a11y
from setzer.project import folder_listing
from setzer.widgets.search_highlight import escape_markup, highlight


_ICONS = {
    '.bib': 'document-bibtex-symbolic',
    '.pdf': 'x-office-document-symbolic',
    '.csv': 'x-office-spreadsheet-symbolic',
    '.tsv': 'x-office-spreadsheet-symbolic',
}
_IMAGES = ('.png', '.jpg', '.jpeg', '.gif', '.svg', '.eps', '.webp', '.tif', '.tiff')

_RELOAD_DELAY_MS = 300


class FolderItem(GObject.Object):

    def __init__(self, entry):
        GObject.Object.__init__(self)
        self.entry = entry


class FolderTree(Gtk.Box):
    '''The files and subfolders of a folder.

    A folder is read when it is opened, and again when something in it was
    added, removed or renamed.
    '''

    def __init__(self, on_file_activated, on_context_menu):
        Gtk.Box.__init__(self, orientation=Gtk.Orientation.VERTICAL)
        self.on_file_activated = on_file_activated
        self.on_context_menu = on_context_menu

        self.folder = None
        self.build_files = False
        self.main_filename = None
        self.open_filenames = frozenset()
        self.active_filename = None
        self._query = ''
        self._all_files = None
        self._stores = dict()
        self._monitors = dict()
        self._pending_folders = set()
        self._reload_id = None
        self._bound = dict()

        self.selection = Gtk.SingleSelection(autoselect=False, can_unselect=True)
        factory = Gtk.SignalListItemFactory()
        factory.connect('setup', self._on_setup)
        factory.connect('bind', self._on_bind)
        factory.connect('unbind', self._on_unbind)
        self.list_view = Gtk.ListView.new(self.selection, factory)
        self.list_view.add_css_class('navigation-sidebar')
        self.list_view.add_css_class('folder-tree')
        self.list_view.connect('activate', self._on_activate)
        a11y.label_widget(self.list_view, _('Files'))
        keys = Gtk.EventControllerKey()
        keys.connect('key-pressed', self._on_key_pressed)
        self.list_view.add_controller(keys)

        scrolled = Gtk.ScrolledWindow(vexpand=True, child=self.list_view)
        scrolled.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)

        placeholder = Adw.StatusPage(icon_name='folder-symbolic')
        placeholder.add_css_class('compact')
        placeholder.add_css_class('sidebar-empty-state')
        self.placeholder = placeholder

        self.stack = Gtk.Stack()
        self.stack.add_named(scrolled, 'tree')
        self.stack.add_named(placeholder, 'empty')
        self.append(self.stack)

    # ---------- what is shown ----------

    def set_folder(self, folder, build_files):
        if folder == self.folder and build_files == self.build_files:
            return
        self.folder = folder
        self.build_files = build_files
        self._all_files = None
        self._forget_folders(lambda path: True)
        self._show_model()

    def set_files(self, main_filename, open_filenames, active_filename):
        '''Update the marks. The open file is only looked for after another
        one was opened, so that a folder closed by the user stays closed.'''
        open_filenames = frozenset(open_filenames)
        if (main_filename, open_filenames, active_filename) == (
                self.main_filename, self.open_filenames, self.active_filename):
            return
        active_changed = active_filename != self.active_filename
        self.main_filename = main_filename
        self.open_filenames = open_filenames
        self.active_filename = active_filename
        for list_item in self._bound:
            self._sync_marks(list_item)
        if self._query:
            self._select(self._find_visible(active_filename), scroll=False)
        elif active_changed:
            self.reveal(active_filename)
        else:
            self._select(self._find_visible(active_filename), scroll=False)

    def set_query(self, query):
        if query == self._query:
            return
        if not self._query:
            # Files can have changed since the last search.
            self._all_files = None
        self._query = query
        self._show_model()

    def _show_model(self):
        if self.folder is None:
            self.selection.set_model(None)
            return
        if self._query:
            if self._all_files is None:
                self._all_files = folder_listing.list_all_files(
                    self.folder, self.build_files)
            store = Gio.ListStore.new(FolderItem)
            store.splice(0, 0, [FolderItem(entry) for entry in
                                folder_listing.search_files(
                                    self._all_files, self.folder, self._query)])
            model = Gtk.TreeListModel.new(store, False, False, lambda item: None)
        else:
            store = self._load_folder(self.folder)
            model = Gtk.TreeListModel.new(store, False, False, self._create_children)
        self.selection.set_model(model)
        if self._query:
            self._select(self._find_visible(self.active_filename), scroll=False)
        else:
            self.reveal(self.active_filename)
        self._sync_placeholder()

    def _sync_placeholder(self):
        empty = self.selection.get_n_items() == 0
        self.placeholder.set_title(
            _('No Results') if self._query else _('No Files'))
        self.stack.set_visible_child_name('empty' if empty else 'tree')

    # ---------- folders ----------

    def _create_children(self, item):
        # Also asked for closed folders, to know if they can be opened.
        if not item.entry.is_folder:
            return None
        return self._get_store(item.entry.path)

    def _get_store(self, folder):
        if folder not in self._stores:
            self._stores[folder] = Gio.ListStore.new(FolderItem)
        return self._stores[folder]

    def _load_folder(self, folder):
        store = self._get_store(folder)
        if folder not in self._monitors:
            self._monitors[folder] = self._watch(folder)
        entries = folder_listing.list_folder(folder, self.build_files)
        # Only change what is different: the others keep their open folders.
        wanted = set(entries)
        for index in reversed(range(store.get_n_items())):
            entry = store.get_item(index).entry
            if entry not in wanted:
                store.remove(index)
                if entry.is_folder:
                    self._forget_folders(lambda path, gone=entry.path: (
                        path == gone or path.startswith(gone + os.sep)))
        for index, entry in enumerate(entries):
            item = store.get_item(index)
            if item is None or item.entry != entry:
                store.insert(index, FolderItem(entry))
        return store

    def _watch(self, folder):
        try:
            monitor = Gio.File.new_for_path(folder).monitor_directory(
                Gio.FileMonitorFlags.WATCH_MOVES, None)
        except GLib.Error:
            return None
        monitor.connect('changed', self._on_folder_changed, folder)
        return monitor

    def _forget_folders(self, matches):
        for path in [path for path in self._monitors if matches(path)]:
            monitor = self._monitors.pop(path)
            if monitor is not None:
                monitor.cancel()
        for path in [path for path in self._stores if matches(path)]:
            del self._stores[path]

    def _on_folder_changed(self, monitor, file, other_file, event, folder):
        if event in (Gio.FileMonitorEvent.CHANGED,
                     Gio.FileMonitorEvent.CHANGES_DONE_HINT,
                     Gio.FileMonitorEvent.ATTRIBUTE_CHANGED):
            return
        # A build makes many files at once.
        self._pending_folders.add(folder)
        if self._reload_id is None:
            self._reload_id = GLib.timeout_add(_RELOAD_DELAY_MS, self._reload_changed)

    def _reload_changed(self):
        self._reload_id = None
        folders = [folder for folder in self._pending_folders
                   if folder in self._monitors]
        self._pending_folders.clear()
        for folder in sorted(folders):
            if folder in self._monitors:
                self._load_folder(folder)
        if folders:
            self._select(self._find_visible(self.active_filename), scroll=False)
            self._sync_placeholder()
        return False

    # ---------- selection ----------

    def reveal(self, filename):
        '''Open the folders above the file and select it.'''
        if self.folder is None or self._query or filename is None:
            self._select(None)
            return
        relative = os.path.relpath(filename, self.folder)
        if relative.startswith(os.pardir):
            self._select(None)
            return
        path = self.folder
        for part in relative.split(os.sep)[:-1]:
            path = os.path.join(path, part)
            position = self._find_visible(path)
            if position is None:
                break
            self._load_folder(path)
            self.selection.get_item(position).set_expanded(True)
        self._select(self._find_visible(filename))

    def _find_visible(self, path):
        if path is None:
            return None
        for position in range(self.selection.get_n_items()):
            if self.selection.get_item(position).get_item().entry.path == path:
                return position
        return None

    def _select(self, position, scroll=True):
        if position is None:
            self.selection.set_selected(Gtk.INVALID_LIST_POSITION)
            return
        self.selection.set_selected(position)
        if scroll:
            self.list_view.scroll_to(position, Gtk.ListScrollFlags.NONE, None)

    # ---------- rows ----------

    def _on_setup(self, factory, list_item):
        row = Gtk.TreeExpander()
        row.content = Gtk.Box()
        row.content.add_css_class('folder-tree-row')
        row.icon = Gtk.Image()
        row.name = Gtk.Label(xalign=0, ellipsize=Pango.EllipsizeMode.MIDDLE)
        row.detail = Gtk.Label(xalign=0, hexpand=True,
                               ellipsize=Pango.EllipsizeMode.START)
        row.detail.add_css_class('dimmed')
        row.detail.add_css_class('caption')
        row.dot = Gtk.Label(label='●')
        row.dot.add_css_class('sidebar-open-dot')
        for widget in (row.icon, row.name, row.detail, row.dot):
            row.content.append(widget)
        row.set_child(row.content)
        list_item.set_child(row)

        # A single click opens, as in the lists of the other pages.
        click = Gtk.GestureClick(button=Gdk.BUTTON_PRIMARY)
        click.connect('pressed', self._on_pressed)
        click.connect('released', self._on_released, list_item)
        row.content.add_controller(click)
        menu_click = Gtk.GestureClick(button=Gdk.BUTTON_SECONDARY)
        menu_click.connect('pressed', self._on_menu_click, list_item)
        row.add_controller(menu_click)

    def _on_bind(self, factory, list_item):
        row = list_item.get_child()
        tree_row = list_item.get_item()
        entry = tree_row.get_item().entry
        row.set_list_row(tree_row)
        row.set_hide_expander(bool(self._query))
        row.icon.set_from_icon_name(self._icon_name(entry))
        row.name.set_markup(highlight(entry.name, self._query))
        row.set_tooltip_text(entry.path)
        handler = tree_row.connect('notify::expanded', self._on_expanded)
        self._bound[list_item] = (tree_row, handler)
        self._sync_marks(list_item)

    def _on_unbind(self, factory, list_item):
        tree_row, handler = self._bound.pop(list_item)
        tree_row.disconnect(handler)
        list_item.get_child().set_list_row(None)

    def _sync_marks(self, list_item):
        row = list_item.get_child()
        entry = list_item.get_item().get_item().entry
        detail = ''
        if self._query:
            folder = os.path.relpath(os.path.dirname(entry.path), self.folder)
            detail = '' if folder == os.curdir else folder
        elif entry.path == self.main_filename:
            detail = _('Main Document')
        row.detail.set_markup(
            highlight(detail, self._query) if self._query else escape_markup(detail))
        is_open = entry.path in self.open_filenames
        row.dot.set_visible(is_open)
        description = ', '.join(filter(None, (detail, _('Open') if is_open else '')))
        a11y.update_property(
            row, [Gtk.AccessibleProperty.DESCRIPTION], [description])

    @staticmethod
    def _icon_name(entry):
        if entry.is_folder:
            return 'folder-symbolic'
        ending = os.path.splitext(entry.name)[1].lower()
        if ending in _IMAGES:
            return 'image-x-generic-symbolic'
        return _ICONS.get(ending, 'text-x-generic-symbolic')

    # ---------- input ----------

    def _on_expanded(self, tree_row, pspec):
        item = tree_row.get_item()
        if item is not None and tree_row.get_expanded():
            self._load_folder(item.entry.path)

    def _on_pressed(self, gesture, n_press, x, y):
        if n_press > 1:
            # The list would activate the row once more.
            gesture.set_state(Gtk.EventSequenceState.CLAIMED)

    def _on_released(self, gesture, n_press, x, y, list_item):
        if n_press == 1:
            self._on_activate(self.list_view, list_item.get_position())

    def _on_activate(self, list_view, position):
        tree_row = self.selection.get_item(position)
        if tree_row is None:
            return
        entry = tree_row.get_item().entry
        if entry.is_folder:
            tree_row.set_expanded(not tree_row.get_expanded())
        else:
            self.on_file_activated(entry.path)

    def _on_menu_click(self, gesture, n_press, x, y, list_item):
        gesture.set_state(Gtk.EventSequenceState.CLAIMED)
        self._show_menu(list_item, x, y)

    def _on_key_pressed(self, controller, keyval, keycode, state):
        if not (keyval == Gdk.KEY_Menu or (
                keyval == Gdk.KEY_F10 and state & Gdk.ModifierType.SHIFT_MASK)):
            return False
        position = self.selection.get_selected()
        for list_item in self._bound:
            if list_item.get_position() == position:
                self._show_menu(list_item, 24, list_item.get_child().get_height())
                return True
        return False

    def _show_menu(self, list_item, x, y):
        entry = list_item.get_item().get_item().entry
        menu = self.on_context_menu(entry.path)
        popover = Gtk.PopoverMenu.new_from_model(menu)
        popover.set_has_arrow(False)
        popover.set_halign(Gtk.Align.START)
        popover.set_parent(list_item.get_child())
        rectangle = Gdk.Rectangle()
        rectangle.x, rectangle.y = int(x), int(y)
        rectangle.width = rectangle.height = 1
        popover.set_pointing_to(rectangle)
        # It closes before the action of the item runs.
        popover.connect('closed', lambda popover: GLib.idle_add(self._remove_menu, popover))
        popover.popup()

    @staticmethod
    def _remove_menu(popover):
        if popover.get_parent() is not None:
            popover.unparent()
        return False
