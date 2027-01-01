#!/usr/bin/env python3
# Copyright (C) 2026-present Sam-Fic
# SPDX-License-Identifier: GPL-3.0-or-later

'''Where labels and citations are used, and how to-dos are marked as done.'''

import builtins
import contextlib
import os
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..'))
builtins._ = getattr(builtins, '_', lambda message: message)

import gi
gi.require_version('Gdk', '4.0')
gi.require_version('Gtk', '4.0')
gi.require_version('Adw', '1')
gi.require_version('GtkSource', '5')
from gi.repository import Adw, Gdk, Gtk, GtkSource

from setzer.document.project_labels import ClosedFile
from setzer.document.usages import Usage, find_usages

gtk_ready = Gtk.init_check() and Gdk.Display.get_default() is not None
if gtk_ready:
    from setzer.workspace.sidebar.document_structure_page import item_details
    from setzer.workspace.sidebar.document_structure_page import todos

MAIN = r'''\input{part}
See \ref{a} and \cite{k, m}.
% \ref{a} \cite{k}
\cref{b,a} twice \ref{a}
\ref{ab} \cite{kk}
'''


class UsagesTest(unittest.TestCase):

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.main = os.path.join(directory.name, 'main.tex')
        part = os.path.join(directory.name, 'part.tex')
        for filename, text in ((self.main, MAIN), (part, 'x\n  \\ref{a}\\citep{k}\n')):
            with open(filename, 'w', encoding='utf-8') as file:
                file.write(text)
        self.provider = SimpleNamespace(
            document=None, integrated_includes={},
            workspace=SimpleNamespace(get_document_by_filename=lambda name: None),
            get_files_main=lambda: {'filename': self.main})

    def places(self, kind, name):
        return [(os.path.basename(usage.filename), usage.line)
                for usage in find_usages(self.provider, kind, name)]

    def test_labels_in_all_files(self):
        self.assertEqual(self.places('label', 'a'), [
            ('main.tex', 1), ('main.tex', 3), ('part.tex', 1)])
        self.assertEqual(self.places('label', 'missing'), [])

    def test_citations_in_all_files(self):
        self.assertEqual(
            self.places('citation', 'k'), [('main.tex', 1), ('part.tex', 1)])
        self.assertEqual(self.places('citation', 'm'), [('main.tex', 1)])

    def test_open_document_uses_the_text_in_the_editor(self):
        document = SimpleNamespace(
            get_all_text=lambda: '\n\n\\ref{new}', is_typst_document=lambda: False,
            get_filename=lambda: self.main,
            parser=SimpleNamespace(symbols={'included_latex_files': []}))
        self.provider.document = document
        self.provider.workspace.get_document_by_filename = (
            lambda name: document if name == self.main else None)
        self.assertEqual(find_usages(self.provider, 'label', 'new'), [
            Usage(document, self.main, 2, '\\ref{new}')])

    def test_line_in_a_closed_file(self):
        file = ClosedFile('x.tex', 'a\nb \\label{l}\n')
        self.assertEqual(file.get_line(file.labels[0][1]), 1)
        self.assertEqual(file.get_line(0), 0)


@unittest.skipUnless(gtk_ready, 'needs a display')
class DetailsTest(unittest.TestCase):

    def test_innermost_section(self):
        document = SimpleNamespace(parser=SimpleNamespace(symbols={'blocks': [
            [0, 90, 0, 9, 'section', 'One'], [10, 40, 1, 4, 'subsection', 'Two'],
            [20, 30, 2, 3, 'figure', None], [91, None, 10, None, 'section', 'Three']]}))
        self.assertEqual(
            [item_details.get_section_title(document, offset)
             for offset in (5, 25, 60, 200)], ['One', 'Two', 'One', 'Three'])

    def test_usage_list(self):
        Adw.init()
        popover = item_details.DetailsPopover('a')
        show = mock.Mock()
        usage = Usage(None, '/home/user/main.tex', 4, '\\ref{a} & <b>')
        popover.add_usages([usage], show)
        popover.usage_list.emit(
            'row-activated', popover.usage_list.get_row_at_index(0))
        show.assert_called_once_with(usage)


@unittest.skipUnless(gtk_ready, 'needs a display')
class MarkAsDoneTest(unittest.TestCase):

    def check(self, text, todo, edit=''):
        buffer = GtkSource.Buffer()
        buffer.set_text(text)
        document = SimpleNamespace(
            source_buffer=buffer, user_action_group=contextlib.nullcontext)
        section = object.__new__(todos.TodosSection)
        section.data_provider = SimpleNamespace(workspace=SimpleNamespace(
            get_all_documents=lambda: [document]))
        with mock.patch.object(todos, 'show_toast') as toast:
            done = section.mark_as_done([todo, text.index(todo), document])
        if not done:
            toast.assert_not_called()
            return False
        self.assertNotIn(todo, buffer.get_property('text'))
        buffer.insert(buffer.get_start_iter(), edit)
        toast.call_args.kwargs['on_button_clicked']()
        self.assertEqual(buffer.get_property('text'), edit + text)
        return True

    def test_undo_restores_the_text(self):
        for edit in ('', 'new line\n'):
            for text in ('a\n% TODO: x\nb', 'a\n  % TODO: x\n  b\n', '% TODO: x',
                         'a\n\n% TODO: x\n\n% b\n'):
                with self.subTest(text=text, edit=edit):
                    self.assertTrue(self.check(text, 'TODO: x', edit))

    def test_undo_of_the_command(self):
        self.assertTrue(self.check('\\todo{a}\n\\todo{b}\n', '\\todo{b}'))


if __name__ == '__main__':
    unittest.main()
