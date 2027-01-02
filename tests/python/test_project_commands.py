#!/usr/bin/env python3
# coding: utf-8

# Copyright (C) 2026-present Sam-Fic
# SPDX-License-Identifier: GPL-3.0-or-later

'''Commands the document defines are suggested in all of its files, and the
search bar can search in all of them.'''

import builtins
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
builtins._ = getattr(builtins, '_', lambda message: message)

from setzer.document.autocomplete.project_commands import (
    ProjectCommands, find_commands, merge_items)
from setzer.document.project_sources import ProjectSources
from setzer.document.search.project_search import (
    MAX_MATCHES, ProjectSearch, find_neighbour, find_position)


class FakeDocument(object):

    def __init__(self, filename, text):
        self.filename = filename
        self.text = text

    def get_filename(self):
        return self.filename

    def get_all_text(self):
        return self.text

    def get_displayname(self):
        return 'Untitled'


class FakeWorkspace(object):

    def __init__(self, main_filename, folder=None):
        self.main_filename = main_filename
        self.folder = folder
        self.documents = dict()

    @property
    def open_latex_documents(self):
        return list(self.documents.values())

    def open(self, filename, text):
        self.documents[filename] = FakeDocument(filename, text)
        return self.documents[filename]

    def get_document_by_filename(self, filename):
        return self.documents.get(filename)

    def get_root_or_active_latex_document(self, document=None):
        return document

    def resolve_project_root_filename(self, document):
        return None

    def get_fragment_main_filename(self, document):
        return None if document.filename == self.main_filename else self.main_filename

    def get_opened_project_folder(self, document):
        return self.folder


class ProjectTest(unittest.TestCase):

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = folder.name
        self.main = self.write('main.tex', '\n'.join((
            r'\documentclass{article}', r'\usepackage{amsmath,macros}',
            r'\newcommand{\vect}[1]{\mathbf{#1}}', r'\begin{document}',
            r'Alpha result', r'\input{chapters/one}', r'\input{chapters/two}',
            r'\bibliography{refs}', r'\end{document}')))
        self.one = self.write('chapters/one.tex', 'One result, two Results\n')
        self.two = self.write('chapters/two.tex', '\n\n\t    Second result\n')
        self.write('macros.sty', '\\newcommand{\\fromstyle}{x}\n\\def\\inner@name{}\n')
        self.write('refs.bib', '@book{a, title={A result}}\n')
        self.workspace = FakeWorkspace(self.main)

    def write(self, name, text):
        filename = os.path.join(self.folder, name)
        os.makedirs(os.path.dirname(filename), exist_ok=True)
        Path(filename).write_text(text, encoding='utf-8')
        return filename


class FindCommandsTest(unittest.TestCase):

    def check(self, source, *expected):
        self.assertEqual([item[:2] for item in find_commands(source)], list(expected))

    def test_number_of_arguments(self):
        for source, count in (
                (r'\newcommand{\foo}{x}', 0),
                (r'\newcommand*\foo[2]{#1#2}', 2),
                (r'\newcommand{\foo}[3][default]{#1}', 2),
                (r'\renewcommand { \foo } [1] {#1}', 1),
                (r'\providecommand\foo{x}', 0),
                (r'\DeclareRobustCommand{\foo}[1]{#1}', 1),
                (r'\newcommandx{\foo}[3][1=a, 3=b]{#1}', 1),
                (r'\DeclareMathOperator*{\foo}{foo}', 0),
                (r'\DeclarePairedDelimiter{\foo}{|}{|}', 1),
                (r'\DeclarePairedDelimiterX{\foo}[2]{<}{>}{#1,#2}', 2),
                (r'\NewDocumentCommand{\foo}{s O{a m} m +m}{#2}', 2),
                (r'\NewDocumentCommand\foo{d() t+ v}{#1}', 1),
                (r'\def\foo#1#2{#1}', 2),
                (r'\def\foo#1 to #2{#1}', 0),
                (r'\let\foo=\bar', 0)):
            with self.subTest(source):
                self.check(source, ('foo', count))

    def test_not_a_definition(self):
        self.check(r'\letter{\foo} \default\foo \define\foo \newcommandfoo\bar')
        self.check('% \\newcommand{\\foo}{x}\n'
                   '\\begin{verbatim}\n\\newcommand{\\bar}{x}\n\\end{verbatim}\n'
                   '\\def\\secret@name{x} \\newcommand{\\last}{x}', ('last', 0))

    def test_unfinished_definitions(self):
        self.check(r'\newcommand{\foo', ('foo', 0))
        self.check(r'\newcommand{\foo}[', ('foo', 0))
        self.check(r'\NewDocumentCommand\foo{O{', ('foo', 0))
        self.check(r'\NewDocumentCommand\foo', ('foo', 0))


