#!/usr/bin/env python3
# Copyright (C) 2026-present Sam-Fic
# SPDX-License-Identifier: GPL-3.0-or-later

'''The sidebar shows the name of the open page above icon-only tabs.'''

import builtins
import unittest

import gi
gi.require_version('Gdk', '4.0')
gi.require_version('Gtk', '4.0')
gi.require_version('Adw', '1')
from gi.repository import Adw, GLib, Gdk, Gio, Gtk

builtins.__dict__.setdefault('_', lambda text: text)
builtins.__dict__.setdefault('ngettext', lambda one, many, n: one if n == 1 else many)

gtk_ready = Gtk.init_check() and Gdk.Display.get_default() is not None


def labels(group):
    return [group.get_toggle(i).get_label() for i in range(group.get_n_toggles())
            if group.get_toggle(i).get_label()]


def minimum(widget):
    return widget.measure(Gtk.Orientation.HORIZONTAL, -1)[0]


def files_view():
    view = Gtk.Box()
    view.filter_menu, view.filter_actions = Gio.Menu(), Gio.SimpleActionGroup()
    view.filter_text = ''
    return view


@unittest.skipUnless(gtk_ready, 'needs a display')
class SidebarTabNamesTest(unittest.TestCase):

    def setUp(self):
        Adw.init()
        from setzer.workspace.sidebar import sidebar_viewgtk
        from setzer.workspace.sidebar.document_structure_page import (
            document_structure_page)
        self.sidebar = sidebar_viewgtk
        self.page = document_structure_page

    def make_page(self):
        page = self.page.DocumentStructurePage()
        for name in self.page.SUBVIEWS:
            widget = Gtk.Box()
            if name == 'todos':
                widget.filter_menu = Gio.Menu()
                widget.filter_actions = Gio.SimpleActionGroup()
                widget.filter_text = ''
            page.add_section(name, '', widget)
        return page

    def test_title_names_the_page_and_the_open_view(self):
        page = self.make_page()
        title = page.toolbar.title
        self.assertEqual((title.get_title(), title.get_subtitle()),
                         ('Document', 'Outline'))
        for name, text in (('labels', 'Labels'), ('todos', 'To-Dos'),
                           ('structure', 'Outline')):
            # Like a click in the menu of the title.
            page.view_button.activate_action(
                'document-page.view', GLib.Variant.new_string(name))
            self.assertEqual(page.view_stack.get_visible_child_name(), name)
            self.assertEqual(page.view_action.get_state().get_string(), name)
            self.assertEqual(title.get_subtitle(), text)
            self.assertEqual(title.get_title(), 'Document')

    def test_filter_button_only_where_there_is_a_filter(self):
        page = self.make_page()
        self.assertFalse(page.filter_button.get_visible())
        page.show_view('todos')
        self.assertTrue(page.filter_button.get_visible())
        todos = page.section_widgets['todos']
        self.assertIs(page.filter_button.get_menu_model(), todos.filter_menu)
        # The title tells that something is filtered.
        todos.filter_text = 'All Documents'
        todos.on_filter_changed()
        self.assertEqual(
            page.toolbar.title.get_subtitle(), 'To-Dos · All Documents')
        page.show_view('labels')
        self.assertFalse(page.filter_button.get_visible())
        self.assertEqual(page.toolbar.title.get_subtitle(), 'Labels')

    def test_shortcut_for_the_next_view(self):
        page = self.make_page()
        page.scroll_next_section()
        self.assertEqual(page.view_stack.get_visible_child_name(), 'bookmarks')
        self.assertEqual(page.view_action.get_state().get_string(), 'bookmarks')
        self.assertEqual(page.toolbar.title.get_subtitle(), 'Bookmarks')
        page.scroll_prev_section()
        page.scroll_prev_section()
        self.assertEqual(page.toolbar.title.get_subtitle(), 'To-Dos')

    def test_every_page_and_view_has_a_name(self):
        for option in self.sidebar.PANEL_SWITCH_OPTIONS:
            self.assertTrue(self.sidebar.panel_title(option[0]))
        for name in self.page.SUBVIEWS:
            self.assertTrue(self.page.subview_title(name))

    def test_tabs_are_icons_and_keep_their_width(self):
        page = self.page.DocumentStructurePage()
        group = page.switch_group
        width = minimum(group)
        for option in self.sidebar.PANEL_SWITCH_OPTIONS:
            group.set_active_name(option[0])
            self.assertEqual(labels(group), [])
            self.assertEqual(minimum(group), width)

    def test_tabs_are_below_the_title(self):
        from setzer.workspace.sidebar.files_page_viewgtk import FilesPage
        for page in (self.page.DocumentStructurePage(), FilesPage(files_view())):
            title_row = page.get_first_child()
            self.assertTrue(page.toolbar.is_ancestor(title_row))
            self.assertTrue(
                page.switch_group.is_ancestor(title_row.get_next_sibling()))

    def test_main_menu_moves_into_the_open_page(self):
        from types import SimpleNamespace
        from setzer.workspace.sidebar.files_page_viewgtk import FilesPage
        from setzer.workspace.workspace_viewgtk import MainWindow
        sidebar = self.sidebar.Sidebar()
        pages = {'document_structure': self.make_page(),
                 'files': FilesPage(files_view())}
        for name, page in pages.items():
            sidebar.add_named(page, name)
        slot = Gtk.Box()
        button = Gtk.MenuButton()
        slot.append(button)
        state = SimpleNamespace(width=900, collapsed=True, toggle=True)
        window = SimpleNamespace(
            get_width=lambda: state.width, sidebar=sidebar,
            sidebar_split=SimpleNamespace(
                get_collapsed=lambda: state.collapsed),
            headerbar=SimpleNamespace(
                menu_button=button, menu_slot=slot,
                sidebar_toggle=SimpleNamespace(
                    get_visible=lambda: state.toggle)))

        def place(**values):
            vars(state).update(values)
            MainWindow._update_main_menu_place(window)
            return button.get_parent()

        self.assertIs(place(), slot)
        sidebar.set_visible_child_name('document_structure')
        self.assertIs(place(width=500),
                      pages['document_structure'].toolbar.end_box)
        self.assertFalse(slot.get_visible())
        sidebar.set_visible_child_name('files')
        self.assertIs(button.get_parent(), pages['files'].toolbar.end_box)
        # It does not jump back and forth at the limit.
        self.assertIs(place(width=610), pages['files'].toolbar.end_box)
        self.assertIs(place(width=700), slot)
        self.assertTrue(slot.get_visible())
        # Without a sidebar button, nobody could reach it in there.
        self.assertIs(place(width=500, toggle=False), slot)
        sidebar.set_visible_child_name('document_structure')
        self.assertIs(button.get_parent(), slot)

    def test_width_of_the_tabs_counts_for_the_sidebar(self):
        from setzer.workspace.sidebar.files_page_viewgtk import FilesPage
        sidebar = self.sidebar.Sidebar()
        page = FilesPage(files_view())
        sidebar.add_named(page, 'files')
        sidebar.set_visible_child_name('files')
        window = Gtk.Window(child=sidebar)
        self.assertGreaterEqual(
            sidebar.measure_minimum_width(), minimum(page.tab_toolbar))
        window.destroy()


if __name__ == '__main__':
    unittest.main()
