#!/usr/bin/env python3
# coding: utf-8

# Copyright (C) 2026-present Sam-Fic
# SPDX-License-Identifier: GPL-3.0-or-later

'''The labels in all files of a LaTeX project, open or not.'''

import bisect
import os
import re

from setzer.document.parser.parser_latex import ParserLaTeX
from setzer.helpers import path as path_helpers

_LABEL_REGEX = re.compile(r'\\label\{([^{}]*)\}')


class ClosedFile(object):
    '''What is needed of a file that is not open in the editor.'''

    def __init__(self, filename, text):
        self.filename = filename
        symbols = ParserLaTeX.extract_source_symbols(text)
        self.includes = symbols['includes']
        self.references = symbols['references']
        # Same length as the text, so the offsets are right.
        masked = ParserLaTeX.mask_comments_and_verbatim(text)
        self.labels = [(match.group(1).strip(), match.start())
                       for match in _LABEL_REGEX.finditer(masked)
                       if match.group(1).strip()]

        self._line_starts = [0]
        self._line_starts.extend(
            match.end() for match in re.finditer('\n', text))

    def get_line(self, offset):
        return bisect.bisect_right(self._line_starts, offset) - 1

    def get_displayname(self):
        return os.path.basename(self.filename)


class ProjectLabels(object):

    def __init__(self, workspace):
        self.workspace = workspace
        self._closed_files = dict()

    def get_files(self, main_filename):
        '''Follow the includes from the main file.

        Returns the open documents and a ClosedFile for each of the others.
        Closed files are only read again after they have changed.
        '''
        documents = list()
        closed_files = dict()
        if main_filename is None or not main_filename.endswith('.tex'):
            self._closed_files = closed_files
            return documents, list()
        main_dirname = os.path.dirname(main_filename)
        seen = set()
        pending = [os.path.abspath(main_filename)]
        while pending:
            filename = pending.pop(0)
            if filename in seen:
                continue
            seen.add(filename)
            document = self.workspace.get_document_by_filename(filename)
            if document is not None and not getattr(document, '_content_pending', False):
                documents.append(document)
                includes = [include[0] for include in
                            document.parser.symbols['included_latex_files']]
            else:
                entry = self._read(filename)
                if entry is None:
                    continue
                closed_files[filename] = entry
                includes = entry[1].includes
            pending.extend(
                os.path.abspath(path_helpers.get_abspath_with_fallback(
                    include, main_dirname, os.path.dirname(filename)))
                for include in includes)
        self._closed_files = closed_files
        return documents, [file for state, file in closed_files.values()]

    def _read(self, filename):
        try:
            stat = os.stat(filename)
            state = (stat.st_mtime_ns, stat.st_size)
            entry = self._closed_files.get(filename)
            if entry is None or entry[0] != state:
                # Line ends as in the editor, for the offsets.
                with open(filename, encoding='utf-8', errors='replace') as file:
                    entry = (state, ClosedFile(filename, file.read()))
            return entry
        except OSError:
            return None
