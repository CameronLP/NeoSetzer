#!/usr/bin/env python3
# coding: utf-8

# Copyright (C) 2026-present Sam-Fic
# SPDX-License-Identifier: GPL-3.0-or-later

r'''Text helpers for listing BibTeX entries and for \cite commands.'''

import re
import unicodedata

_CITE_COMMAND = r'\\[A-Za-z]*[Cc]ite[A-Za-z]*\*?'
_OPTIONS = r'(?:\s*\[[^\[\]]*\])*'
# Also \autocites{a}{b}, with options before every group.
_CITE_REGEX = re.compile(
    _CITE_COMMAND + r'((?:' + _OPTIONS + r'\s*\{[^{}]*\})+)')
_GROUP_REGEX = re.compile(r'\{([^{}]*)\}')
_OPEN_CITE_REGEX = re.compile(
    _CITE_COMMAND + _OPTIONS + r'\{([^{}]*)(\}?)$')
_AND_REGEX = re.compile(r'\s+and\s+', re.IGNORECASE)
_YEAR_REGEX = re.compile(r'\d{4}')


def extract_cited_keys(text):
    r'''The keys in all \cite commands; '*' stands for \nocite{*}.'''
    keys = set()
    for _offset, cited in iter_citations(text):
        keys.update(cited)
    return keys


def iter_citations(text):
    r'''The offset and the keys of every \cite command.'''
    for match in _CITE_REGEX.finditer(text):
        yield match.start(), {
            key.strip() for group in _GROUP_REGEX.findall(match.group(1))
            for key in group.split(',') if key.strip()}


def get_citation_edit(before, after, key):
    r'''How to cite ``key`` at the cursor: ``(move, text)``.

    ``before`` and ``after`` are the parts of the line around the cursor. In
    or directly behind a \cite{...} the key is added to that command. Then
    ``move`` is where to insert, relative to the cursor.
    '''
    match = _OPEN_CITE_REGEX.search(before)
    if match is None:
        return 0, '\\cite{' + key + '}'
    keys, closed = match.groups()
    text = key
    if keys.strip() and not keys.rstrip().endswith(','):
        text = ', ' + text
    elif keys.endswith(','):
        text = ' ' + text
    if closed:
        return -1, text
    rest = after.split('}')[0].strip() if '}' in after else ''
    if rest and not rest.startswith(','):
        text += ', '
    return 0, text


def clean_tex(text):
    '''Bibliography text without the braces and escapes of TeX.'''
    text = re.sub(r'\\([&%$#_])', r'\1', text)
    text = text.replace('{', '').replace('}', '').replace('~', ' ')
    return ' '.join(text.split())


def _get_last_name(name):
    name = name.strip()
    # {World Health Organization} is one name.
    if name.startswith('{') and name.endswith('}'):
        return clean_tex(name)
    if ',' in name:
        return clean_tex(name.split(',')[0])
    words = clean_tex(name).split()
    return words[-1] if words else ''


def get_sort_key(text):
    '''Without accents, so that 'É' is not listed after 'Z'.'''
    text = unicodedata.normalize('NFD', text)
    return ''.join(
        character for character in text
        if not unicodedata.combining(character)).casefold()


def split_authors(field):
    return [name for name in _AND_REGEX.split(field.strip()) if name.strip()]


def format_authors(field):
    '''"Ruddick", "Ruddick & Brando" or "Ruddick et al."'''
    names = split_authors(field)
    if not names:
        return ''
    first = _get_last_name(names[0])
    if len(names) == 1:
        return first
    if len(names) == 2 and names[1].strip().lower() != 'others':
        return first + ' & ' + _get_last_name(names[1])
    return first + ' et al.'


def get_year(entry):
    for name in ('year', 'date'):
        match = _YEAR_REGEX.search(entry.get(name))
        if match is not None:
            return match.group()
    return ''
