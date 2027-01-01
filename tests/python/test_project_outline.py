#!/usr/bin/env python3
# coding: utf-8

# Copyright (C) 2026-present Sam-Fic
# SPDX-License-Identifier: GPL-3.0-or-later

'''One outline for a document that is split across files.'''

import builtins
import os
from pathlib import Path
import tempfile
import unittest
from unittest import mock

builtins._ = getattr(builtins, '_', lambda text: text)

import gi
gi.require_version('Gtk', '4.0')
gi.require_version('Adw', '1')
from gi.repository import Adw, Gtk

from setzer.document.parser.parser_latex import ParserLaTeX
from setzer.document.project_outline import OutlineFile, ProjectOutline
from setzer.helpers.observable import Observable

HAS_DISPLAY = Gtk.init_check()

LEVELS = {'part': 0, 'chapter': 1, 'section': 2, 'subsection': 3,
          'subsubsection': 4, 'paragraph': 5, 'subparagraph': 6, 'frame': 7, 'file': 8}


class Document(Observable):
    '''An open document. Its text can differ from the file.'''

    def __init__(self, filename, text):
        Observable.__init__(self)
        self.filename = str(filename)
        self.source_buffer = Gtk.TextBuffer(text=text)
        self.parser = ParserLaTeX(self)
        self.parser.initial_parse(text)
        self.collapsed_sections = set()
        self.view = None
        self.reveal_line = mock.Mock()

    def get_filename(self):
        return self.filename

    def place(self, text):
        buffer = self.source_buffer
        content = buffer.get_text(*buffer.get_bounds(), True)
        buffer.place_cursor(buffer.get_iter_at_offset(content.index(text)))
        self.add_change_code('cursor_position_changed')


class Workspace(Observable):

    def __init__(self):
        Observable.__init__(self)
        self.documents = []
        self.active_document = None
        self.show_line_in_pdf = mock.Mock(return_value=False)

    def get_document_by_filename(self, filename):
        return next((document for document in self.documents
                     if document.filename == filename), None)

    def set_active_document(self, document):
        self.active_document = document
        self.add_change_code('new_active_document', document)


class _ProjectFixture(unittest.TestCase):

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.workspace = Workspace()
        self.outline = ProjectOutline(self.workspace, LEVELS)

    def write(self, name, text):
        path = self.folder / name
        path.parent.mkdir(exist_ok=True)
        path.write_text(text, encoding='utf-8')
        return str(path)

    def open(self, name, text=None):
        path = self.folder / name
        document = Document(path, path.read_text() if text is None else text)
        self.workspace.documents.append(document)
        return document

    def entries(self, main='main.tex'):
        filename = str(self.folder / main)
        return self.outline.get_entries(
            self.workspace.get_document_by_filename(filename), filename)[0]

    def titles(self):
        return [' '.join(filter(None, (
            entry.number, os.path.basename(entry.block[5])))) for entry in self.entries()]


class ProjectOutlineTest(_ProjectFixture):

    def setUp(self):
        super().setUp()
        self.write('main.tex',
                   '\\documentclass{article}\n\\section{Introduction}\n'
                   '\\input{sections/methods}\n\\section{Conclusion}\n')
        self.write('sections/methods.tex',
                   '\\section{Methods}\n\\input{sections/data}\n\\subsection{Model}\n')
        self.write('sections/data.tex', '\\subsection{Data}\\label{sec:data}\n')

    def test_closed_files_are_followed_and_numbered_together(self):
        expected = ['1 Introduction', '2 Methods', '2.1 Data', '2.2 Model', '3 Conclusion']
        self.assertEqual(self.titles(), expected)
        self.open('main.tex')
        self.open('sections/data.tex')
        self.assertEqual(self.titles(), expected)

    def test_open_file_is_used_as_it_is_in_the_editor(self):
        self.open('sections/data.tex', '\\subsection{New}\n\\subsection{Newer}\n')
        self.assertEqual(self.titles()[2:5], ['2.1 New', '2.2 Newer', '2.3 Model'])

    def test_file_that_is_not_loaded_yet_is_read_from_disk(self):
        document = self.open('sections/data.tex', '')
        document._content_pending = True
        self.assertIn('2.1 Data', self.titles())

    def test_changed_file_is_read_again(self):
        self.entries()
        path = self.write('sections/data.tex', '\\subsection{Changed data}\n')
        os.utime(path, (1, 1))
        self.assertIn('2.1 Changed data', self.titles())

    def test_unchanged_files_are_read_once(self):
        first = self.entries()
        second = self.entries()
        self.assertIs(first[1].source, second[1].source)

    def test_keys_differ_for_the_same_position_in_two_files(self):
        self.write('main.tex', '\\input{a}\\input{b}')
        self.write('a.tex', '\\section{A}\n')
        self.write('b.tex', '\\section{B}\n')
        entries = self.entries()
        self.assertEqual(self.titles(), ['1 A', '2 B'])
        self.assertNotEqual(entries[0].key, entries[1].key)
        self.assertEqual([entry.key for entry in entries],
                         [entry.key for entry in self.entries()])

    def test_include_loop_ends(self):
        self.write('sections/data.tex', '\\subsection{Data}\n\\input{main}\n\\input{sections/methods}\n')
        self.assertEqual(len(self.titles()), 5)

    def test_files_without_headings_and_missing_files_are_shown(self):
        self.write('main.tex', '\\section{Results}\n\\input{table}\n\\input{missing}\n')
        self.write('table.tex', 'x\n')
        self.assertEqual(self.titles(), ['1 Results', 'table.tex', 'missing.tex'])
        self.assertIsNone(self.entries()[2].source)

    def test_appendix_and_counters_apply_across_files(self):
        self.write('main.tex',
                   '\\documentclass{book}\n\\setcounter{chapter}{3}\n\\input{one}\n'
                   '\\input{appendix}\n\\input{two}\n')
        self.write('one.tex', '\\chapter{One}\n\\section{Inside}\n')
        self.write('appendix.tex', '\\appendix\n')
        self.write('two.tex', '\\chapter{Two}\n\\chapter*{Thanks}\n')
        self.assertEqual(self.titles(), [
            '4 One', '4.1 Inside', 'appendix.tex', 'A Two', 'Thanks'])


