#!/usr/bin/env python3
# coding: utf-8

# Copyright (C) 2026-present Sam-Fic
# SPDX-License-Identifier: GPL-3.0-or-later

'''The text of all files of a document that is split across files.

The includes are followed from the main file, open or not. Open files are
taken from the editor, so changes that are not saved count.
'''

import os
import re

import setzer.helpers.path as path_helpers
from setzer.document.parser.parser_latex import (
    _PROJECT_DEPENDENCIES_REGEX_PATTERN, ParserLaTeX)
from setzer.project.files import MAX_SOURCE_BYTES, TEXT_EXTENSIONS
from setzer.project.search_replace import EXCLUDED_DIRECTORIES

_DEPENDENCIES_REGEX = re.compile(_PROJECT_DEPENDENCIES_REGEX_PATTERN)
_PACKAGES_REGEX = re.compile(r'\\(?:usepackage|RequirePackage)\s*(?:\[[^\[\]]*\]\s*)?\{([^{}]+)\}')
_LATEX_EXTENSIONS = ('.tex', '.sty', '.cls', '.lco')
# So that a folder with a lot in it does not block the editor.
MAX_FOLDER_FILES = 2000


class ProjectSource(object):
    '''One file. document is None if it is not open.'''

    def __init__(self, filename, document, state, text):
        self.filename = filename
        self.document = document
        self.state = state
        self.text = text
        # For what users of this class find out about the text.
        self.cache = dict()

    def get_names(self):
        '''The files it includes, in their order, as written.'''
        if 'names' not in self.cache:
            self.cache['names'] = self._find_names()
        return self.cache['names']

    def _find_names(self):
        if (self.filename is not None and
                not self.filename.lower().endswith(_LATEX_EXTENSIONS)):
            return list()
        symbols = getattr(getattr(self.document, 'parser', None), 'symbols', None)
        if symbols and 'included_project_files' in symbols:
            # Already known for an open file, and this is asked while typing.
            return ([name for name, offset in symbols['included_project_files']]
                    + [self._with_extension(name, '.sty')
                       for name in sorted(symbols['packages'])]
                    + [name for name, offset in symbols['included_latex_files']]
                    + sorted(symbols['bibliographies']))
        masked = ParserLaTeX.mask_comments_and_verbatim(self.text)
        names = list()
        for match in _DEPENDENCIES_REGEX.finditer(masked):
            extension = '.lco' if match.group(1) == 'LoadLetterOption' else '.cls'
            names.append(self._with_extension(match.group(2), extension))
        for match in _PACKAGES_REGEX.finditer(masked):
            names.extend(self._with_extension(name.strip(), '.sty')
                         for name in match.group(1).split(',') if name.strip())
        symbols = ParserLaTeX.extract_source_symbols(self.text)
        names.extend(symbols['includes'])
        names.extend(sorted(symbols['bibliographies']))
        return names

    @staticmethod
    def _with_extension(name, extension):
        return name if name.endswith(extension) else name + extension


class ProjectSources(object):

    def __init__(self, workspace):
        self.workspace = workspace
        # filename -> ProjectSource; only the files of the last call.
        self._sources = dict()
        self._used = dict()

    def get_main_filename(self, document):
        workspace = self.workspace
        if document.get_filename() is None:
            return None
        main = workspace.get_root_or_active_latex_document(document)
        if main is not None and main is not document:
            return main.get_filename()
        filename = (workspace.resolve_project_root_filename(document)
                    or workspace.get_fragment_main_filename(document))
        if filename is None:
            # Without a project folder, and before the first build.
            including = self._find_including_document(document)
            filename = (including or document).get_filename()
        return filename

    def get_sources(self, document, with_folder=False):
        '''The files in the order of the document.

        The given document is always one of them. with_folder adds the other
        text files of a project folder that was opened.
        '''
        filename = document.get_filename()
        if filename is None:
            return [ProjectSource(None, document, None, document.get_all_text())]
        self._used = dict()
        main_filename = self.get_main_filename(document)
        sources = self._follow(main_filename)
        if self._find(sources, filename) is None:
            sources.update(self._follow(filename, os.path.dirname(main_filename)))
        if with_folder:
            for path in self._get_folder_files(document):
                if path not in sources:
                    source = self._read(path)
                    if source is not None:
                        sources[path] = source
        self._sources, self._used = self._used, dict()
        return list(sources.values())

    @staticmethod
    def _find(sources, filename):
        return sources.get(os.path.abspath(filename))

    def _follow(self, start, main_dirname=None):
        '''The file and all that it includes, at any depth.'''
        if main_dirname is None:
            main_dirname = os.path.dirname(start)
        sources = dict()
        pending = [os.path.abspath(start)]
        while pending:
            path = pending.pop(0)
            if path in sources:
                continue
            source = self._read(path)
            # Packages of the TeX installation are not found here.
            if source is None:
                continue
            sources[path] = source
            dirname = os.path.dirname(path)
            pending[:0] = [
                os.path.abspath(path_helpers.get_abspath_with_fallback(
                    name, main_dirname, dirname))
                for name in source.get_names()]
        return sources

    def _find_including_document(self, document):
        '''The open document that includes this one, or None.

        With a chapter and the main file, it is the main file.'''
        best, count = None, 0
        for candidate in self.workspace.open_latex_documents:
            if candidate is document or candidate.get_filename() is None:
                continue
            sources = self._follow(candidate.get_filename())
            if (len(sources) > count
                    and self._find(sources, document.get_filename()) is not None):
                best, count = candidate, len(sources)
        return best

    def _get_folder_files(self, document):
        folder = self.workspace.get_opened_project_folder(document)
        filenames = list()
        if folder is None:
            return filenames
        for directory, folders, names in os.walk(folder):
            folders[:] = sorted(name for name in folders if not name.startswith('.')
                                and name not in EXCLUDED_DIRECTORIES)
            for name in sorted(names):
                extension = os.path.splitext(name)[1].lower()
                if extension in TEXT_EXTENSIONS or extension == '.typ':
                    filenames.append(os.path.abspath(os.path.join(directory, name)))
            if len(filenames) >= MAX_FOLDER_FILES:
                break
        return filenames[:MAX_FOLDER_FILES]

    def _read(self, filename):
        document = self.workspace.get_document_by_filename(filename)
        if document is not None and getattr(document, '_content_pending', False):
            document = None
        text = None
        try:
            if document is not None:
                state = text = document.get_all_text()
            else:
                stat = os.stat(filename)
                if stat.st_size > MAX_SOURCE_BYTES:
                    return None
                state = (stat.st_mtime_ns, stat.st_size)
            source = self._used.get(filename) or self._sources.get(filename)
            if (source is None or source.document is not document
                    or source.state != state):
                if text is None:
                    # Line ends as in the editor, for the offsets.
                    with open(filename, encoding='utf-8', errors='replace') as file:
                        text = file.read()
                # As the document spells its name, to compare them.
                source = ProjectSource(
                    filename if document is None else document.get_filename(),
                    document, state, text)
        except OSError:
            return None
        self._used[filename] = source
        return source
