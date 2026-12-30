#!/usr/bin/env python3
# coding: utf-8

# Copyright (C) 2026-present Sam-Fic
# SPDX-License-Identifier: GPL-3.0-or-later

r'''Where to put the \input or \bibliography of a new file.'''

import re

from setzer.document.parser.parser_latex import ParserLaTeX

_BEGIN_REGEX = re.compile(r'\\begin\s*\{document\}')
_END_REGEX = re.compile(r'\\end\s*\{document\}')
_BACK_MATTER_REGEX = re.compile(
    r'\\(?:bibliographystyle|bibliography|printbibliography)\b'
    r'|\\begin\s*\{thebibliography\}')
_BIBLIOGRAPHY_REGEX = re.compile(r'\\bibliography\s*\{([^{}]*)\}')
_BIBLATEX_REGEX = re.compile(
    r'\\addbibresource\s*(?:\[[^\]]*\]\s*)?\{[^{}]*\}'
    r'|\\usepackage\s*(?:\[[^\]]*\]\s*)?\{[^{}]*\bbiblatex\b[^{}]*\}')


def get_include_edit(text, path, cursor):
    '''Returns the offset and the text to insert into the main document.

    ``path`` is relative to the main document and ends with .tex or .bib,
    ``cursor`` is the offset of the cursor.
    '''
    # Commands in comments do not count. Same length, so the offsets are right.
    masked = ParserLaTeX.mask_comments_and_verbatim(text)
    if path.endswith('.bib'):
        return _get_bibliography_edit(text, masked, path)
    command = '\\input{' + path[:-len('.tex')] + '}'
    begin = _BEGIN_REGEX.search(masked)
    end = _END_REGEX.search(masked)
    first = begin.end() if begin is not None else 0
    last = end.start() if end is not None else len(text)
    if begin is not None and first <= cursor <= last:
        return _insert_below(text, cursor, last, command)
    back_matter = _BACK_MATTER_REGEX.search(masked, first, last)
    return _insert_above(
        text, back_matter.start() if back_matter is not None else last, command)


def _get_bibliography_edit(text, masked, path):
    match = _BIBLIOGRAPHY_REGEX.search(masked)
    if match is not None:
        separator = ',' if match.group(1).strip() else ''
        return match.end(1), separator + path[:-len('.bib')]
    matches = list(_BIBLATEX_REGEX.finditer(masked))
    if matches:
        return _insert_below(
            text, matches[-1].end(), len(text), '\\addbibresource{' + path + '}')
    command = '\\bibliography{' + path[:-len('.bib')] + '}'
    if '\\bibliographystyle' not in masked:
        command = '\\bibliographystyle{plain}\n' + command
    end = _END_REGEX.search(masked)
    return _insert_above(
        text, end.start() if end is not None else len(text), command)


def _insert_below(text, offset, last, command):
    '''On a line of its own, below the line that offset is in.'''
    start = text.rfind('\n', 0, offset) + 1
    end = text.find('\n', offset)
    if end == -1 or end > last:
        end = last
    if end == last and not text[start:end].strip():
        # An empty line, or right before the end of the document.
        return end, command + '\n'
    if not text[start:end].strip():
        return end, command
    return end, '\n' + command + ('\n' if end == last < len(text) else '')


def _insert_above(text, offset, command):
    before = '' if offset == 0 or text[offset - 1] == '\n' else '\n'
    return offset, before + command + '\n'
