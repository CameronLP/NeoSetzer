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

from setzer.app.service_locator import ServiceLocator
from setzer.document.insert_targets import InsertTargets
from setzer.helpers.folder_project import is_beamer_source
from setzer.workspace.shortcutsbar.symbols_popover import SymbolsPopover
from setzer.workspace.shortcutsbar.insert_target_popover import CitationPopover, ReferencePopover


class ShortcutsBar(object):

    def __init__(self, workspace):
        self.workspace = workspace
        self.view = ServiceLocator.get_main_window().shortcutsbar
        targets = InsertTargets(workspace)
        self.reference_popover = ReferencePopover(workspace, self.view, targets)
        self.citation_popover = CitationPopover(workspace, self.view, targets)
        self.symbols_popover = SymbolsPopover(workspace, self.view)

        self.view.button_search.connect('clicked', self.on_find_button_clicked)

        self.workspace.connect('document_removed', self.on_document_removed)
        self.workspace.connect('new_active_document', self.on_new_active_document)
        self.workspace.connect('root_state_change', self.on_root_state_change)

        # Pass-10: build_log_paned 已移除（build_log 改为弹窗）。原 width-changed
        # 监听早已无操作（注释说明），此处一并清理。
        self.document = self.workspace.active_document
        if self.document != None:
            self.document.search.connect('mode_changed', self.update_buttons)
            if self.document.is_buildable_document():
                self.document.build_system.connect(
                    'latex_interpreter_changed', self.on_latex_interpreter_changed)
            self.view.rebuild_static_more_menu(self.document, self._is_beamer_context())

        # 按钮构造时默认全可见：非 LaTeX 文档 / 没有可构建文档的初始状态必须
        # 在这里收敛一次，不能等后续信号（会话恢复的首个文档不会补发）。
        self.update_buttons()

    def on_document_removed(self, workspace=None, parameter=None):
        if self.workspace.active_document == None:
            if self.document != None:
                self.document.search.disconnect('mode_changed', self.update_buttons)
                if self.document.is_buildable_document():
                    self.document.build_system.disconnect(
                        'latex_interpreter_changed', self.on_latex_interpreter_changed)
            self.document = None

        self.update_buttons()

    def on_new_active_document(self, workspace=None, parameter=None):
        if self.document != None:
            self.document.search.disconnect('mode_changed', self.update_buttons)
            if self.document.is_buildable_document():
                self.document.build_system.disconnect(
                    'latex_interpreter_changed', self.on_latex_interpreter_changed)

        self.document = self.workspace.active_document
        if self.document != None:
            self.document.search.connect('mode_changed', self.update_buttons)
            if self.document.is_buildable_document():
                self.document.build_system.connect(
                    'latex_interpreter_changed', self.on_latex_interpreter_changed)
            # 「更多 ▸ Document」里的解释器快照按活动文档重建（不再在展开
            # 菜单时换模型——那会把正在显示的 popover 拆掉）。
            self.view.rebuild_static_more_menu(self.document, self._is_beamer_context())

        self.update_buttons()

    def on_root_state_change(self, workspace, state):
        self.update_buttons()
        # 项目根变化会改变 beamer 判定对象（子文档自身没有 \documentclass）。
        if self.document is not None:
            self.view.rebuild_static_more_menu(
                self.document, self._is_beamer_context())

    def _is_beamer_context(self):
        '''「更多」里 Beamer 子菜单的显示条件：根文档的文档类是 beamer。

        判定对象取无副作用的 root-or-active 链（显式项目根优先，否则活跃
        LaTeX 文档），不打开任何文件。取不到 LaTeX 上下文时保守返回 True，
        让非 beamer 误藏只可能发生在判定明确失败之外的场景。
        '''
        target = self.workspace.get_root_or_active_latex_document()
        if target is None:
            return True
        return is_beamer_source(target.get_all_text())

    def on_latex_interpreter_changed(self, *args):
        '''解释器变更后刷新「更多 ▸ Document」里的引擎快照。

        build_system 的 add_change_code 以无参数形式回调（见
        setzer/helpers/observable.py），因此这里只能取 *args 忽略实参。'''
        if self.document is not None:
            self.view.rebuild_static_more_menu(self.document, self._is_beamer_context())

    def update_buttons(self, workspace=None, parameter=None):
        if self.document == None: return

        # 搜索入口合并为一个按钮：无论是 search 还是 replace 模式，都显示按下。
        self.view.button_search.set_active(self.document.search.search_bar_mode in ('search', 'replace'))

        is_latex = self.document.is_latex_document()
        # _base_visible 让 reflow 区分"update_buttons 隐藏"和
        # "reflow overflow 隐藏"——reflow 只 overflow base-visible 的按钮，
        # 不会意外显示被 update_buttons 隐藏的非 latex 按钮。
        for btn in [self.view.sectioning_button, self.view.crossref_button,
                    self.view.bibliography_button, self.view.list_button,
                    self.view.image_button, self.view.table_button,
                    self.view.symbols_button,
                    self.view.math_inline_button, self.view.comment_button,
                    self.view.bold_button, self.view.italic_button]:
            btn._base_visible = is_latex
            btn.set_visible(is_latex)
        self.view.bibtex_box.set_visible(self.document.is_bibtex_document())

        # 非 LaTeX 文档时静态段为空（见 rebuild_static_more_menu），此时
        # 「更多」只剩一个空菜单，不如整颗隐藏。
        self.view.button_more.set_visible(is_latex)

        # latex 专属按钮可见性变化会改变 left_box 总宽度，需重新计算 overflow
        self.view.request_reflow()

    def on_find_button_clicked(self, button=None):
        if button.get_active():
            self.workspace.actions.start_search()
        else:
            self.workspace.actions.stop_search()
