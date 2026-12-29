#!/usr/bin/env python3
# Copyright (C) 2026-present Sam-Fic
# SPDX-License-Identifier: GPL-3.0-or-later

'''To-dos in LaTeX comments are found, and can be marked as done.'''

import contextlib
import os
import sys
from types import SimpleNamespace
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..'))

import gi
gi.require_version('Gdk', '4.0')
gi.require_version('Gtk', '4.0')
gi.require_version('GtkSource', '5')
from gi.repository import GtkSource

from setzer.document.parser.parser_latex import ParserLaTeX
from setzer.workspace.sidebar.document_structure_page.todos import TodosSection


def _parse(text):
    parser = ParserLaTeX(SimpleNamespace(source_buffer=GtkSource.Buffer()))
    parser.initial_parse(text)
    return parser.symbols['todos_with_offset']


def _texts(text):
    return [todo for todo, _offset in _parse(text)]


class CommentTodosTest(unittest.TestCase):

    def test_keyword_at_the_start_of_a_comment(self):
        for comment in ('% TODO: write', '%TODO write', '%% todo write',
                        '    % FIXME write', 'text % XXX: write', '%TODO'):
            with self.subTest(comment):
                self.assertEqual(len(_parse(comment)), 1)
        self.assertEqual(_texts('% TODO: write \nmore'), ['TODO: write'])

    def test_later_in_a_comment_it_needs_capitals_and_a_colon(self):
        self.assertEqual(_texts('% see above -> TODO: define'), ['TODO: define'])
        for comment in ('% scatter (TODO below)', '% my todo: x', '% TODOS: x'):
            with self.subTest(comment):
                self.assertEqual(_texts(comment), [])

    def test_only_comments_count(self):
        for text in ('TODO: x', '50\\% TODO: x',
                     '\\begin{verbatim}\n% TODO: x\n\\end{verbatim}',
                     '\\verb|% TODO: x|'):
            with self.subTest(text):
                self.assertEqual(_texts(text), [])
        self.assertEqual(_texts('line \\\\% TODO: x'), ['TODO: x'])

    def test_order_and_offsets_with_the_command(self):
        text = '% TODO: å 😀\n\\todo{b}\nx % c TODO: d\n% \\todo{no}\n'
        todos = _parse(text)
        self.assertEqual([todo for todo, _ in todos], ['TODO: å 😀', 'b', 'TODO: d'])
        self.assertEqual([offset for _, offset in todos],
                         [0, text.index('\\todo'), text.index('TODO: d')])


class MarkAsDoneTest(unittest.TestCase):

    def done(self, text, index=0):
        buffer = GtkSource.Buffer()
        buffer.set_text(text)
        document = SimpleNamespace(
            source_buffer=buffer, user_action_group=contextlib.nullcontext)
        section = object.__new__(TodosSection)
        todo, offset = _parse(text)[index]
        section.delete_todo([todo, offset, document])
        return buffer.get_text(buffer.get_start_iter(), buffer.get_end_iter(), True)

    def test_text_after_the_comment_is_kept(self):
        self.assertEqual(self.done('a\n  % TODO: x\n\\section{Keep}\n'),
                         'a\n\\section{Keep}\n')

    def test_text_before_the_comment_is_kept(self):
        self.assertEqual(self.done('text % TODO: x\nb'), 'text\nb')
        self.assertEqual(self.done('text% TODO: x\nb'), 'text%\nb')
        self.assertEqual(self.done('% note -> TODO: x\nb'), '% note ->\nb')

    def test_last_line(self):
        self.assertEqual(self.done('a\n% TODO: x'), 'a\n')
        self.assertEqual(self.done('%TODO'), '')

    def test_command_still_works(self):
        self.assertEqual(self.done('a\n\\todo{x}\nb {c}\n'), 'a\nb {c}\n')

    def test_typst_comment(self):
        buffer = GtkSource.Buffer()
        buffer.set_text('// TODO: x\n#text[keep {this}]\n')
        document = SimpleNamespace(
            source_buffer=buffer, user_action_group=contextlib.nullcontext)
        section = object.__new__(TodosSection)
        section.delete_todo(['// TODO: x', 0, document])
        self.assertEqual(
            buffer.get_text(buffer.get_start_iter(), buffer.get_end_iter(), True),
            '#text[keep {this}]\n')

    def test_a_changed_line_is_left_alone(self):
        buffer = GtkSource.Buffer()
        buffer.set_text('changed {text}\n')
        document = SimpleNamespace(
            source_buffer=buffer, user_action_group=contextlib.nullcontext)
        section = object.__new__(TodosSection)
        section.delete_todo(['TODO: x', 0, document])
        self.assertEqual(buffer.get_char_count(), len('changed {text}\n'))


if __name__ == '__main__':
    unittest.main()