@unittest.skipUnless(HAS_DISPLAY, 'needs a display')
class OutlineSidebarTest(_ProjectFixture):

    def setUp(self):
        super().setUp()
        Adw.init()
        from setzer.workspace.sidebar.document_structure_page.structure import StructureSection
        self.write('main.tex', '\\section{Introduction}\n\\input{one}\n\\input{two}\n')
        self.write('one.tex', '\\section{One}\n\\subsection{Inside}\\label{in}\n')
        self.write('two.tex', '\\section{Two}\nText\n')
        self.provider = Observable()
        self.provider.workspace = self.workspace
        self.provider.document = None
        self.provider.get_files_main = lambda: {
            'filename': str(self.folder / 'main.tex'),
            'document': self.workspace.get_document_by_filename(str(self.folder / 'main.tex'))}
        self.section = StructureSection(self.provider)

    def activate(self, document):
        self.provider.document = document
        self.workspace.set_active_document(document)
        self.section.update_items()

    def rows(self):
        rows, row = [], self.section.view.list_box.get_first_child()
        while row is not None:
            rows.append(row)
            row = row.get_next_sibling()
        return rows

    def titles(self):
        return [row._title_text for row in self.rows()]

    def current(self):
        return [row._title_text for row in self.rows() if getattr(row, '_cursor_row', False)]

    def test_chapter_shows_the_whole_document_and_its_section(self):
        two = self.open('two.tex')
        self.activate(two)
        self.assertEqual(self.titles(), ['1 Introduction', '2 One', '2.1 Inside', '3 Two'])
        self.assertEqual(self.current(), ['3 Two'])
        # The main document is the one of the outline, but not the active one.
        main = self.open('main.tex')
        self.activate(main)
        self.provider.document = main
        self.workspace.set_active_document(two)
        self.assertEqual(self.current(), ['3 Two'])
        main.place('Introduction')
        self.assertEqual(self.current(), ['3 Two'])

    def test_file_outside_of_the_main_document_has_its_own_outline(self):
        self.write('notes.tex', '\\section{Notes}\n')
        self.activate(self.open('notes.tex'))
        self.assertEqual(self.titles(), ['1 Notes'])

    def test_section_of_a_closed_file_opens_it(self):
        self.activate(self.open('main.tex'))
        opened = Document(self.folder / 'one.tex', (self.folder / 'one.tex').read_text())
        self.workspace.open_document_by_filename = mock.Mock(return_value=opened)
        self.section.on_row_activated(self.rows()[2])
        self.workspace.open_document_by_filename.assert_called_once_with(
            str(self.folder / 'one.tex'))
        opened.reveal_line.assert_called_once_with(1, mode='top', grab_focus=True)

    def test_section_of_a_closed_file_in_the_pdf_view(self):
        self.activate(self.open('main.tex'))
        self.workspace.show_line_in_pdf.return_value = True
        self.section.on_row_activated(self.rows()[2])
        source, line = self.workspace.show_line_in_pdf.call_args.args
        self.assertIsInstance(source, OutlineFile)
        self.assertEqual(source.get_line_text(line), '\\subsection{Inside}\\label{in}')

    def test_label_of_a_closed_file_is_found_without_opening_it(self):
        self.activate(self.open('main.tex'))
        self.workspace.open_document_by_filename = mock.Mock()
        self.assertEqual(
            self.section.find_label_for_node(self.rows()[2].item_data), 'in')
        self.workspace.open_document_by_filename.assert_not_called()

    def test_changed_closed_file_is_not_edited(self):
        self.activate(self.open('main.tex'))
        node = self.rows()[1].item_data
        opened = Document(self.folder / 'one.tex', 'New line\n\\section{One}\n')
        self.workspace.open_document_by_filename = lambda filename: opened
        self.assertIsNone(self.section._get_document_for_node(node))

    def test_collapsed_section_stays_collapsed_in_the_chapter(self):
        main = self.open('main.tex')
        self.activate(main)
        self.section.toggle_node(self.rows()[1].node_offset)
        self.assertEqual(self.titles(), ['1 Introduction', '2 One', '3 Two'])
        self.activate(self.open('two.tex'))
        self.assertEqual(self.titles(), ['1 Introduction', '2 One', '3 Two'])
        self.assertEqual(len(main.collapsed_sections), 1)

    def test_closed_main_file_while_only_the_bibliography_is_open(self):
        self.section.update_items()
        self.assertEqual(len(self.titles()), 4)


if __name__ == '__main__':
    unittest.main()
