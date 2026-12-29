#!/usr/bin/env python3
# Copyright (C) 2026-present Sam-Fic
# SPDX-License-Identifier: GPL-3.0-or-later

'''Sorting the entries of a .bib file.'''

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from setzer.document.bibtex.entry_store import BibTeXEntryStore
from setzer.document.bibtex.sort_entries import sort_entries

TEXT = '''% Encoding: UTF-8

% The third one
% has two lines of comment
@article{c, author = {Adams, Ann}, year = 2001, title = {Zebra}} % behind c

Some free text.

@article{a, author = {Bob Young and Ann Adams}, date = {1999-01-02}, title = {{Apple}}}
@book{b, title = {Mango}, author = {{World Bank}}, year = {2010}}
'''


def keys(text):
    return [entry.key for entry in BibTeXEntryStore(text).entries]


class SortEntriesTest(unittest.TestCase):

    def test_orders(self):
        for sort_by, expected in (('key', 'abc'), ('author', 'cba'),
                                  ('title', 'abc'), ('year', 'acb')):
            self.assertEqual(''.join(keys(sort_entries(TEXT, sort_by)[0])),
                             expected, sort_by)

    def test_comments_follow_their_entry_and_the_rest_stays(self):
        text = sort_entries(TEXT, 'key')[0]
        self.assertTrue(text.startswith('% Encoding: UTF-8\n\n@article{a,'))
        self.assertIn('\n% The third one\n% has two lines of comment\n@article{c,', text)
        self.assertIn('{Zebra}} % behind c\n', text)
        self.assertIn('\n\nSome free text.\n\n@book{b,', text)
        self.assertEqual(sorted(text), sorted(TEXT))

    def test_encoding_line_without_blank_line_stays_first(self):
        text = '% Encoding: UTF-8\n% note\n@misc{b, year=1}\n@misc{a, year=2}\n'
        self.assertEqual(
            sort_entries(text, 'key')[0],
            '% Encoding: UTF-8\n@misc{a, year=2}\n% note\n@misc{b, year=1}\n')

    def test_sorted_text_does_not_change(self):
        text = sort_entries(TEXT, 'author')[0]
        self.assertEqual(sort_entries(text, 'author')[0], text)

    def test_not_past_a_string(self):
        text = '@misc{b}\n@misc{a, x=1}\n@string{j = {J}}\n@misc{d, x=j}\n@misc{c, x=j}\n'
        text = text.replace('@misc{b}', '@misc{b, x=1}')
        self.assertEqual(''.join(keys(sort_entries(text, 'key')[0])), 'abcd')
        text = text.replace('@misc{c, x=j}', '@misc{0, x=j}')
        result = sort_entries(text, 'key')[0]
        self.assertEqual(''.join(keys(result)), 'ab0d')
        self.assertLess(result.index('@string'), result.index('@misc{0'))

    def test_crossref_target_comes_last(self):
        text = '@book{a, title={P}}\n@inbook{z, crossref={A}}\n@misc{b, year=1}\n'
        self.assertEqual(''.join(keys(sort_entries(text, 'key')[0])), 'bza')

    def test_missing_values_come_last(self):
        text = '@misc{a, title={T}}\n@misc{b, year=1999}\n'
        self.assertEqual(''.join(keys(sort_entries(text, 'year')[0])), 'ba')

    def test_unfinished_entry_is_left_alone(self):
        text = '@misc{b, year=1}\n@misc{a, year=1}\n@misc{0, year={1\n'
        result = sort_entries(text, 'key')[0]
        self.assertTrue(result.endswith('@misc{0, year={1\n'))
        self.assertEqual(''.join(keys(result)), 'ab')

    def test_cursor_stays_at_its_text(self):
        for offset, character in enumerate(TEXT):
            text, cursor = sort_entries(TEXT, 'year', offset)
            self.assertEqual(text[cursor:cursor + 1], character)
        self.assertEqual(sort_entries(TEXT, 'year', len(TEXT))[1], len(TEXT))

    def test_empty(self):
        self.assertEqual(sort_entries('', 'key'), ('', 0))


if __name__ == '__main__':
    unittest.main()
