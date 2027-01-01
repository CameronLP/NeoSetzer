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
# along with this program. If not to, see <http://www.gnu.org/licenses/>

import os.path

import gi
gi.require_version('Gtk', '4.0')
from gi.repository import Gtk, Gio

import setzer.workspace.sidebar.document_structure_page.sidebar_list_viewgtk as sidebar_list_view
from setzer.app.service_locator import ServiceLocator
from setzer.helpers import a11y
from setzer.workspace.sidebar.document_structure_page.item_details import (
    DetailsPopover, get_section_title, line_text, make_details_button)


class TodosSectionView(sidebar_list_view.SidebarListView):

    def __init__(self, model):
        sidebar_list_view.SidebarListView.__init__(self, model)
        self.set_placeholder_info(
            'circle-check-cross-symbolic',
            _('No To-Dos'),
            _('Add \\todo{...} to keep track of tasks')
        )
        # 右键菜单上下文：被右键的 todo，win.todo-ctx-* action 激活时读取。
        self._ctx_todo = None
        # 菜单为静态三项（Jump to / Copy / Mark as Done），常驻挂到
        # sidebar.menu_model；被右键的 todo 由 setup-menu 信号更新，
        # 空白处右键（无上下文）时在 setup-menu 里禁用三项。
        self.sidebar.set_menu_model(self._build_menu_model())
        # 把上下文 action 注册到主窗口而非 PopoverMenu（见 _register_context_actions）。
        self._register_context_actions()

        # 「只看当前文档 / 汇总全部打开文档」：标题旁筛选菜单里的单选项。
        self.filter_menu = Gio.Menu()
        self.filter_menu.append(_('This Document'), 'filter.documents::current')
        self.filter_menu.append(_('All Documents'), 'filter.documents::all')
        show_all = self.model._show_all
        self.add_filter_action(
            'documents', 'all' if show_all else 'current', self._on_documents_changed)
        self.set_filter_text(_('All') if show_all else '')

    def _on_documents_changed(self, name):
        self.model.toggle_show_all(name == 'all')
        self.set_filter_text(_('All') if name == 'all' else '')

    def populate(self):
        # 签名 = 每个 todo 的文本与所属文档。按键不动 \\todo 时签名命中，
        # 只原地更新行号，不重建列表（也不会关掉打开着的详情）。
        todos = list(self.model.todos)
        signature = tuple((todo[0], id(todo[2]), todo[2].get_displayname())
                          for todo in todos)
        if not self.populate_if_changed(signature):
            for item, todo in zip(self._items, self._group(todos)):
                item.item_data = todo
                item.set_subtitle(line_text(self.model.get_line(todo)))
            return
        self.clear_items()
        # Emptying the list also forgets the signature.
        self._last_signature = signature
        for todo in self._group(todos):
            document = todo[2]
            key = id(document)
            if key not in self._sections:
                self.add_section(
                    key, os.path.basename(document.get_displayname()))
            item = self.make_item(
                ' '.join(todo[0].split()),
                subtitle=line_text(self.model.get_line(todo)),
                tooltip=todo[0].strip() + '\n' + document.get_displayname())
            item.item_data = todo
            item.details_button = make_details_button(
                lambda item=item: self._create_details(item.item_data))
            item.set_suffix(self.make_suffix(
                item.details_button, self._make_check_button(item)))
            self.append_item(key, item)
        self.select_first()

    @staticmethod
    def _group(todos):
        '''按来源文档分组（组内保持 offset 排序），与各行的先后一致。'''
        groups = dict()
        for todo in todos:
            groups.setdefault(id(todo[2]), list()).append(todo)
        return [todo for group in groups.values() for todo in group]

    def _make_check_button(self, item):
        button = Gtk.CheckButton()
        button.set_valign(Gtk.Align.CENTER)
        button.set_tooltip_text(_('Mark as Done'))
        a11y.label_widget(button, _('Mark as Done'))
        button.connect('toggled', self._on_check_toggled, item)
        return button

    def _on_check_toggled(self, button, item):
        if button.get_active() and not self.model.mark_as_done(item.item_data):
            # The text has changed in the meantime.
            button.set_active(False)

    def _create_details(self, todo):
        text, offset, document = todo
        popover = DetailsPopover(text)
        popover.add_row(_('File'), os.path.basename(
            document.get_displayname()) + ' · ' + line_text(self.model.get_line(todo)))
        popover.add_row(_('Section'), get_section_title(document, offset))
        popover.add_button(_('Jump To'), lambda: self.model.jump_to_todo(todo))
        popover.add_button(
            _('Mark as Done'), lambda: self.model.mark_as_done(todo))
        return popover

    def _build_menu_model(self):
        menu = Gio.Menu()

        # Navigation section
        nav_section = Gio.Menu()
        nav_section.append_item(Gio.MenuItem.new(_('Jump To'), 'win.todo-ctx-jump-to'))
        nav_section.append_item(Gio.MenuItem.new(_('Details'), 'win.todo-ctx-details'))
        menu.append_section(None, nav_section)

        # Actions section
        actions_section = Gio.Menu()
        actions_section.append_item(Gio.MenuItem.new(_('Copy'), 'win.todo-ctx-copy'))
        actions_section.append_item(Gio.MenuItem.new(_('Mark as Done'), 'win.todo-ctx-delete'))
        menu.append_section(None, actions_section)

        return menu

    def _register_context_actions(self):
        '''在 main_window 上注册带 win. 前缀的上下文 action。

        把 action 注册到窗口而非 PopoverMenu，可避免 Gtk.PopoverMenu 基于
        menu model 渲染的菜单项在点击时无法解析到 action group 的问题
        （与 files_viewgtk 的修复相同，见 commit 9c8e0c23）。
        '''
        main_window = ServiceLocator.get_main_window()
        if main_window is None:
            return
        if main_window.lookup_action('todo-ctx-jump-to') is not None:
            return  # 已经注册过

        def add(name, callback):
            action = Gio.SimpleAction.new(name, None)
            action.connect('activate', callback)
            main_window.add_action(action)

        add('todo-ctx-jump-to', self._on_action_jump_to)
        add('todo-ctx-details', lambda *args: self.show_details())
        add('todo-ctx-copy', self._on_action_copy)
        add('todo-ctx-delete', self._on_action_delete)

    def _on_setup_menu(self, sidebar, item):
        # 惰性补注册：万一初始化顺序导致 __init__ 时 main_window 尚未就绪，
        # 这里再尝试一次（_register_context_actions 内部幂等）。
        self._register_context_actions()
        # 记录被右键的 todo（点空白处时 item 为 None）。
        self.set_details_item(item)
        self._ctx_todo = getattr(item, 'item_data', None) if item is not None else None
        # 空白处右键也走同一条 setup-menu 通路：三项一律置灰，避免显示
        # 可点击、点了却毫无反应（presenter 侧对 None 直接 return）。
        self._set_ctx_actions_enabled(self._ctx_todo is not None)

    def _set_ctx_actions_enabled(self, enabled):
        main_window = ServiceLocator.get_main_window()
        if main_window is None:
            return
        for name in ('todo-ctx-jump-to', 'todo-ctx-details', 'todo-ctx-copy', 'todo-ctx-delete'):
            action = main_window.lookup_action(name)
            if action is not None:
                action.set_enabled(enabled)

    def _on_action_jump_to(self, action, parameter):
        self.model.jump_to_todo(self._ctx_todo)

    def _on_action_copy(self, action, parameter):
        self.model.copy_todo(self._ctx_todo)

    def _on_action_delete(self, action, parameter):
        self.model.mark_as_done(self._ctx_todo)
