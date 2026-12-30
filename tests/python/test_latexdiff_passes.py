#!/usr/bin/env python3
# coding: utf-8

# Copyright (C) 2026-present Sam-Fic
# SPDX-License-Identifier: GPL-3.0-or-later

"""How often the diff runs LaTeX, with a stand-in for the engine."""

import os
import sys
import tempfile
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from setzer.helpers import latexdiff_compare
from setzer.helpers.latexdiff_compare import LatexdiffComparator


class Engine(LatexdiffComparator):
    """Writes the .aux and .toc the way TeX does.

    The .toc a pass reads is the one the pass before it wrote. The PDF records
    what the pass read, so a stale result shows.
    """

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.runs = 0
        self.pages = 3
        self.mark = 100
        self.break_on = None

    def _run(self, argv, cwd=None, timeout=120, binary=False):
        self.runs += 1
        out = next(a for a in argv if a.startswith('-output-directory='))
        out = out.split('=', 1)[1]
        def read(ending):
            try:
                with open(os.path.join(out, 'main' + ending)) as handle:
                    return handle.read()
            except OSError:
                return ''
        aux, toc = read('.aux'), read('.toc')
        if self.break_on and self.break_on in aux:
            return 1, '', ''
        def write(ending, text):
            with open(os.path.join(out, 'main' + ending), 'w') as handle:
                handle.write(text)
        refs = [l for l in aux.splitlines() if not l.startswith('\\zref')]
        write('.pdf', repr((refs, toc)))
        write('.aux', '\\newlabel{sec}{%d}\n'
                      '\\zref@newlabel{nsd:1:a}{\\posx{%d}}\n'
                      % (self.pages, self.mark))
        write('.toc', 'section on page %d' % self.pages)
        write('.log', '')
        return 0, '', ''


class PassesTest(unittest.TestCase):

    def setUp(self):
        latexdiff_compare._remembered_helpers.clear()
        self.addCleanup(latexdiff_compare._remembered_helpers.clear)
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = folder.name
        self.main = os.path.join(self.folder, 'main.tex')
        self.engine = Engine(self.main)

    def compile(self):
        out = tempfile.mkdtemp(dir=self.folder)
        self.engine.runs = 0
        pdf, _log = self.engine._compile(
            self.folder, out, 'main.tex', time.monotonic() + 60,
            helpers=self.engine._earlier_helpers(self.folder, self.main))
        if pdf is not None:
            self.engine._remember_helpers(self.main, out)
            with open(pdf) as handle:
                self.assertEqual(handle.read(), repr((
                    ['\\newlabel{sec}{%d}' % self.engine.pages],
                    'section on page %d' % self.engine.pages)))
            with open(os.path.join(out, 'main.aux')) as handle:
                self.assertIn('\\posx{%d}' % self.engine.mark, handle.read())
        return pdf

    def test_first_run_starts_from_nothing(self):
        self.compile()
        self.assertEqual(self.engine.runs, 2)

    def test_next_run_needs_one_pass(self):
        self.compile()
        self.compile()
        self.assertEqual(self.engine.runs, 1)

    def test_moved_marks_alone_need_no_extra_pass(self):
        self.compile()
        self.engine.mark = 250
        self.compile()
        self.assertEqual(self.engine.runs, 1)

    def test_changed_page_numbers_run_again(self):
        self.compile()
        self.engine.pages = 4
        self.compile()
        self.assertEqual(self.engine.runs, 2)

    def _build(self, folder, toc):
        for ending, text in (('.aux', '\\newlabel{sec}{3}\n'), ('.toc', toc)):
            with open(os.path.join(folder, 'main' + ending), 'w') as handle:
                handle.write(text)

    def test_first_run_uses_the_normal_build(self):
        self._build(self.folder, 'section on page 3')
        self.compile()
        self.assertEqual(self.engine.runs, 1)

    def test_build_folder_is_used_when_there_is_one(self):
        folder = os.path.join(self.folder, 'build')
        os.mkdir(folder)
        self._build(folder, 'section on page 3')
        self.engine.output_directory = folder
        self.compile()
        self.assertEqual(self.engine.runs, 1)

    def test_outdated_contents_of_the_normal_build_run_again(self):
        self._build(self.folder, 'section on page 2')
        self.compile()
        self.assertEqual(self.engine.runs, 2)

    def test_broken_helper_files_start_over(self):
        self._build(self.folder, 'section on page 3')
        with open(os.path.join(self.folder, 'main.aux'), 'a') as handle:
            handle.write('BROKEN')
        self.engine.break_on = 'BROKEN'
        self.assertIsNotNone(self.compile())

    def test_other_engine_does_not_get_these_files(self):
        self.compile()
        self.engine.engine = 'xelatex'
        self.compile()
        self.assertEqual(self.engine.runs, 2)

    def test_too_many_documents_are_forgotten(self):
        out = os.path.join(self.folder, 'out')
        os.mkdir(out)
        self._build(out, 'x')
        for number in range(30):
            self.engine._remember_helpers(str(number), out)
        self.assertEqual(len(latexdiff_compare._remembered_helpers),
                         latexdiff_compare.MAX_REMEMBERED_DOCUMENTS)


if __name__ == '__main__':
    unittest.main()
