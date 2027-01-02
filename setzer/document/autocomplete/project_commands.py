#!/usr/bin/env python3
# coding: utf-8

# Copyright (C) 2026-present Sam-Fic
# SPDX-License-Identifier: GPL-3.0-or-later

r'''The commands a document defines itself, with \newcommand and the like.'''

import os
import re

from setzer.document.parser.parser_latex import ParserLaTeX
from setzer.document.project_sources import ProjectSources

_DEFINITION_REGEX = re.compile(
    r'\\(?:(?P<new>(?:new|renew|provide)commandx?|DeclareRobustCommandx?)'
    r'|(?P<document>(?:New|Renew|Provide|Declare)(?:Expandable)?DocumentCommand)'
    r'|(?P<delimiter>DeclarePairedDelimiter(?:X|XPP)?)'
    r'|(?P<operator>DeclareMathOperator)'
    r'|(?P<definition>[gex]?def|let))'
    # Names with an @ are internal ones of a package.
    r'\*?\s*(?:\{\s*)?\\(?P<name>[A-Za-z]+)(?![A-Za-z@])(?:\s*\})?')
# Enough text after the name of a command to count its arguments.
_ARGUMENTS_LENGTH = 1000
_COUNT_REGEX = re.compile(r'\s*\[\s*(\d)\s*\]')
_OPTION_REGEX = re.compile(r'\s*\[')
_OPTIONS_REGEX = re.compile(r'\s*\[([^\[\]]*)\]')
_PARAMETERS_REGEX = re.compile(r'((?:#\d)*)\s*\{')


def _count_arguments(match, text):
    '''How many arguments in braces the command needs.'''
    after = match.end()
    delimiter = match.group('delimiter')
    if match.group('new') or delimiter in (
            'DeclarePairedDelimiterX', 'DeclarePairedDelimiterXPP'):
        count = _COUNT_REGEX.match(text, after)
        if count is None:
            return 0
        number = int(count.group(1))
        if match.group(0).startswith(('\\newcommandx', '\\renewcommandx',
                                      '\\providecommandx', '\\DeclareRobustCommandx')):
            options = _OPTIONS_REGEX.match(text, count.end())
            optional = len(re.findall(r'\d\s*=', options.group(1))) if options else 0
        elif match.group('new'):
            optional = 1 if _OPTION_REGEX.match(text, count.end()) else 0
        else:
            optional = 0
        return max(0, number - optional)
    if delimiter:
        return 1
    if match.group('document'):
        return _count_document_arguments(text, after)
    if match.group('definition') and match.group('definition') != 'let':
        parameters = _PARAMETERS_REGEX.match(text, after)
        return parameters.group(1).count('#') if parameters else 0
    return 0


def _skip_group(text, position):
    '''The position after the {...} at position.'''
    depth = 0
    while position < len(text):
        if text[position] == '{':
            depth += 1
        elif text[position] == '}':
            depth -= 1
            if depth == 0:
                break
        position += 1
    return position + 1


def _count_document_arguments(text, position):
    '''Count the mandatory ones in {O{x} m m}.'''
    while position < len(text) and text[position].isspace():
        position += 1
    if position >= len(text) or text[position] != '{':
        return 0
    end = _skip_group(text, position) - 1
    position += 1
    count = 0
    while position < end:
        if text[position] == '{':
            # A default value.
            position = _skip_group(text, position)
            continue
        if text[position] in 'mv':
            count += 1
        elif text[position] in 'rRdDt':
            # What is between other signs than braces is left to the user.
            # The signs come next, and can be letters.
            position += 1 if text[position] == 't' else 2
        position += 1
    return count


def find_commands(text):
    r'''[(name, number of arguments, offset of the \ of the name), ...]'''
    found = list(_DEFINITION_REGEX.finditer(text))
    if not found:
        return list()
    # They are mostly at the start, so only mask that much. The arguments
    # are read from the same text.
    masked = ParserLaTeX.mask_comments_and_verbatim(
        text[:found[-1].end() + _ARGUMENTS_LENGTH])
    return [(match.group('name'), _count_arguments(match, masked),
             match.start('name') - 1)
            for match in _DEFINITION_REGEX.finditer(masked)]


class ProjectCommands(object):

    def __init__(self, workspace):
        self.sources = ProjectSources(workspace)

    def get_items(self, document, word_offset=None):
        '''Suggestions for the popup.

        word_offset is where the word that is being typed starts. If it is the
        name in a definition, it is not a command yet.
        '''
        items = dict()
        for source in self.sources.get_sources(document):
            if 'commands' not in source.cache:
                source.cache['commands'] = (
                    list() if (source.filename or '').lower().endswith('.bib')
                    else find_commands(source.text))
            for name, count, offset in source.cache['commands']:
                if source.document is document and offset == word_offset:
                    continue
                # As in TeX, the last definition counts.
                items[name] = {
                    'command': '\\' + name + '{•}' * count,
                    'description': '', 'lowpriority': False, 'dotlabels': '',
                    'source': os.path.basename(source.filename or '')}
        return sorted(items.values(), key=lambda item: (
            item['command'].lower(), item['command']))


def merge_items(word, project_items, latex_items, top_item=None):
    '''Put the commands of the document that start with word before others.'''
    if not word.startswith('\\') or not word[1:].isalpha():
        return latex_items
    own = [item for item in project_items
           if item['command'].lower().startswith(word.lower())]
    if not own:
        return latex_items
    # \Re before \re after typing \R.
    own.sort(key=lambda item: not item['command'].startswith(word))
    names = {item['command'] for item in own}
    # Without a command that starts with word, latex_items are only similar.
    items = own + [item for item in latex_items
                   if item['command'] not in names
                   and item['command'].lower().startswith(word.lower())]
    if top_item is not None:
        items.sort(key=lambda item: item['command'] != top_item)
    return items
