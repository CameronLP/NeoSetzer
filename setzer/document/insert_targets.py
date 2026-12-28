#!/usr/bin/env python3
# coding: utf-8

# Copyright (C) 2026-present Sam-Fic
# SPDX-License-Identifier: GPL-3.0-or-later

r'''What \ref and \cite can point to in a project, with a description.'''

import os
import re
from collections import Counter

import setzer.helpers.path as path_helpers
from setzer.document.bibtex import citations
from setzer.document.bibtex.entry_store import BibTeXEntryStore
from setzer.document.parser.parser_latex import ParserLaTeX

_TOKEN_REGEX = re.compile(
    r'\\(?:(begin|end)\s*\{([^{}]*)\}|(label)\s*\{([^{}]*)\}'
    r'|(caption|part|chapter|(?:sub){0,2}section|(?:sub)?paragraph)\*?'
    r'\s*(?:\[[^\[\]]*\])?\s*(?=\{))')
_COMMAND_REGEX = re.compile(r'\\([A-Za-z]*(?:ref|[Cc]ite[A-Za-z]*)\*?)\s*[\[{]')
_OPEN_REF_REGEX = re.compile(r'\\(?!href)[A-Za-z]*ref\*?\s*\{([^{}]*)$')

_KIND_BY_ENVIRONMENT = {
    'figure': 'figure', 'subfigure': 'figure', 'wrapfigure': 'figure',
    'table': 'table', 'longtable': 'table', 'sidewaystable': 'table',
    'equation': 'equation', 'align': 'equation', 'gather': 'equation',
    'multline': 'equation', 'eqnarray': 'equation', 'alignat': 'equation',
}
_MAX_DESCRIPTION = 120


def _get_group(text, start):
    '''The text of the {...} that opens at start.'''
    depth = 0
    for index in range(start, len(text)):
        character = text[index]
        if character == '\\':
            continue
        if text[index - 1:index] == '\\':
            continue
        if character == '{':
            depth += 1
        elif character == '}':
            depth -= 1
            if depth == 0:
                return text[start + 1:index]
    return ''


def _clean(text):
    text = re.sub(r'\\label\s*\{[^{}]*\}', '', text)
    # \textbf{a} becomes a; the commands alone say nothing here.
    text = re.sub(r'\\[A-Za-z]+\*?\s*(?=\{)', '', text)
    return citations.clean_tex(text)[:_MAX_DESCRIPTION]


def get_labels(text):
    '''Labels in the order of the text: dicts of key, kind and description.'''
    masked = ParserLaTeX.mask_comments_and_verbatim(text)
    labels = list()
    environments = list()  # [name, start, caption, labels]
    heading = ''
    for match in _TOKEN_REGEX.finditer(masked):
        border, name, is_label, key, command = match.groups()
        if border == 'begin':
            environments.append([name.rstrip('*'), match.end(), '', list()])
        elif border == 'end':
            if not environments:
                continue
            name, start, caption, inside = environments.pop()
            kind = _KIND_BY_ENVIRONMENT.get(name)
            if kind == 'equation':
                source = re.sub(r'\\label\s*\{[^{}]*\}', '', masked[start:match.start()])
                caption = ' '.join(source.split())[:_MAX_DESCRIPTION]
            for label in inside:
                if kind is not None and label['kind'] == 'other':
                    label['kind'] = kind
                label['description'] = label['description'] or caption
            if environments:
                environments[-1][3].extend(inside)
                # A caption in a minipage or the like is one of the float.
                if (kind != 'equation' and not environments[-1][2]
                        and any(entry[0] in _KIND_BY_ENVIRONMENT
                                for entry in environments)):
                    environments[-1][2] = caption
        elif is_label:
            if not key.strip():
                continue
            label = {'key': key.strip(), 'kind': 'other', 'description': ''}
            labels.append(label)
            if any(entry[0] in _KIND_BY_ENVIRONMENT for entry in environments):
                environments[-1][3].append(label)
            elif heading:
                label['kind'] = 'section'
                label['description'] = heading
        elif command == 'caption':
            if environments:
                environments[-1][2] = _clean(_get_group(masked, match.end()))
        else:
            heading = _clean(_get_group(masked, match.end()))
    return labels


