#!/usr/bin/env python3
# Copyright (C) 2026-present Sam-Fic
# SPDX-License-Identifier: GPL-3.0-or-later

'''The active sidebar tab shows its name, the others only their icon.'''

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

    def test_only_the_active_tab_has_a_name(self):
        group = self.page.build_subview_switch_group()
        self.assertEqual(names(group), {'structure': 'Outline'})
        for name, label in (('files', 'Files'), ('stats', 'Statistics'),
                            ('structure', 'Outline')):
            group.set_active_name(name)
            self.assertEqual(names(group), {name: label})

    def test_every_tab_has_a_short_name(self):
        for group, options in (
                (self.sidebar.build_panel_switch_group(),
                 self.sidebar.PANEL_SWITCH_OPTIONS),
                (self.page.build_subview_switch_group(),
                 self.page.SUBVIEW_OPTIONS)):
            for option in options:
                group.set_active_name(option[0])
                self.assertEqual(list(names(group)), [option[0]])

    def test_name_survives_hiding_and_showing_other_tabs(self):
        sidebar = self.sidebar.Sidebar()
        group = self.sidebar.build_panel_switch_group()
        for option in self.sidebar.PANEL_SWITCH_OPTIONS:
            sidebar.add_named(Gtk.Box(), option[0])
        sidebar.register_switch_group('git', group)
        sidebar.set_visible_child_name('git')
        for visible in (False, True):
            sidebar.set_switch_option_visible('ai_agent', visible)
            self.assertEqual(names(group), {'git': 'Git'})
            sidebar.set_switch_option_visible('symbols', visible)
            self.assertEqual(names(group), {'git': 'Git'})

    def test_names_hardly_widen_the_row(self):
        for group in (self.sidebar.build_panel_switch_group(),
                      self.page.build_subview_switch_group()):
            widths = []
            for index in range(group.get_n_toggles()):
                group.set_active(index)
                widths.append(minimum(group))
            self.assertLess(max(widths), group.get_n_toggles() * 60)


if __name__ == '__main__':
    unittest.main()
