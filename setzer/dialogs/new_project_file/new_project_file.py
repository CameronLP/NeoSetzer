#!/usr/bin/env python3
# coding: utf-8

# Copyright (C) 2026-present Sam-Fic
# SPDX-License-Identifier: GPL-3.0-or-later

import os
import re

import setzer.dialogs.new_project_file.new_project_file_viewgtk as view
from setzer.document.include_edit import get_include_edit

_EXTENSIONS = ('.tex', '.bib')
# These have a meaning in LaTeX, also within \input{...}.
_FORBIDDEN_REGEX = re.compile(r'[{}%#~$&^\\,"\x00-\x1f]')


class NewProjectFileDialog(object):
    '''Creates a file next to or below the main document and opens it.'''

    def __init__(self, main_window, workspace):
        self.main_window = main_window
        self.workspace = workspace
        self.main_filename = None
        self.view = None

    def run(self, main_filename):
        self.main_filename = main_filename
        self.view = view.NewProjectFileView(
            self.main_window, os.path.dirname(main_filename),
            os.path.basename(main_filename))
        self.view.name_row.connect('changed', self.on_name_changed)
        self.view.type_row.connect('notify::selected', self.on_type_changed)
        self.view.cancel_button.connect('clicked', self.on_cancel_clicked)
        self.view.create_button.connect('clicked', self.on_create_clicked)
        self.update()
        self.view.present(self.main_window)
        self.view.name_row.grab_focus()

    def on_name_changed(self, row):
        extension = os.path.splitext(row.get_text().strip())[1].lower()
        if extension in _EXTENSIONS:
            self.view.type_row.set_selected(_EXTENSIONS.index(extension))
        self.update()

    def on_type_changed(self, row, pspec):
        self.update()

    def on_cancel_clicked(self, button):
        self.view.close()

    def update(self):
        path, message = self.get_path()
        self.view.show_message(message)
        self.view.create_button.set_sensitive(path is not None)

    def get_path(self):
        '''The path relative to the main document, and what is wrong with it.'''
        name = self.view.name_row.get_text().strip()
        root, extension = os.path.splitext(name)
        if extension.lower() in _EXTENSIONS:
            name = root
        if not name:
            return None, None
        if _FORBIDDEN_REGEX.search(name):
            return None, _('This name has characters that do not work in LaTeX')
        parts = name.split('/')
        if '..' in parts or parts[0] == '':
            return None, _('The file has to be in the project folder')
        if any(part in ('', '.') or part.startswith('.') for part in parts):
            return None, None
        path = name + _EXTENSIONS[self.view.type_row.get_selected()]
        if os.path.lexists(self.get_filename(path)):
            return None, _('A file with this name already exists')
        return path, None

    def get_filename(self, path):
        return os.path.join(os.path.dirname(self.main_filename), path)

    def on_create_clicked(self, button):
        path = self.get_path()[0]
        if path is None:
            return
        filename = self.get_filename(path)
        try:
            os.makedirs(os.path.dirname(filename), exist_ok=True)
            # Fails if the file has appeared in the meantime.
            with open(filename, 'x', encoding='utf-8'):
                pass
        except OSError as error:
            self.view.show_message(_('Could not create the file: {error}').format(
                error=error.strerror or error))
            return
        include = self.view.include_row.get_active()
        self.view.close()
        if include:
            self.include(path)
        self.workspace.open_document_by_filename(filename, notify_on_failure=True)

    def include(self, path):
        document = self.workspace.open_document_by_filename(
            self.main_filename, notify_on_failure=True)
        if document is None:
            return
        buffer = document.source_buffer
        text = buffer.get_text(buffer.get_start_iter(), buffer.get_end_iter(), True)
        cursor = buffer.get_iter_at_mark(buffer.get_insert()).get_offset()
        offset, inserted = get_include_edit(text, path, cursor)
        with document.user_action_group():
            buffer.insert(buffer.get_iter_at_offset(offset), inserted)