class ProjectCommandsTest(ProjectTest):

    def get(self, document, offset=None):
        return [(item['command'], item['source']) for item in
                self.commands.get_items(document, offset)]

    def setUp(self):
        ProjectTest.setUp(self)
        self.commands = ProjectCommands(self.workspace)

    def test_main_file_is_closed(self):
        chapter = self.workspace.open(self.two, r'\ve')
        self.assertEqual(self.get(chapter), [
            (r'\fromstyle', 'macros.sty'), (r'\vect{•}', 'main.tex')])

    def test_changes_that_are_not_saved_count(self):
        chapter = self.workspace.open(self.two, '')
        main = self.workspace.open(self.main, r'\newcommand{\fresh}{x}\input{chapters/two}')
        self.assertEqual(self.get(chapter), [(r'\fresh', 'main.tex')])
        main.text = r'\newcommand{\other}{x}'
        self.assertEqual(self.get(chapter), [(r'\other', 'main.tex')])

    def test_open_main_file_without_a_project_folder(self):
        self.workspace.main_filename = None
        self.write('chapters/two.tex', r'\input{chapters/part}')
        part = self.workspace.open(self.write('chapters/part.tex', ''), '')
        self.assertEqual(self.get(part), [])
        self.workspace.open(self.two, r'\input{chapters/part}')
        self.workspace.open(self.main, Path(self.main).read_text())
        self.assertIn((r'\vect{•}', 'main.tex'), self.get(part))

    def test_defined_in_another_chapter(self):
        self.write('chapters/one.tex', r'\newcommand{\chapterone}{x}')
        chapter = self.workspace.open(self.two, '')
        self.assertIn((r'\chapterone', 'one.tex'), self.get(chapter))

    def test_name_in_its_own_definition(self):
        text = r'\newcommand{\vec'
        main = self.workspace.open(self.main, text)
        self.assertEqual(self.get(main, text.index(r'\vec')), [])

    def test_document_that_was_never_saved(self):
        document = FakeDocument(None, r'\newcommand{\foo}{x}')
        self.assertEqual(self.get(document), [(r'\foo', '')])

    def test_merge(self):
        def items(*commands):
            return [{'command': command} for command in commands]

        def merge(word, own, other, top=None):
            return [item['command'] for item in
                    merge_items(word, items(*own), items(*other), top)]
        own = (r'\real', r'\Real', r'\vec{•}')
        self.assertEqual(merge(r'\re', own, [r'\ref{•}']), [r'\real', r'\Real', r'\ref{•}'])
        self.assertEqual(merge(r'\Re', own, [r'\Re']), [r'\Real', r'\real', r'\Re'])
        self.assertEqual(merge(r'\v', own, [r'\vec{•}', r'\vee']), [r'\vec{•}', r'\vee'])
        # Only similar to what was typed.
        self.assertEqual(merge(r'\vec', own, [r'\overbrace']), [r'\vec{•}'])
        self.assertEqual(merge(r'\x', own, [r'\xi']), [r'\xi'])
        self.assertEqual(merge('v', own, [r'\vee']), [r'\vee'])
        self.assertEqual(merge(r'\re', own, [r'\ref{•}'], r'\ref{•}')[0], r'\ref{•}')


