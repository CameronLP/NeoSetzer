#!/usr/bin/env python3
# coding: utf-8

# Copyright (C) 2017-present Robert Griesel
# Copyright (C) 2026-present Sam-Fic
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with this program. If not, see <http://www.gnu.org/licenses/>

import gi
gi.require_version('Gtk', '4.0')
from gi.repository import Gtk, Gdk

from setzer.app.service_locator import ServiceLocator
from setzer.helpers.toast import show as show_toast
import setzer.workspace.sidebar.document_structure_page.todos_viewgtk as todos_section_view


class TodosSection(object):

    def __init__(self, data_provider):
        self.data_provider = data_provider
        self.data_provider.connect('data_updated', self.update_items)

        self.todos = list()
        # 从 settings 恢复「显示所有文档 todos」偏好
        self._show_all = ServiceLocator.get_settings().get_value('window_state', 'todos_show_all_documents')

        self.view = todos_section_view.TodosSectionView(self)

    def on_row_activated(self, row):
        self.jump_to_todo(row.item_data)

    def jump_to_todo(self, todo):
        if todo is None:
            return

        document = todo[2]
        line_number = document.source_buffer.get_iter_at_offset(todo[1]).get_line()
        self.data_provider.workspace.set_active_document(document)
        document.reveal_line(line_number, mode='context', grab_focus=True)

    def copy_todo(self, todo):
        if todo is None:
            return
        text = todo[0]
        clipboard = Gdk.Display.get_default().get_clipboard()
        clipboard.set(text)

    def mark_as_done(self, todo):
        '''Remove the to-do from the text, and offer to bring it back.'''
        if todo is None or todo[2] is None:
            return False
        document = todo[2]
        buffer = document.source_buffer
        before = buffer.get_slice(*buffer.get_bounds(), True)
        self.delete_todo(todo)
        after = buffer.get_slice(*buffer.get_bounds(), True)
        length = len(before) - len(after)
        if length <= 0:
            return False
        # The text was removed in one piece, at or before the to-do.
        start = min(todo[1], len(after))
        while before[:start] != after[:start]:
            start -= 1
        removed = before[start:start + length]
        # A mark, so that it also fits after other edits.
        mark = buffer.create_mark(None, buffer.get_iter_at_offset(start), True)
        show_toast(_('To-do marked as done'), button_label=_('Undo'),
                   on_button_clicked=lambda: self._bring_back(
                       document, mark, removed), timeout=8, throttle_ms=None)
        return True

    def _bring_back(self, document, mark, text):
        if document not in self.data_provider.workspace.get_all_documents():
            return
        buffer = document.source_buffer
        with document.user_action_group():
            buffer.insert(buffer.get_iter_at_mark(mark), text)
        buffer.delete_mark(mark)

    def get_line(self, todo):
        return todo[2].source_buffer.get_iter_at_offset(todo[1]).get_line()

    def delete_todo(self, todo):
        if todo is None:
            return

        text, offset, document = todo
        if document is None:
            return

        start_iter = document.source_buffer.get_iter_at_offset(offset)

        command_end = start_iter.copy()
        command_end.forward_chars(len('\\todo'))
        if start_iter.get_slice(command_end) != '\\todo':
            self._delete_comment_todo(document, text, offset)
            return

        # Find the opening brace after \todo
        brace_iter = start_iter.copy()
        result = brace_iter.forward_search('{', Gtk.TextSearchFlags.VISIBLE_ONLY, None)
        if result is None:
            return
        open_brace = result[0]

        # Find the matching closing brace
        close_brace = open_brace.copy()
        depth = 1
        close_brace.forward_char()
        while depth > 0 and not close_brace.is_end():
            ch = close_brace.get_char()
            if ch == '{':
                depth += 1
            elif ch == '}':
                depth -= 1
            close_brace.forward_char()

        if depth == 0:
            close_brace.backward_char()
            buffer = document.source_buffer
            with document.user_action_group():
                # 全程用偏移量定位：buffer 每次删除都会使既有迭代器失效
                # （GTK 报 "Invalid text buffer iterator" 警告），不能跨删除复用。
                start_offset = start_iter.get_offset()
                close_offset = close_brace.get_offset()
                # 删除 "\todo{内容"（不含结尾的 }）。删除后其后的字符整体
                # 前移：'}' 现位于 start_offset（原 \todo 起始处）。
                buffer.delete(buffer.get_iter_at_offset(start_offset),
                              buffer.get_iter_at_offset(close_offset))
                # 再删除结尾的 } 及其后可能的换行（\r\n / \n / \r）
                tail = buffer.get_slice(
                    buffer.get_iter_at_offset(start_offset),
                    buffer.get_iter_at_offset(min(start_offset + 3,
                                                  buffer.get_char_count())),
                    True)
                if tail.startswith('}\r\n'):
                    end_offset = start_offset + 3
                elif tail.startswith('}\n') or tail.startswith('}\r'):
                    end_offset = start_offset + 2
                else:
                    end_offset = start_offset + 1
                buffer.delete(buffer.get_iter_at_offset(start_offset),
                              buffer.get_iter_at_offset(end_offset))

    def _delete_comment_todo(self, document, text, offset):
        '''Remove a to-do in a comment, up to the end of its line.

        A line that is empty afterwards is removed too. A % right after other
        text stays: it keeps LaTeX from adding a space there.'''
        buffer = document.source_buffer
        start = buffer.get_iter_at_offset(offset)
        end = start.copy()
        if not end.ends_line():
            end.forward_to_line_end()
        # The text may have changed since the list was made.
        if not start.get_slice(end).rstrip().endswith(text):
            return

        line_start = start.copy()
        line_start.set_line_offset(0)
        before = line_start.get_slice(start)
        if not before.strip():
            start = line_start
            end.forward_line()
        elif before[-1].isspace():
            start.backward_chars(len(before) - len(before.rstrip()))
        elif start.get_char() == '%':
            start.forward_char()
        with document.user_action_group():
            buffer.delete(start, end)

    def toggle_show_all(self, show_all):
        '''切换是否显示所有打开文档的 todos。同时持久化到 settings。'''
        settings = ServiceLocator.get_settings()
        settings.set_value('window_state', 'todos_show_all_documents', show_all)
        self._show_all = show_all
        self.update_items()

    #@timer
    def update_items(self, *params):
        todos = list()
        document = self.data_provider.document
        # 始终包含当前文档的 todos；最后一个文档关闭后为空列表。
        if document is not None:
            for todo in document.parser.symbols['todos_with_offset']:
                todos.append([todo[0], todo[1], document])
        # 若开启「显示所有文档」，追加其他已打开的同类可构建文档的 todos
        if self._show_all and document is not None:
            workspace = self.data_provider.workspace
            for doc in workspace.open_documents:
                if doc is document:
                    continue
                checker = getattr(doc, 'is_buildable_document', None)
                if not callable(checker):
                    checker = doc.is_latex_document
                if not checker():
                    continue
                doc_language = getattr(doc, 'language', None)
                current_language = getattr(document, 'language', None)
                if (doc_language and current_language
                        and doc_language != current_language):
                    continue
                for todo in doc.parser.symbols['todos_with_offset']:
                    todos.append([todo[0], todo[1], doc])
        # 包含子文件（\input 等）
        for include_document in self.data_provider.integrated_includes:
            for todo in include_document.parser.symbols['todos_with_offset']:
                # 若已在上一步包含（show_all 且 include_document 也在 open_documents 中），
                # 避免重复追加（已包含的 offset 唯一，set 去重）
                if self._show_all:
                    continue
                todos.append([todo[0], todo[1], include_document])
        todos.sort(key=lambda todo: todo[1])
        self.todos = todos

        self.view.populate()
        if document is None:
            self.todos = list()
            self.view._ctx_todo = None
