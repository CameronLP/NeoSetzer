#!/usr/bin/env python3
# Copyright (C) 2026-present Sam-Fic
# SPDX-License-Identifier: GPL-3.0-or-later

'''The active sidebar tab shows its name when there is room for all of it.'''

import builtins
import unittest

import gi
gi.require_version('Gdk', '4.0')
gi.require_version('Gtk', '4.0')
gi.require_version('Adw', '1')
from gi.repository import Gdk, Gtk, Adw

builtins.__dict__.setdefault('_', lambda text: text)
builtins.__dict__.setdefault('ngettext', lambda one, many, n: one if n == 1 else many)

gtk_ready = Gtk.init_check() and Gdk.Display.get_default() is not None


def names(group):
    toggles = [group.get_toggle(i) for i in range(group.get_n_toggles())]
    return {toggle.get_name(): toggle.get_label() for toggle in toggles
            if toggle.get_label()}


def minimum(widget):
    return widget.measure(Gtk.Orientation.HORIZONTAL, -1)[0]


@unittest.skipUnless(gtk_ready, 'needs a display')
class SidebarTabNamesTest(unittest.TestCase):

    def setUp(self):
        Adw.init()
        from setzer.workspace.sidebar import sidebar_viewgtk
        from setzer.workspace.sidebar.document_structure_page import (
            document_structure_page)
        self.sidebar = sidebar_viewgtk
        self.page = document_structure_page

    def panel_tabs(self):
        return self.sidebar.name_panel_tabs(self.sidebar.build_panel_switch_group())

    def subview_tabs(self):
        return self.page.name_subview_tabs(self.page.build_subview_switch_group())

    def test_only_the_active_tab_has_a_name(self):
        group = self.page.build_subview_switch_group()
        self.tabs = self.page.name_subview_tabs(group)
        self.assertEqual(names(group), {'structure': 'Outline'})
        for name, label in (('labels', 'Labels'), ('todos', 'To-Dos'),
                            ('structure', 'Outline')):
            group.set_active_name(name)
            self.assertEqual(names(group), {name: label})

    def test_every_tab_has_a_short_name(self):
        for tabs, options in (
                (self.panel_tabs(), self.sidebar.PANEL_SWITCH_OPTIONS),
                (self.subview_tabs(), self.page.SUBVIEW_OPTIONS)):
            group = tabs.group
            for option in options:
                group.set_active_name(option[0])
                self.assertEqual(list(names(group)), [option[0]])

    def test_name_survives_hiding_and_showing_other_tabs(self):
        sidebar = self.sidebar.Sidebar()
        tabs = self.panel_tabs()
        group = tabs.group
        for option in self.sidebar.PANEL_SWITCH_OPTIONS:
            sidebar.add_named(Gtk.Box(), option[0])
        sidebar.register_switch_group('git', group)
        sidebar.set_visible_child_name('git')
        for visible in (False, True):
            sidebar.set_switch_option_visible('ai_agent', visible)
            self.assertEqual(names(group), {'git': 'Git'})
            sidebar.set_switch_option_visible('files', visible)
            self.assertEqual(names(group), {'git': 'Git'})

    def test_width_does_not_depend_on_the_name_being_shown(self):
        for tabs in (self.panel_tabs(), self.subview_tabs()):
            shown = tabs.get_widths()
            self.assertGreater(shown[1], shown[0])
            tabs.name_shown = False
            tabs.update()
            self.assertEqual(names(tabs.group), {})
            self.assertEqual(tabs.get_widths(), shown)

    def test_whole_name_or_only_the_icon(self):
        tabs = self.panel_tabs()
        icons, named = tabs.get_widths()
        for width, expected in ((named, {'document_structure': 'Document'}),
                                (named - 1, {}), (icons, {}),
                                (named, {'document_structure': 'Document'})):
            tabs.get_width = lambda width=width: width
            tabs._apply_width()
            self.assertEqual(names(tabs.group), expected, width)

    def test_the_row_needs_no_room_for_the_name(self):
        tabs = self.panel_tabs()
        plain = self.sidebar.build_panel_switch_group()
        plain.set_homogeneous(False)
        plain.set_can_shrink(False)
        self.assertEqual(minimum(tabs), minimum(plain))


if __name__ == '__main__':
    unittest.main()
