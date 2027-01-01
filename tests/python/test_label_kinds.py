#!/usr/bin/env python3
# Copyright (C) 2026-present Sam-Fic
# SPDX-License-Identifier: GPL-3.0-or-later

'''The labels in the sidebar, grouped by what they are for.'''

import builtins
import os
import sys
import unittest
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
builtins._ = lambda s: s

import gi
gi.require_version('Gtk', '4.0')
gi.require_version('Gdk', '4.0')
gi.require_version('Adw', '1')
from gi.repository import Adw, Gdk, Gtk

from setzer.document.label_kinds import get_label_kind

gtk_ready = Gtk.init_check() and Gdk.Display.get_default() is not None

if gtk_ready:
    from setzer.workspace.sidebar.document_structure_page import labels_viewgtk


class LabelKindTest(unittest.TestCase):

    def test_kinds(self):
        for name, kind in (
                ('fig:map', 'figure'), ('Fig_map', 'figure'), ('tab:a', 'table'),
                ('eq:1', 'equation'), ('subsec:x:y', 'section'),
                ('app:proofs', 'section'), ('lst:code', 'other'),
                ('figures', 'other'), ('sectional-area', 'other'), ('', 'other')):
            self.assertEqual(get_label_kind(name), kind, name)


@unittest.skipUnless(gtk_ready and hasattr(Adw, 'SidebarItem'),
                     'needs a display and libadwaita 1.9')
class LabelsViewTest(unittest.TestCase):

    def setUp(self):
        patch = mock.patch.object(
            labels_viewgtk.ServiceLocator, 'get_main_window', lambda: None)
        patch.start()
        self.addCleanup(patch.stop)
        self.document = SimpleNamespace(get_displayname=lambda: 'main.tex')
        self.model = SimpleNamespace(
            labels=list(), data_provider=SimpleNamespace(document=self.document),
            get_line=lambda label: label[1])
        self.view = labels_viewgtk.LabelsSectionView(self.model)

    def populate(self, *names):
        self.model.labels = [[name, 0, self.document, None] for name in names]
        self.view.populate()
        sections = self.view.sidebar.get_sections()
        return [sections.get_item(i).get_title() or ''
                for i in range(sections.get_n_items())]

    def test_groups(self):
        self.assertEqual(
            self.populate('eq:a', 'fig:a', 'fig:b', 'note', 'sec:a'),
            ['Figures (2)', 'Equations (1)', 'Sections (1)', 'Other (1)'])
        # Clicking uses the label that is on the item.
        self.assertEqual([item.item_data[0] for item in self.view._items],
                         ['fig:a', 'fig:b', 'eq:a', 'sec:a', 'note'])
        self.assertEqual(self.view._items[0].get_tooltip(), 'main.tex')

    def test_same_labels_keep_their_rows_but_not_their_places(self):
        self.populate('eq:a', 'fig:a', 'fig:b')
        items = list(self.view._items)
        self.model.labels = [[name, offset, self.document, None] for name, offset
                             in (('eq:a', 10), ('fig:a', 20), ('fig:b', 30))]
        self.view.populate()
        self.assertEqual(self.view._items, items)
        self.assertEqual([item.item_data[1] for item in items], [20, 30, 10])
        self.assertEqual(items[0].get_subtitle(), 'Line 21')

    def test_no_title_without_known_kinds(self):
        self.assertEqual(self.populate('a', 'b'), [''])
        self.assertEqual(self.populate('fig:a'), ['Figures (1)'])


if __name__ == '__main__':
    unittest.main()
