#!/usr/bin/env python3
# coding: utf-8

# Copyright (C) 2026-present Sam-Fic
# SPDX-License-Identifier: GPL-3.0-or-later

'''The project folder in the Files page, with real widgets.'''

import builtins
from pathlib import Path
import shutil
import tempfile
import time
import unittest

import gi
gi.require_version('Gtk', '4.0')
gi.require_version('Adw', '1')
from gi.repository import Adw, GLib, Gtk

builtins._ = getattr(builtins, '_', lambda text: text)

from setzer.workspace.sidebar.document_structure_page.folder_tree_viewgtk import FolderTree

HAS_DISPLAY = Gtk.init_check()


@unittest.skipUnless(HAS_DISPLAY, 'needs a display')
class FolderTreeTest(unittest.TestCase):

    def setUp(self):
        Adw.init()
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        for name in ('main.tex', 'refs.bib', 'chapters/one.tex',
                     'chapters/two.tex', 'figures/plot.png'):
            path = self.folder / name
            path.parent.mkdir(exist_ok=True)
            path.write_text('x', encoding='utf-8')
        self.activated = []
        self.tree = FolderTree(self.activated.append, lambda filename: None)
        self.window = Gtk.Window(child=self.tree, default_width=300, default_height=500)
        self.window.present()
        self.addCleanup(self.window.destroy)
        self.tree.set_folder(str(self.folder), False)
        self.spin(50)

    def spin(self, milliseconds):
        loop = GLib.MainLoop()
        GLib.timeout_add(milliseconds, loop.quit)
        loop.run()

    def wait_for(self, condition):
        end = time.monotonic() + 8
        while not condition() and time.monotonic() < end:
            self.spin(50)
        self.assertTrue(condition(), self.names())

    def names(self):
        model = self.tree.selection
        return [model.get_item(index).get_item().entry.name
                for index in range(model.get_n_items())]

    def path(self, name):
        return str(self.folder / name)

    def selected(self):
        row = self.tree.selection.get_selected_item()
        return None if row is None else row.get_item().entry.name

    def activate(self, name):
        self.tree._on_activate(self.tree.list_view, self.names().index(name))
        self.spin(30)

    def test_folder_opens_and_closes_and_file_is_reported(self):
        self.assertEqual(self.names(), ['chapters', 'figures', 'main.tex', 'refs.bib'])
        self.activate('chapters')
        self.assertEqual(self.names()[:3], ['chapters', 'one.tex', 'two.tex'])
        self.activate('two.tex')
        self.assertEqual(self.activated, [self.path('chapters/two.tex')])
        self.activate('chapters')
        self.assertNotIn('one.tex', self.names())

    def test_active_file_is_shown_once(self):
        def set_files(name, *others):
            self.tree.set_files(self.path('main.tex'),
                                [self.path(name), *others], self.path(name))
        set_files('chapters/one.tex')
        self.assertEqual(self.selected(), 'one.tex')
        # The user closes the folder: it stays closed when a file is opened
        # in the background.
        self.activate('chapters')
        set_files('chapters/one.tex', self.path('refs.bib'))
        self.assertNotIn('one.tex', self.names())
        self.assertIsNone(self.selected())
        set_files('main.tex')
        self.assertEqual(self.selected(), 'main.tex')

    def test_new_and_removed_files_keep_open_folders(self):
        self.activate('chapters')
        (self.folder / 'appendix').mkdir()
        (self.folder / 'chapters/three.tex').write_text('x', encoding='utf-8')
        self.wait_for(lambda: self.names()[:5] == [
            'appendix', 'chapters', 'one.tex', 'three.tex', 'two.tex'])
        shutil.rmtree(self.folder / 'chapters')
        self.wait_for(lambda: 'chapters' not in self.names())
        self.assertNotIn(self.path('chapters'), self.tree._monitors)

    def test_search_finds_files_in_closed_folders(self):
        self.tree.set_query('one')
        self.spin(50)
        self.assertEqual(self.names(), ['one.tex'])
        row = next(iter(self.tree._bound)).get_child()
        self.assertEqual(row.name.get_text(), 'one.tex')
        self.assertEqual(row.detail.get_text(), 'chapters')
        self.tree.set_query('nothing')
        self.assertEqual(self.tree.stack.get_visible_child_name(), 'empty')
        self.tree.set_query('')
        self.assertEqual(self.names(), ['chapters', 'figures', 'main.tex', 'refs.bib'])

    def test_marks(self):
        self.tree.set_files(self.path('main.tex'), [self.path('refs.bib')], None)
        self.spin(50)
        marks = {}
        for list_item in self.tree._bound:
            row = list_item.get_child()
            marks[row.name.get_text()] = (row.detail.get_text(), row.dot.get_visible())
        self.assertEqual(marks['main.tex'], ('Main Document', False))
        self.assertEqual(marks['refs.bib'], ('', True))


if __name__ == '__main__':
    unittest.main()
