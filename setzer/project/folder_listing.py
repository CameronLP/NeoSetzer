#!/usr/bin/env python3
# coding: utf-8

# Copyright (C) 2026-present Sam-Fic
# SPDX-License-Identifier: GPL-3.0-or-later

'''The files and folders of a project, for the sidebar. Needs no display.'''

import os
import re
from typing import NamedTuple


# Made by a build. The PDF is not in the list, it is the result.
BUILD_FILE_ENDINGS = (
    '.acn', '.acr', '.alg', '.aux', '.bbl', '.bcf', '.blg', '.dvi',
    '.fdb_latexmk', '.fls', '.glg', '.glo', '.gls', '.idx', '.ilg', '.ind',
    '.ist', '.lof', '.log', '.lot', '.nav', '.out', '.out.ps', '.run.xml',
    '.snm', '.synctex', '.synctex.gz', '.synctex(busy)', '.toc', '.vrb',
    '.xdv')

# Text inside, but shown by other apps.
_EXTERNAL_ENDINGS = ('.pdf', '.svg', '.eps', '.ps')
_MAX_TEXT_BYTES = 5 * 1024 * 1024

# A main file in the home folder must not make the search read all of it.
MAX_SEARCHED_ENTRIES = 20000
MAX_RESULTS = 200


class FolderEntry(NamedTuple):
    path: str
    is_folder: bool

    @property
    def name(self):
        return os.path.basename(self.path)


def is_build_file(name):
    return name.lower().endswith(BUILD_FILE_ENDINGS)


def _sort_key(entry):
    # Folders first, and fig2 before fig10.
    parts = re.split(r'(\d+)', entry.name.casefold())
    return (not entry.is_folder,
            [(0, int(part), '') if part.isdecimal() else (1, 0, part)
             for part in parts], entry.name)


def list_folder(folder, build_files=False):
    '''The entries of one folder. Hidden files are always left out.'''
    entries = []
    try:
        with os.scandir(folder) as scan:
            for item in scan:
                if item.name.startswith('.') or item.name == '__pycache__':
                    continue
                try:
                    is_folder = item.is_dir()
                except OSError:
                    is_folder = False
                if not is_folder and not build_files and is_build_file(item.name):
                    continue
                entries.append(FolderEntry(item.path, is_folder))
    except OSError:
        return []
    return sorted(entries, key=_sort_key)


def list_all_files(folder, build_files=False, limit=MAX_SEARCHED_ENTRIES):
    '''The files of a folder and its subfolders, nearest first.

    Linked folders are not followed, they can lead back to the folder.'''
    files = []
    pending = [folder]
    count = 0
    while pending and count < limit:
        current = pending.pop(0)
        for entry in list_folder(current, build_files):
            count += 1
            if not entry.is_folder:
                files.append(entry)
            elif not os.path.islink(entry.path):
                pending.append(entry.path)
    return files


def search_files(files, folder, query, limit=MAX_RESULTS):
    '''The files with the query in their path below the folder.'''
    query = query.casefold()
    found = []
    for entry in files:
        if query in os.path.relpath(entry.path, folder).casefold():
            found.append(entry)
    # A hit in the name is more likely meant than one in the folder.
    found.sort(key=lambda entry: query not in entry.name.casefold())
    return found[:limit]


def is_text_file(filename):
    '''Whether the editor can open the file.'''
    if filename.lower().endswith(_EXTERNAL_ENDINGS):
        return False
    try:
        if os.path.getsize(filename) > _MAX_TEXT_BYTES:
            return False
        with open(filename, 'rb') as file:
            return b'\0' not in file.read(8192)
    except OSError:
        # The editor tells why it cannot be opened.
        return True