def get_sources(text):
    '''Entries of a .bib file, sorted by author.'''
    sources = list()
    for entry in BibTeXEntryStore(text).entries:
        authors = entry.get('author') or entry.get('editor')
        title = citations.clean_tex(entry.get('title'))
        names = citations.format_authors(authors)
        year = citations.get_year(entry)
        sources.append({
            'key': entry.key, 'kind': 'source',
            'title': ' '.join((names or title or entry.key, year)).strip(),
            'description': title if names else '',
            'search': citations.clean_tex(authors)})
    sources.sort(key=lambda source: source['title'].casefold())
    return sources


def get_reference_edit(before, after, key, command):
    r'''Like citations.get_citation_edit(), for \ref.'''
    match = _OPEN_REF_REGEX.search(before)
    if match is None:
        return 0, command + '{' + key + '}'
    keys = match.group(1)
    if keys.strip() and not keys.rstrip().endswith(','):
        key = ',' + key
    return 0, key


def get_citation_edit(before, after, key, command):
    move, text = citations.get_citation_edit(before, after, key)
    if text.startswith('\\cite{'):
        text = command + text[len('\\cite'):]
    return move, text


class InsertTargets(object):
    '''Reads the files of the project that belongs to a document.'''

    def __init__(self, workspace):
        self.workspace = workspace
        # filename -> (state, result); only the files of the last call.
        self._files = dict()

    def get_labels(self, document):
        files = self._read_project(document)
        return self._unique(item for result in files for item in result['labels'])

    def get_sources(self, document):
        files = self._read_project(document)
        return self._unique(item for result in files for item in result['sources'])

    def get_most_used_command(self, document, commands):
        '''The one of commands that the project uses most, or the first.'''
        count = Counter()
        for result in self._read_project(document):
            count.update(result['commands'])
        return max(commands, key=lambda command: count[command.lstrip('\\')])

    @staticmethod
    def _unique(items):
        return list({item['key']: item for item in reversed(list(items))}.values())[::-1]

    def _get_main_filename(self, document):
        main = self.workspace.get_root_or_active_latex_document()
        if main is not None and main is not document:
            return main.get_filename()
        filename = self.workspace.resolve_project_root_filename(document)
        if filename is None:
            getter = getattr(self.workspace, 'get_fragment_main_filename', None)
            if callable(getter):
                filename = getter(document)
        return filename or document.get_filename()

    def _read_project(self, document):
        main_filename = self._get_main_filename(document)
        if main_filename is None:
            return [self._parse_latex(document.get_all_text())]
        main_dirname = os.path.dirname(main_filename)
        files = dict()
        pending = [os.path.abspath(main_filename)]
        while pending:
            filename = pending.pop(0)
            if filename in files:
                continue
            entry = self._read(filename)
            if entry is None:
                continue
            files[filename] = entry
            pending[:0] = [
                os.path.abspath(path_helpers.get_abspath_with_fallback(
                    path, main_dirname, os.path.dirname(filename)))
                for path in entry[1]['paths']]
        active_filename = document.get_filename()
        if active_filename is not None:
            active_filename = os.path.abspath(active_filename)
            if active_filename not in files:
                entry = self._read(active_filename)
                if entry is not None:
                    files[active_filename] = entry
        self._files = files
        return [result for state, result in files.values()]

    def _read(self, filename):
        document = self.workspace.get_document_by_filename(filename)
        text = None
        try:
            if document is not None and not getattr(document, '_content_pending', False):
                state = text = document.get_all_text()
            else:
                stat = os.stat(filename)
                state = (stat.st_mtime_ns, stat.st_size)
            cached = self._files.get(filename)
            if cached is not None and cached[0] == state:
                return cached
            if text is None:
                with open(filename, encoding='utf-8', errors='replace') as file:
                    text = file.read()
        except OSError:
            return None
        if filename.lower().endswith('.bib'):
            result = {'labels': list(), 'sources': get_sources(text),
                      'commands': Counter(), 'paths': list()}
        else:
            result = self._parse_latex(text)
        return state, result

    @staticmethod
    def _parse_latex(text):
        symbols = ParserLaTeX.extract_source_symbols(text)
        masked = ParserLaTeX.mask_comments_and_verbatim(text)
        return {
            'labels': get_labels(text),
            'sources': [{'key': key, 'kind': 'source', 'title': key,
                         'description': '', 'search': ''}
                        for key in sorted(symbols['bibitems'])],
            'commands': Counter(_COMMAND_REGEX.findall(masked)),
            'paths': symbols['includes'] + sorted(symbols['bibliographies']),
        }
