#!/usr/bin/env python3
# Copyright (C) 2026-present Sam-Fic
# SPDX-License-Identifier: GPL-3.0-or-later

r'''The \label commands of a project, also in files that are not open.'''

import builtins
import os
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
builtins._ = lambda s: s

from setzer.document.project_labels import ProjectLabels


class ProjectLabelsTest(unittest.TestCase):

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = directory.name
        self.write('main.tex', '\\input{parts/one}\n\\label{sec:main}\n\\ref{fig:a}\n')
        self.write('parts/one.tex',
                   'æ % \\label{no}\n\\label{fig:a}\\input{parts/two}\\input{main}')
        self.write('parts/two.tex', '\\label{tab:b}\\input{missing}')
        self.open = dict()
        self.project = ProjectLabels(SimpleNamespace(
            get_document_by_filename=lambda filename: self.open.get(filename)))

    def file(self, name):
        return os.path.join(self.path, name)

    def write(self, name, text):
        os.makedirs(os.path.dirname(self.file(name)), exist_ok=True)
        with open(self.file(name), 'w', encoding='utf-8') as file:
            file.write(text)

    def get_labels(self):
        documents, files = self.project.get_files(self.file('main.tex'))
        return documents, {file.get_displayname(): file.labels for file in files}

    def test_follows_includes_from_the_main_file(self):
        documents, labels = self.get_labels()
        self.assertEqual(documents, [])
        self.assertEqual(labels, {
            'main.tex': [('sec:main', 18)], 'one.tex': [('fig:a', 15)],
            'two.tex': [('tab:b', 0)]})

    def test_open_files_come_from_the_editor(self):
        document = SimpleNamespace(parser=SimpleNamespace(
            symbols={'included_latex_files': {('parts/two.tex', 0)}}))
        self.open[self.file('main.tex')] = document
        documents, labels = self.get_labels()
        self.assertEqual(documents, [document])
        self.assertEqual(list(labels), ['two.tex'])
        # Not loaded yet after a restart: use the file.
        document._content_pending = True
        documents, labels = self.get_labels()
        self.assertEqual(documents, [])
        self.assertEqual(len(labels), 3)

    def test_reads_a_file_again_only_after_a_change(self):
        self.get_labels()
        with mock.patch('builtins.open') as read:
            self.assertEqual(len(self.get_labels()[1]), 3)
        read.assert_not_called()
        self.write('parts/two.tex', '\\label{tab:new}')
        self.assertEqual(self.get_labels()[1]['two.tex'], [('tab:new', 0)])

    def test_no_latex_project(self):
        self.assertEqual(self.project.get_files(None), ([], []))
        self.assertEqual(self.project.get_files('/main.typ'), ([], []))


if __name__ == '__main__':
    unittest.main()
