#!/usr/bin/env python3
# coding: utf-8

# Copyright (C) 2026-present Sam-Fic
# SPDX-License-Identifier: GPL-3.0-or-later

'''Search in all files of a project, for the search bar.'''

import os
import re
from collections import namedtuple

import setzer.helpers.path as path_helpers
from setzer.document.project_sources import ProjectSources
from setzer.project.search_replace import _nonempty_matches, _pattern_expression

MAX_MATCHES = 1000
# What is shown of a line, before and after the start of the match.
_BEFORE = 40
_AFTER = 200

# filename is None for a document that was never saved. line starts at 0,
# column and start count characters. The match is text[bold_start:bold_end].
ProjectMatch = namedtuple('ProjectMatch', (
    'filename', 'start', 'end', 'line', 'column', 'text', 'bold_start', 'bold_end'))
# files: [(filename, shown name, [ProjectMatch, ...]), ...]
# order: the place of every file that was searched, also without matches.
ProjectResults = namedtuple('ProjectResults', (
    'files', 'matches', 'error', 'truncated', 'order'))

NO_RESULTS = ProjectResults([], [], None, False, {})


def _make_match(filename, text, match, line, line_start):
    start, end = match.span()
    line_end = text.find('\n', start)
    if line_end == -1:
        line_end = len(text)
    # The indent of the line does not help.
    shown_start = line_start
    while shown_start < start and text[shown_start] in ' \t':
        shown_start += 1
    prefix = ''
    if start - shown_start > _BEFORE:
        shown_start = start - _BEFORE
        prefix = '…'
    shown = prefix + text[shown_start:min(line_end, start + _AFTER)]
    bold_start = len(prefix) + start - shown_start
    return ProjectMatch(
        filename, start, end, line, start - line_start, shown.replace('\t', ' '),
        bold_start, min(len(shown), bold_start + end - start))


class ProjectSearch(object):

    def __init__(self, workspace):
        self.sources = ProjectSources(workspace)

    def search(self, document, query, case_sensitive=False, regex=False, whole_word=False):
        if not query:
            return NO_RESULTS
        # ^ and $ are the ends of a line, as in the search of one document.
        flags = re.MULTILINE | (0 if case_sensitive else re.IGNORECASE)
        try:
            pattern = re.compile(_pattern_expression(query, regex, whole_word), flags)
        except re.error as error:
            return ProjectResults([], [], str(error), False, {})
        sources = self.sources.get_sources(document, with_folder=True)
        folder = os.path.dirname(sources[0].filename or '')
        files, matches, truncated = [], [], False
        for source in sources:
            found = []
            line, line_start, counted = 0, 0, 0
            for match in _nonempty_matches(pattern, source.text):
                if len(matches) + len(found) >= MAX_MATCHES:
                    truncated = True
                    break
                line += source.text.count('\n', counted, match.start())
                line_start = source.text.rfind('\n', 0, match.start()) + 1
                counted = match.start()
                found.append(_make_match(
                    source.filename, source.text, match, line, line_start))
            if found:
                files.append((source.filename, self._get_name(source, folder), found))
                matches.extend(found)
            if truncated:
                break
        order = {source.filename: index for index, source in enumerate(sources)}
        return ProjectResults(files, matches, None, truncated, order)

    @staticmethod
    def _get_name(source, folder):
        if source.filename is None:
            return source.document.get_displayname()
        return path_helpers.get_relative_path(source.filename, folder)


def find_position(results, filename, start, end):
    '''The index of the match that is selected in the editor, or None.'''
    for index, match in enumerate(results.matches):
        if (match.filename, match.start, match.end) == (filename, start, end):
            return index
    return None


def find_neighbour(results, filename, start, end, forward):
    '''The index of the match after or before the selection.

    Returns (index, whether it went around the end).
    '''
    order = results.order
    own = order.get(filename, 0)
    count = len(results.matches)
    if forward:
        for index, match in enumerate(results.matches):
            if (order[match.filename], match.start) >= (own, end):
                return index, False
        return 0, True
    for index in range(count - 1, -1, -1):
        match = results.matches[index]
        if (order[match.filename], match.end) <= (own, start):
            return index, False
    return count - 1, True
