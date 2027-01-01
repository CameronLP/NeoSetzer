#!/usr/bin/env python3
# coding: utf-8

# Copyright (C) 2026-present Sam-Fic
# SPDX-License-Identifier: GPL-3.0-or-later

'''The headings of a document that is split across files.

The includes are followed from the main file, at any depth, so the headings
are in the order of the PDF and numbered as one document. Files that are not
open are read from disk.
'''

import os
import zlib
from dataclasses import dataclass, field

import setzer.helpers.path as path_helpers
from setzer.document.parser.parser_latex import ParserLaTeX
from setzer.document.parser.structure_numbering import (
    AppendixStart, CounterChange, SecnumDepthChange, SectioningCommand,
    calculate_structure_numbers)


MAX_SOURCE_BYTES = 2 * 1024 * 1024


class OutlineFile(object):
    '''A file that is not open in the editor.'''

    def __init__(self, filename, text):
        self.filename = filename
        self.text = text
        self.parser = ParserLaTeX(None)
        self.parser.parse_structure(text)

    def get_filename(self):
        return self.filename

    def get_line_text(self, line_number):
        lines = self.text.split('\n')
        return lines[line_number] if line_number < len(lines) else ''


@dataclass
class OutlineEntry:
    '''A heading, or a file without headings.'''

    # Stays the same while the file and the offset do. In the main file it is
    # the offset itself.
    key: int
    # The open document, an OutlineFile, or None if the file is missing.
    source: object
    filename: str | None
    block: list
    number: str | None = field(default=None)


class ProjectOutline(object):

    def __init__(self, workspace, levels):
        self.workspace = workspace
        self.levels = levels
        self._closed_files = dict()

    def get_entries(self, main_document, main_filename):
        '''Returns the entries and the names of all files they are from.

        main_document is None if the main file is not open.'''
        self._used_files = dict()
        self._seen = set()
        self._entries = []
        self._events = []
        self._main_dirname = os.path.dirname(main_filename) if main_filename else ''
        source = main_document
        if source is None or getattr(source, '_content_pending', False):
            source = self._read(main_filename)
        if source is not None:
            matches = getattr(source.parser, 'block_symbol_matches', {})
            self._appendix_root = matches.get('appendix_root', 'section')
            if main_filename is not None:
                self._seen.add(os.path.abspath(main_filename))
            self._add_file(source, main_filename, is_main=True)
            self._add_numbers()
        entries, seen = self._entries, self._seen
        # Do not keep closed documents alive.
        self._entries, self._events = [], []
        self._closed_files = self._used_files
        return entries, seen

    # ---------- files ----------

    def _get_source(self, filename):
        document = self.workspace.get_document_by_filename(filename)
        if document is not None and not getattr(document, '_content_pending', False):
            return document
        if not filename.endswith('.tex'):
            return None
        return self._read(filename)

    def _read(self, filename):
        if filename is None:
            return None
        try:
            stat = os.stat(filename)
            state = (stat.st_mtime_ns, stat.st_size)
            entry = self._closed_files.get(filename)
            if entry is None or entry[0] != state:
                if stat.st_size > MAX_SOURCE_BYTES:
                    return None
                # Line ends as in the editor, for the offsets.
                with open(filename, encoding='utf-8', errors='replace') as file:
                    entry = (state, OutlineFile(filename, file.read()))
        except OSError:
            return None
        self._used_files[filename] = entry
        return entry[1]

    def _make_key(self, filename, offset, is_main):
        if is_main:
            return offset
        name = path_helpers.get_relative_path(filename, self._main_dirname)
        return ((zlib.crc32(name.encode('utf-8', 'replace')) + 1) << 31) + offset

    # ---------- headings ----------

    def _add_file(self, source, filename, is_main=False):
        '''Add all that is in the file, in its order.'''
        symbols = source.parser.symbols
        found = []
        last_line = -1
        for block in symbols['blocks']:
            # Two headings in one line are one entry.
            if (block[4] in self.levels and len(block) > 5
                    and block[5] is not None and block[2] != last_line):
                last_line = block[2]
                found.append((block[0], 3, 'heading', block))
        matches = getattr(source.parser, 'block_symbol_matches', {})
        for offset, value in matches.get('secnumdepth', ()):
            found.append((offset, 0, 'event', lambda index, value=value:
                          SecnumDepthChange(index, value)))
        for offset, root in matches.get('appendices', ()):
            # Only the main file knows the document class.
            found.append((offset, 1, 'event', lambda index:
                          AppendixStart(index, self._appendix_root)))
        for offset, counter, value, relative in matches.get('counter_changes', ()):
            found.append((offset, 2, 'event', lambda index, change=(counter, value, relative):
                          CounterChange(index, *change)))
        for name, offset in symbols['included_latex_files']:
            found.append((offset, 4, 'include', name))
        for name, offset in symbols.get('included_project_files', ()):
            found.append((offset, 4, 'project_file', name))

        metadata = symbols.get('block_metadata', {})
        dirname = os.path.dirname(filename) if filename else ''
        for offset, order, kind, value in sorted(found, key=lambda item: item[:2]):
            if kind == 'event':
                self._events.append(value)
            elif kind == 'heading':
                entry = OutlineEntry(
                    self._make_key(filename, offset, is_main), source, filename, value)
                self._entries.append(entry)
                if offset in metadata:
                    self._events.append((entry, metadata[offset]['starred']))
            else:
                self._add_include(kind, value, dirname, self._make_key(
                    filename, offset, is_main))

    def _add_include(self, kind, name, dirname, key):
        filename = os.path.abspath(path_helpers.get_abspath_with_fallback(
            name, self._main_dirname, dirname))
        if filename in self._seen:
            return
        if kind == 'project_file' and not os.path.isfile(filename):
            # A class of the TeX installation.
            return
        self._seen.add(filename)
        source = self._get_source(filename)
        count = len(self._entries)
        if source is not None and kind == 'include':
            self._add_file(source, filename)
        if len(self._entries) == count:
            # Nothing of it is in the list, so show the file.
            self._entries.append(OutlineEntry(
                key, source, filename, [0, 0, 0, 0, 'file', filename]))

    def _add_numbers(self):
        '''Number the headings of all files together.'''
        commands, depths, appendices, counters = [], [], [], []
        entries = dict()
        for index, event in enumerate(self._events):
            if isinstance(event, tuple):
                entry, starred = event
                entries[index] = entry
                commands.append(SectioningCommand(index, entry.block[4], starred))
                continue
            change = event(index)
            if isinstance(change, SecnumDepthChange):
                depths.append(change)
            elif isinstance(change, AppendixStart):
                appendices.append(change)
            else:
                counters.append(change)
        numbers = calculate_structure_numbers(
            commands, depths, appendix_starts=appendices, counter_changes=counters)
        for index, entry in entries.items():
            entry.number = numbers[index]
