#!/usr/bin/env python3
# Copyright (C) 2026-present Sam-Fic
# SPDX-License-Identifier: GPL-3.0-or-later

r'''The bibliography in the sidebar and inserting \cite commands.'''

import builtins
import os
import sys
import tempfile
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

from setzer.document.bibtex import citations

gtk_ready = Gtk.init_check() and Gdk.Display.get_default() is not None

if gtk_ready:
    from setzer.workspace.sidebar.document_structure_page import bibliography

BIB = r'''@article{ruddick2024,
  title = {{HYPERNETS}}: Water \& Land},
  author = {Ruddick, Kevin and Brando, Vittorio and De Vis, Pieter},
  journal = {Frontiers},
  date = {2024-04-10}
}

@book{adams1999,
  title = {Oceans},
  author = {{World Health Organization}},
  year = 1999
}
'''.replace('{{HYPERNETS}}: Water', '{{{HYPERNETS}}: Water')


class CitationsTest(unittest.TestCase):

    def test_cited_keys(self):
        text = (r'\cite{a} \citep[see][p. 2]{b, c} \autocites[1]{d}[2]{e} '
                r'\nocite{*} \parencite*{f} \ref{no} \Cite{g}')
        self.assertEqual(citations.extract_cited_keys(text),
                         {'a', 'b', 'c', 'd', 'e', 'f', 'g', '*'})

    def test_new_citation(self):
        self.assertEqual(citations.get_citation_edit('Text ', '', 'k'), (0, r'\cite{k}'))
        self.assertEqual(citations.get_citation_edit(r'\ref{a', '}', 'k'), (0, r'\cite{k}'))

    def test_add_to_the_citation_at_the_cursor(self):
        edit = citations.get_citation_edit
        self.assertEqual(edit(r'\cite{', '}', 'k'), (0, 'k'))
        self.assertEqual(edit(r'\citep[p. 1]{a', '}', 'k'), (0, ', k'))
        self.assertEqual(edit(r'\cite{a,', '}', 'k'), (0, ' k'))
        self.assertEqual(edit(r'\cite{', 'b}', 'k'), (0, 'k, '))
        self.assertEqual(edit(r'\cite{a}', '', 'k'), (-1, ', k'))
        self.assertEqual(edit(r'\cite{a} ', '', 'k'), (0, r'\cite{k}'))

    def test_authors(self):
        self.assertEqual(citations.format_authors('Kevin Ruddick'), 'Ruddick')
        self.assertEqual(citations.format_authors('A, B and C, D'), 'A & C')
        self.assertEqual(citations.format_authors('A, B and C, D and E, F'), 'A et al.')
        self.assertEqual(citations.format_authors('A, B and others'), 'A et al.')
        self.assertEqual(citations.format_authors(''), '')


@unittest.skipUnless(gtk_ready and hasattr(Adw, 'SidebarItem'),
                     'needs a display and libadwaita 1.9')
