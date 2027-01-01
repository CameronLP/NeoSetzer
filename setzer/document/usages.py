#!/usr/bin/env python3
# coding: utf-8

# Copyright (C) 2026-present Sam-Fic
# SPDX-License-Identifier: GPL-3.0-or-later

'''Find the places in a project where a label or a BibTeX entry is used.'''

from collections import namedtuple

from setzer.document.bibtex import citations
from setzer.document.parser.parser_latex import ParserLaTeX
from setzer.document.project_labels import ProjectLabels

# document is None when the file is not open. line starts at 0.
Usage = namedtuple('Usage', ('document', 'filename', 'line', 'text'))


def find_in_latex(source, kind, name):
    r'''The offsets of the \ref (``kind`` is 'label') or \cite commands.'''
    masked = ParserLaTeX.mask_comments_and_verbatim(source)
    if kind == 'label':
        return ParserLaTeX.find_references(masked, name)
    return [offset for offset, keys in citations.iter_citations(masked)
            if name in keys]


def _get_usages(source, offsets, document, filename):
    usages = list()
    for offset in offsets:
        line = source.count('\n', 0, offset)
        # Two on one line are one place to go to.
        if usages and usages[-1].line == line:
            continue
        start = source.rfind('\n', 0, offset) + 1
        end = source.find('\n', offset)
        text = source[start:end if end != -1 else len(source)].strip()
        usages.append(Usage(document, filename, line, text))
    return usages


def find_usages(data_provider, kind, name):
    '''All usages in the files of the project, open or not.'''
    documents = list()
    if data_provider.document is not None:
        documents.append(data_provider.document)
    documents.extend(data_provider.integrated_includes)
    others, closed_files = ProjectLabels(data_provider.workspace).get_files(
        data_provider.get_files_main()['filename'])
    documents.extend(other for other in others if other not in documents)

    usages = list()
    for document in documents:
        source = document.get_all_text()
        if document.is_typst_document():
            offsets = [offset for key, offset
                       in document.parser.symbols['refs_with_offset']
                       if key == name]
        else:
            offsets = find_in_latex(source, kind, name)
        usages.extend(_get_usages(
            source, offsets, document, document.get_filename()))
    for file in closed_files:
        try:
            with open(file.filename, encoding='utf-8', errors='replace') as opened:
                source = opened.read()
        except OSError:
            continue
        usages.extend(_get_usages(
            source, find_in_latex(source, kind, name), None, file.filename))
    return usages
