#!/usr/bin/env python3
# Copyright (C) 2026-present Sam-Fic
# SPDX-License-Identifier: GPL-3.0-or-later

'''Creating a file in the project and including it in the main document.'''

import builtins
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
builtins._ = lambda s: s

import gi
gi.require_version('Gtk', '4.0')
gi.require_version('Gdk', '4.0')
gi.require_version('Adw', '1')
from gi.repository import Adw, Gdk, Gtk

from setzer.document.include_edit import get_include_edit

gtk_ready = Gtk.init_check() and Gdk.Display.get_default() is not None

if gtk_ready:
    Adw.init()
    from setzer.dialogs.new_project_file import new_project_file

MAIN = '''\\documentclass{article}
\\begin{document}
One | two
% \\bibliography{no}

Three
\\end{document}
'''


class IncludeEditTest(unittest.TestCase):

    def edit(self, text, path='sections/new.tex', cursor=None):
        if cursor is None:
            cursor = max(text.find('|'), 0)
        offset, inserted = get_include_edit(text, path, cursor)
        return text[:offset] + inserted + text[offset:]

    def test_below_the_line_of_the_cursor(self):
        self.assertEqual(self.edit(MAIN), MAIN.replace(
            'One | two\n', 'One | two\n\\input{sections/new}\n'))

    def test_on_an_empty_line(self):
        self.assertEqual(self.edit(MAIN, cursor=MAIN.index('\nThree')),
                         MAIN.replace('\n\nThree', '\n\\input{sections/new}\nThree'))

    def test_at_the_end_when_the_cursor_is_outside_the_text(self):
        expected = MAIN.replace('Three\n', 'Three\n\\input{sections/new}\n')
        self.assertEqual(self.edit(MAIN, cursor=0), expected)
        self.assertEqual(self.edit(MAIN, cursor=len(MAIN)), expected)
        self.assertEqual(self.edit(MAIN, cursor=MAIN.index('\\end')), expected)
        text = MAIN.replace('\\end', '\\bibliographystyle{x}\n\\bibliography{a}\n\\end')
        self.assertEqual(self.edit(text, cursor=0), text.replace(
            'Three\n', 'Three\n\\input{sections/new}\n'))

    def test_text_and_end_on_one_line(self):
        self.assertEqual(
            self.edit('\\begin{document}a|b\\end{document}'),
            '\\begin{document}a|b\n\\input{sections/new}\n\\end{document}')

    def test_main_file_without_document_environment(self):
        self.assertEqual(self.edit('a'), 'a\n\\input{sections/new}\n')
        self.assertEqual(self.edit(''), '\\input{sections/new}\n')

    def test_bibliography(self):
        self.assertEqual(self.edit(MAIN, 'b.bib'), MAIN.replace(
            '\\end', '\\bibliographystyle{plain}\n\\bibliography{b}\n\\end'))
        text = MAIN.replace('\\end', '\\bibliography{a}\n\\end')
        self.assertEqual(self.edit(text, 'b.bib'), text.replace('{a}', '{a,b}'))

    def test_biblatex(self):
        text = '\\usepackage[x]{biblatex}\n' + MAIN
        self.assertEqual(self.edit(text, 'b.bib'), text.replace(
            '{biblatex}\n', '{biblatex}\n\\addbibresource{b.bib}\n'))
        text = '\\addbibresource{a.bib}\n' + text
        self.assertIn('{biblatex}\n\\addbibresource{b.bib}\n', self.edit(text, 'b.bib'))


@unittest.skipUnless(gtk_ready, 'needs a display')
class NewProjectFileTest(unittest.TestCase):

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = directory.name
        self.main = os.path.join(self.path, 'main.tex')
        self.buffer = Gtk.TextBuffer(text=MAIN)
        self.buffer.place_cursor(self.buffer.get_start_iter())
        self.document = mock.MagicMock(source_buffer=self.buffer)
        self.workspace = mock.Mock()
        self.workspace.open_document_by_filename.return_value = self.document
        self.dialog = new_project_file.NewProjectFileDialog(None, self.workspace)
        with mock.patch.object(new_project_file.view.NewProjectFileView, 'present'):
            self.dialog.run(self.main)
        self.view = self.dialog.view

    def create(self, name):
        self.view.name_row.set_text(name)
        if self.view.create_button.get_sensitive():
            self.view.create_button.emit('clicked')

    def opened(self):
        return [os.path.relpath(call.args[0], self.path) for call
                in self.workspace.open_document_by_filename.call_args_list]

    def test_creates_includes_and_opens(self):
        self.create('sections/new')
        self.assertEqual(os.path.getsize(os.path.join(self.path, 'sections/new.tex')), 0)
        self.assertIn('\\input{sections/new}\n', self.buffer.get_property('text'))
        self.assertEqual(self.opened(), ['main.tex', 'sections/new.tex'])

    def test_without_including(self):
        self.view.include_row.set_active(False)
        self.view.type_row.set_selected(1)
        self.create('more')
        self.assertTrue(os.path.isfile(os.path.join(self.path, 'more.bib')))
        self.assertEqual(self.buffer.get_property('text'), MAIN)
        self.assertEqual(self.opened(), ['more.bib'])

    def test_extension_picks_the_type(self):
        self.create('refs.bib')
        self.assertEqual(self.view.type_row.get_selected(), 1)
        self.assertEqual(os.listdir(self.path), ['refs.bib'])

    def test_never_overwrites(self):
        with open(os.path.join(self.path, 'old.tex'), 'w') as file:
            file.write('text')
        self.create('old')
        self.assertFalse(self.view.create_button.get_sensitive())
        self.assertTrue(self.view.message.has_css_class('error'))
        with open(os.path.join(self.path, 'old.tex')) as file:
            self.assertEqual(file.read(), 'text')

    def test_names_that_cannot_be_used(self):
        for name in ('', '  ', '../out', '/tmp/x', 'a/', 'a{b', 'a%b', '.tex', 'a//b'):
            self.create(name)
            self.assertFalse(self.view.create_button.get_sensitive(), name)
        self.assertEqual(os.listdir(self.path), [])

    def test_folder_that_cannot_be_written(self):
        with mock.patch.object(new_project_file.os, 'makedirs',
                               side_effect=PermissionError('no')):
            self.create('sections/new')
        self.assertTrue(self.view.message.has_css_class('error'))
        self.assertEqual(self.opened(), [])


if __name__ == '__main__':
    unittest.main()