class BibliographySectionTest(unittest.TestCase):

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = directory.name
        self.write('refs.bib', BIB)
        self.write('main.tex', '\\input{part}\n% \\cite{adams1999}\n')
        self.write('part.tex', r'\citep{ruddick2024}')
        self.document = None
        workspace = SimpleNamespace(
            get_document_by_filename=lambda filename: None,
            get_active_document=lambda: self.document)
        self.provider = SimpleNamespace(
            workspace=workspace, connect=mock.Mock(),
            get_bibliographies=lambda: [{'filename': self.file('refs.bib')}],
            get_files_main=lambda: {'filename': self.file('main.tex')})
        patch = mock.patch.object(
            bibliography.bibliography_section_view.ServiceLocator,
            'get_main_window', lambda: None)
        patch.start()
        self.addCleanup(patch.stop)
        self.section = bibliography.BibliographySection(self.provider)
        self.section.view.get_mapped = lambda: True
        self.section.update_items()

    def file(self, name):
        return os.path.join(self.path, name)

    def write(self, name, text):
        with open(self.file(name), 'w', encoding='utf-8') as file:
            file.write(text)

    def titles(self):
        items = self.section.view.sidebar.get_items()
        return [items.get_item(i).get_title() for i in range(items.get_n_items())]

    def shown(self):
        view = self.section.view
        return [item.item_data[1]['key'] for item in view._items
                if view._matches(item)]

    def switch_labels(self):
        switch = self.section.view.group_switch
        return [switch.get_toggle(i).get_label() for i in range(2)]

    def test_entries(self):
        entries = self.section.files[0]['entries']
        self.assertEqual([entry['key'] for entry in entries],
                         ['ruddick2024', 'adams1999'])
        self.assertEqual(entries[0]['title'], 'HYPERNETS: Water & Land')
        self.assertEqual(entries[0]['subtitle'], 'Ruddick et al. 2024 · ruddick2024')
        self.assertEqual(entries[1]['subtitle'],
                         'World Health Organization 1999 · adams1999')
        self.assertEqual(entries[1]['line'], 7)
        self.assertEqual(self.titles(), [
            'Ruddick et al. 2024', 'World Health Organization 1999'])
        # The list only has author and year, the rest is in the tooltip.
        self.assertEqual(
            self.section.view._items[0].get_tooltip(),
            'HYPERNETS: Water & Land\nRuddick et al. 2024 · ruddick2024')

    def test_cited_and_unused_groups(self):
        view = self.section.view
        self.assertTrue(view.group_bar.get_visible())
        self.assertEqual(self.switch_labels(), ['Cited (1)', 'Unused (1)'])
        self.assertEqual(self.shown(), ['ruddick2024'])
        view.group_switch.set_active_name('unused')
        self.assertEqual(self.shown(), ['adams1999'])
        # Everything is cited now: do not stay in the empty group.
        self.write('part.tex', r'\nocite{*}')
        self.section.update_items()
        self.assertEqual(self.switch_labels(), ['Cited (2)', 'Unused (0)'])
        self.assertEqual(self.shown(), ['ruddick2024', 'adams1999'])

    def test_no_groups_when_citations_are_not_known(self):
        self.provider.get_files_main = lambda: {'filename': self.file('main.typ')}
        self.section.update_items()
        self.assertFalse(self.section.view.group_bar.get_visible())
        self.assertEqual(self.shown(), ['ruddick2024', 'adams1999'])

    def test_search_goes_to_the_group_with_results(self):
        self.section.view.filter_items('oceans')
        self.assertEqual(self.switch_labels(), ['Cited (0)', 'Unused (1)'])
        self.assertEqual(self.shown(), ['adams1999'])

    def test_same_author_and_year_also_show_the_title(self):
        self.write('refs.bib', BIB + '@misc{r, author={Ruddick, K and A, B and C, D}, year=2024, title={Other}}')
        self.section.update_items()
        subtitles = {item.item_data[1]['key']: item.get_subtitle() or None
                     for item in self.section.view._items}
        self.assertEqual(subtitles, {
            'ruddick2024': 'HYPERNETS: Water & Land', 'r': 'Other',
            'adams1999': None})

    def test_unused_entries_in_all_files_of_the_project(self):
        cited, unused = self.section.files[0]['entries']
        self.assertTrue(self.section.is_cited(cited))
        self.assertFalse(self.section.is_cited(unused))
        self.write('part.tex', r'\nocite{*} changed')
        self.section.update_items()
        self.assertTrue(self.section.is_cited(unused))

    def test_search_finds_every_author_and_the_journal(self):
        view = self.section.view
        self.assertEqual(view.filter_items('brando 2024'), 1)
        self.assertEqual(view.filter_items('FRONTIERS'), 1)
        self.assertEqual(view.filter_items('nothing'), 0)
        self.assertEqual(view.filter_items(''), 2)

    def test_no_work_while_hidden(self):
        self.section.view.get_mapped = lambda: False
        self.write('refs.bib', '')
        with mock.patch.object(self.section, '_read') as read:
            self.section.update_items()
        read.assert_not_called()
        self.section.view.get_mapped = lambda: True
        self.section._on_map(None)
        self.assertEqual(self.section.files, [])

    def test_scrolls_again_when_a_new_view_has_its_size(self):
        document = mock.MagicMock(source_buffer=Gtk.TextBuffer(text='a\nb\nc'))
        buffer = document.source_buffer
        buffer.place_cursor(buffer.get_start_iter())
        self.provider.workspace.open_document_by_filename = (
            lambda filename, notify_on_failure: document)
        self.section.show_in_file('refs.bib', {'line': 0})
        reveal, *arguments = document.source_view.add_tick_callback.call_args.args
        view = mock.Mock()
        view.get_height.return_value = 0
        self.assertTrue(reveal(view, None, *arguments))
        self.assertEqual(document.reveal_line.call_count, 1)
        view.get_height.return_value = 100
        self.assertFalse(reveal(view, None, *arguments))
        self.assertEqual(document.reveal_line.call_count, 2)

    def test_insert(self):
        buffer = Gtk.TextBuffer()
        self.document = mock.MagicMock(source_buffer=buffer)
        self.document.is_latex_document.return_value = True
        buffer.set_text('A  B')
        buffer.place_cursor(buffer.get_iter_at_offset(2))
        for entry in self.section.files[0]['entries']:
            self.section.insert_citation(entry)
        self.assertEqual(buffer.get_property('text'),
                         r'A \cite{ruddick2024, adams1999} B')


if __name__ == '__main__':
    unittest.main()