class ProjectSearchTest(ProjectTest):

    def setUp(self):
        ProjectTest.setUp(self)
        self.search = ProjectSearch(self.workspace)
        self.chapter = self.workspace.open(self.two, '\n\n\t    Second result\n')

    def names(self, results):
        return [(name, len(found)) for filename, name, found in results.files]

    def test_all_files_in_the_order_of_the_document(self):
        results = self.search.search(self.chapter, 'result')
        self.assertEqual(self.names(results), [
            ('main.tex', 1), (os.path.join('chapters', 'one.tex'), 2),
            (os.path.join('chapters', 'two.tex'), 1), ('refs.bib', 1)])
        match = results.matches[3]
        self.assertEqual((match.line, match.column, match.text),
                         (2, 12, 'Second result'))
        self.assertEqual(match.text[match.bold_start:match.bold_end], 'result')

    def test_options(self):
        def count(query, **options):
            return len(self.search.search(self.chapter, query, **options).matches)
        self.assertEqual(count('result', case_sensitive=True), 4)
        self.assertEqual(count('result', whole_word=True), 4)
        self.assertEqual(count('^One|^Alpha', regex=True), 2)
        self.assertEqual(count('^One|^Alpha'), 0)
        self.assertEqual(count('x*', regex=True), 1)
        self.assertEqual(count(''), 0)
        self.assertTrue(self.search.search(self.chapter, '(', regex=True).error)

    def test_unsaved_changes(self):
        self.chapter.text = 'nothing'
        self.assertEqual(len(self.search.search(self.chapter, 'result').matches), 4)

    def test_long_line(self):
        self.chapter.text = 'a' * 500 + 'needle' + 'b' * 500
        match = self.search.search(self.chapter, 'needle').matches[0]
        self.assertLess(len(match.text), 260)
        self.assertEqual(match.text[match.bold_start:match.bold_end], 'needle')

    def test_limit(self):
        self.chapter.text = 'e' * (MAX_MATCHES + 5)
        results = self.search.search(self.chapter, 'e')
        self.assertTrue(results.truncated)
        self.assertEqual(len(results.matches), MAX_MATCHES)

    def test_opened_folder(self):
        self.write('notes.tex', 'a result')
        self.write('build/old.tex', 'a result')
        self.write('.hidden/old.tex', 'a result')
        self.assertNotIn(('notes.tex', 1), self.names(
            self.search.search(self.chapter, 'result')))
        self.workspace.folder = self.folder
        names = self.names(self.search.search(self.chapter, 'result'))
        self.assertEqual(names[-1], ('notes.tex', 1))
        self.assertEqual(len(names), 5)

    def test_file_that_includes_itself(self):
        self.write('chapters/one.tex', '\\input{chapters/one}\\input{main} result')
        self.assertEqual(len(self.search.search(self.chapter, 'result').files), 4)

    def test_main_file_is_missing(self):
        os.remove(self.main)
        self.assertEqual([source.filename for source in
                          ProjectSources(self.workspace).get_sources(self.chapter)],
                         [self.two])

    def test_next_and_previous(self):
        results = self.search.search(self.chapter, 'result')
        match = results.matches[2]
        position = match.filename, match.start, match.end
        self.assertEqual(find_position(results, *position), 2)
        self.assertEqual(find_neighbour(results, *position, True), (3, False))
        self.assertEqual(find_neighbour(results, *position, False), (1, False))
        last = results.matches[-1]
        position = last.filename, last.start, last.end
        self.assertEqual(find_neighbour(results, *position, True), (0, True))
        self.assertEqual(find_neighbour(results, self.main, 0, 0, False), (4, True))

    def test_next_from_a_file_without_matches(self):
        self.write('chapters/one.tex', 'nothing')
        results = self.search.search(self.chapter, 'result')
        self.assertEqual(find_neighbour(results, self.one, 0, 0, True), (1, False))
        self.assertEqual(find_neighbour(results, self.one, 0, 0, False), (0, False))


if __name__ == '__main__':
    unittest.main()
