#!/usr/bin/env python3
# coding: utf-8

# Copyright (C) 2026-present Sam-Fic
# SPDX-License-Identifier: GPL-3.0-or-later

import os.path
from collections import Counter

import setzer.workspace.sidebar.document_structure_page.bibliography_viewgtk as bibliography_section_view
from setzer.app.service_locator import ServiceLocator
from setzer.document.bibtex import citations
from setzer.document.bibtex.entry_store import BibTeXEntryStore
from setzer.document.parser.parser_latex import ParserLaTeX
from setzer.helpers import path as path_helpers
from setzer.helpers.toast import show as show_toast
from setzer.document.usages import find_usages
from setzer.workspace.sidebar.document_structure_page.item_details import (
    reveal_when_ready, show_usage)


class BibliographySection(object):
    '''The entries of the .bib files that the main document uses.'''

    def __init__(self, data_provider):
        self.data_provider = data_provider
        self.workspace = data_provider.workspace
        # One dict per file: filename and entries, sorted by author.
        self.files = list()
        # None: not known, for example in Typst documents.
        self.cited_keys = None
        self._parsed = dict()
        self._dirty = True
        self.sort_by = ServiceLocator.get_settings().get_value(
            'window_state', 'bibliography_sort')

        self.view = bibliography_section_view.BibliographySectionView(self)
        self.view.connect('map', self._on_map)
        self.data_provider.connect('data_updated', self.update_items)

    def set_sort_by(self, sort_by):
        self.sort_by = sort_by
        ServiceLocator.get_settings().set_value(
            'window_state', 'bibliography_sort', sort_by)
        self.view.populate()

    def _on_map(self, view):
        if self._dirty:
            self.update_items()

    def update_items(self, *params):
        # Runs after every pause in typing: no work while nobody looks.
        if not self.view.get_mapped():
            self._dirty = True
            return
        self._dirty = False
        used = set()
        self.files = list()
        for item in self.data_provider.get_bibliographies():
            entries = self._read(item['filename'], self._parse_entries, used)
            if entries:
                self.files.append(
                    {'filename': item['filename'], 'entries': entries})
        self.cited_keys = self._get_cited_keys(used)
        self._parsed = {filename: value for filename, value
                        in self._parsed.items() if filename in used}
        self.view.populate()

    def _read(self, filename, parse, used):
        '''``parse(text)`` of an open or closed file, cached until it changes.'''
        used.add(filename)
        document = self.workspace.get_document_by_filename(filename)
        try:
            if document is not None and not getattr(document, '_content_pending', False):
                state = text = document.get_all_text()
            else:
                stat = os.stat(filename)
                state, text = (stat.st_mtime_ns, stat.st_size), None
            cached = self._parsed.get(filename)
            if cached is not None and cached[0] == state:
                return cached[1]
            if text is None:
                with open(filename, encoding='utf-8', errors='replace') as file:
                    text = file.read()
        except OSError:
            return None
        result = parse(text)
        self._parsed[filename] = (state, result)
        return result

    @staticmethod
    def _parse_entries(text):
        entries = list()
        for entry in BibTeXEntryStore(text).entries:
            authors = entry.get('author') or entry.get('editor')
            title = citations.clean_tex(entry.get('title'))
            year = citations.get_year(entry)
            names = citations.format_authors(authors)
            source = ' '.join(entry.get(name) for name in (
                'journal', 'journaltitle', 'booktitle', 'publisher', 'keywords'))
            entries.append({
                'key': entry.key,
                'title': title or entry.key,
                'label': ' '.join((names or title or entry.key, year)).strip(),
                'subtitle': ' · '.join(
                    part for part in (' '.join((names, year)).strip(), entry.key)
                    if part),
                'line': text.count('\n', 0, entry.start),
                'search': citations.clean_tex(' '.join(
                    (entry.key, authors, title, year, source))).casefold(),
                'type': entry.entry_type,
                'authors': '; '.join(
                    citations.clean_tex(name) for name
                    in citations.split_authors(authors)),
                'year': year,
                'source': citations.clean_tex(
                    entry.get('journal') or entry.get('journaltitle')
                    or entry.get('booktitle') or entry.get('publisher')),
                'doi': entry.get('doi').strip(),
                'url': entry.get('url').strip(),
                'sort': (citations.get_sort_key(names or title or entry.key),
                         year, citations.get_sort_key(title)),
            })
        entries.sort(key=lambda entry: entry['sort'])
        # Author and year are enough, unless there are several such entries.
        labels = Counter(entry['label'] for entry in entries)
        for entry in entries:
            entry['detail'] = entry['title'] if labels[entry['label']] > 1 else None
        return entries

    @staticmethod
    def _parse_source(text):
        return (
            citations.extract_cited_keys(
                ParserLaTeX.mask_comments_and_verbatim(text)),
            ParserLaTeX.extract_source_symbols(text)['includes'])

    def _get_cited_keys(self, used):
        main = self.data_provider.get_files_main()['filename']
        if not self.files or main is None or not main.endswith('.tex'):
            return None
        keys = set()
        pending = [main]
        while pending:
            filename = pending.pop()
            if filename in used:
                continue
            result = self._read(filename, self._parse_source, used)
            if result is None:
                continue
            keys.update(result[0])
            pending.extend(
                path_helpers.get_abspath(include, os.path.dirname(main))
                for include in result[1])
        return keys

    def is_cited(self, entry):
        return (self.cited_keys is None or '*' in self.cited_keys
                or entry['key'] in self.cited_keys)

    def on_row_activated(self, row):
        self.show_in_file(*row.item_data)

    def show_in_file(self, filename, entry):
        is_open = self.workspace.get_document_by_filename(filename) is not None
        document = self.workspace.open_document_by_filename(
            filename, notify_on_failure=True)
        if document is None:
            return
        document.reveal_line(entry['line'], mode='context', grab_focus=True)
        if not is_open:
            # There is nothing to scroll before the new view has its size.
            document.source_view.add_tick_callback(
                reveal_when_ready, document, entry['line'])

    def get_usages(self, entry):
        return find_usages(self.data_provider, 'citation', entry['key'])

    def show_usage(self, usage):
        show_usage(self.workspace, usage)

    def insert_citation(self, entry):
        document = self.workspace.get_active_document()
        if document is not None and document.is_latex_document():
            buffer = document.source_buffer
            cursor = buffer.get_iter_at_mark(buffer.get_insert())
            start, end = cursor.copy(), cursor.copy()
            start.set_line_offset(0)
            if not end.ends_line():
                end.forward_to_line_end()
            move, text = citations.get_citation_edit(
                buffer.get_text(start, cursor, True),
                buffer.get_text(cursor, end, True), entry['key'])
        elif document is not None and document.is_typst_document():
            move, text = 0, '@' + entry['key']
        else:
            show_toast(_('Citations can only be inserted into a LaTeX document'))
            return
        buffer = document.source_buffer
        with document.user_action_group():
            position = buffer.get_iter_at_mark(buffer.get_insert())
            position.forward_chars(move)
            buffer.insert(position, text)
        document.scroll_cursor_onscreen()
        document.view.source_view.grab_focus()
