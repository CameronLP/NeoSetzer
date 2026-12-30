#!/usr/bin/env python3
# coding: utf-8

# Copyright (C) 2026-present Sam-Fic
# SPDX-License-Identifier: GPL-3.0-or-later

'''Put the entries of a .bib file in order without changing them.'''

import re

from setzer.document.bibtex.entry_store import BibTeXEntryStore

SORT_FIELDS = ('key', 'author', 'title', 'year')

_AND_REGEX = re.compile(r'\s+and\s+', re.IGNORECASE)
_YEAR_REGEX = re.compile(r'\d{4}')
_COMMENT_REGEX = re.compile(r'(?:^[ \t]*%[^\n]*\n)+\Z', re.MULTILINE)
_ENCODING_REGEX = re.compile(r'\A%[ \t]*encoding:[^\n]*\n', re.IGNORECASE)


class _Block(object):
    '''An entry with the comments right above it and behind it.'''

    def __init__(self, entry, start, end):
        self.entry = entry
        self.start = start
        self.end = end


def sort_entries(text, sort_by, cursor=0):
    '''Return the sorted text and where ``cursor`` is in it.

    What stands between the entries stays where it is. Entries are not moved
    past a @string or other block, as those have to stand before their use.
    '''
    if sort_by not in SORT_FIELDS:
        raise ValueError('sort_by must be one of ' + ', '.join(SORT_FIELDS))
    blocks = _get_blocks(text)
    # BibTeX wants an entry that others refer to with crossref after these.
    parents = {block.entry.get('crossref').strip().casefold() for block in blocks}
    order = list()
    group = list()
    for index, block in enumerate(blocks):
        if index > 0 and '@' in text[blocks[index - 1].end:block.start]:
            order.extend(_sort_group(group, sort_by, parents))
            group = list()
        group.append(block)
    order.extend(_sort_group(group, sort_by, parents))

    pieces = list()
    length = position = 0
    new_cursor = cursor

    def append(start, end):
        nonlocal length, new_cursor
        if start <= cursor < end:
            new_cursor = length + cursor - start
        pieces.append(text[start:end])
        length += end - start

    for slot, block in zip(blocks, order):
        append(position, slot.start)
        append(block.start, block.end)
        position = slot.end
    append(position, len(text))
    return ''.join(pieces), new_cursor


def _get_blocks(text):
    blocks = list()
    previous_end = 0
    for entry in BibTeXEntryStore(text).entries:
        gap = text[previous_end:entry.start]
        start = entry.start
        comment = _COMMENT_REGEX.search(gap)
        # An '@' could be an unfinished entry: leave that alone.
        if comment is not None and '@' not in comment.group():
            start = previous_end + comment.start()
            if start == 0:
                encoding = _ENCODING_REGEX.match(text)
                if encoding is not None:
                    start = encoding.end()
        end = text.find('\n', entry.end)
        end = len(text) if end == -1 else end
        rest = text[entry.end:end].strip()
        if not rest.startswith('%') or '@' in rest:
            end = entry.end
        blocks.append(_Block(entry, start, end))
        previous_end = end
    return blocks


def _sort_group(group, sort_by, parents):
    return sorted(group, key=lambda block: (
        block.entry.key.casefold() in parents,
        _get_sort_key(block.entry, sort_by)))


def _clean(text):
    return ' '.join(re.sub(r'\\[^A-Za-z\s]|[{}]', '', text).split()).casefold()


def _get_last_name(entry):
    names = entry.get('author') or entry.get('editor')
    name = _AND_REGEX.split(names.strip())[0].strip()
    if name.startswith('{') and name.endswith('}'):
        return _clean(name)
    if ',' in name:
        return _clean(name.split(',')[0])
    words = _clean(name).split()
    return words[-1] if words else ''


def _get_sort_key(entry, sort_by):
    match = _YEAR_REGEX.search(entry.get('year') or entry.get('date'))
    values = {
        'key': entry.key.casefold(),
        'author': _get_last_name(entry),
        'title': _clean(entry.get('title')),
        'year': match.group() if match is not None else '',
    }
    # Entries without the value come last.
    return (values[sort_by] == '', values[sort_by], values['author'],
            values['year'], values['title'], values['key'])
