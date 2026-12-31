#!/usr/bin/env python3
# coding: utf-8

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

'''Build Log 面板的宿主选择与 reparent。

每个文档的编辑器卡片（.editor-card）内部各有一个宿主。本模块按演示层
状态与活动文档选择宿主，并把同一个面板搬过去。PDF 预览列不承载构建日志：
日志与正文一起用，位置不应随预览开合而变。
'''

import gi
gi.require_version('Gtk', '4.0')
gi.require_version('Adw', '1')
from gi.repository import GLib

from setzer.app.service_locator import ServiceLocator
from setzer.workspace.build_log.build_log_states import (
    can_show_build_log, compute_sheet_budget, fixed_content_height,
    height_fraction, shows_on_preview_side)


class BuildLogPlacement(object):

    def __init__(self, main_window):
        self.main_window = main_window
        self.panel = None
        self._refresh_id = 0
        self._last_budget = None
        # Share of the host height set by the user; 0 = automatic.
        self._height_fraction = 0
        self._workspace_signals_connected = False

        mw = main_window
        mw.preview_split.connect('notify::show-sidebar', self._schedule_refresh)
        mw.preview_split.connect('notify::collapsed', self._schedule_refresh)
        # 演示层进出会搬动预览面板。
        mw.preview_panel.connect('notify::root', self._schedule_refresh)
        mw.preview_panel.stale_label.connect(
            'notify::label', self._on_stale_text_changed)
        mw.mode_stack.connect(
            'notify::visible-child-name', self._schedule_refresh)
        for prop in ('notify::sheet-height', 'notify::bottom-bar-height',
                     'notify::open', 'notify::reveal-bottom-bar'):
            mw.build_log_preview_host.connect(prop, self._on_preview_host_changed)
        mw.connect('destroy', self._on_destroy)

    def attach_panel(self, panel):
        self.panel = panel
        handle = panel.view.resize_handle
        handle.on_resize = self._on_resize
        handle.on_resize_done = self._save_height
        handle.on_reset = self._on_reset_height
        # 活动文档切换是同步信号：关闭活动文档时，旧 DocumentView 随后会
        # 被销毁，面板必须在那之前从它的宿主上摘下来。
        workspace = ServiceLocator.get_workspace()
        if workspace is not None and not self._workspace_signals_connected:
            workspace.connect('new_inactive_document',
                              self._on_document_inactive)
            workspace.connect('new_active_document', self._on_active_document)
            workspace.settings.connect(
                'settings_changed', self._on_settings_changed)
            self._workspace_signals_connected = True
            self._height_fraction = workspace.settings.get_value(
                'window_state', 'build_log_height_fraction')
        self.refresh()

    def _on_destroy(self, *args):
        if self._refresh_id:
            GLib.Source.remove(self._refresh_id)
            self._refresh_id = 0
        self.panel = None

    # ---- 去抖 ---------------------------------------------------------

    def _schedule_refresh(self, *args):
        if self._refresh_id:
            return
        self._refresh_id = GLib.idle_add(self._do_refresh)

    def _do_refresh(self):
        self._refresh_id = 0
        self.refresh()
        return False

    # ---- 选择与搬家 ---------------------------------------------------

    def _get_host(self, workspace):
        if not can_show_build_log(
                is_documents_mode=(
                    self.main_window.mode_stack.get_visible_child_name()
                    == 'documents'),
                is_presentation=workspace.is_preview_presentation(),
                has_buildable_document=(
                    workspace.get_root_or_active_buildable_document()
                    is not None)):
            return None
        # In the PDF view there is no editor to put the log under.
        if self.main_window.is_pdf_view() or shows_on_preview_side(
                workspace.settings.get_value(
                    'preferences', 'build_log_position'),
                self.main_window.preview_split.get_show_sidebar(),
                workspace.is_preview_popped_out()):
            return self.main_window.build_log_preview_host
        document = workspace.get_active_document()
        view = getattr(document, 'view', None) if document is not None else None
        return getattr(view, 'build_log_host', None)

    def _on_document_inactive(self, workspace, document):
        '''活动文档切走时先摘下面板：旧视图可能在本信号之后被销毁。'''
        panel = self.panel
        if panel is None or panel.host is None:
            return
        view = getattr(document, 'view', None)
        host = getattr(view, 'build_log_host', None)
        if host is not None and panel.host is host:
            panel.prepare_for_reparent()
            panel.unbind_host(host)

    def _on_active_document(self, workspace, document):
        # 同步搬移，避免新文档切换到一半时面板仍留在旧宿主上。
        self.refresh()

    def _on_settings_changed(self, settings, parameter):
        section, item, _value = parameter
        # item is None after a reset or an import of all settings.
        if item == 'build_log_position' or item is None:
            self._schedule_refresh()

    def _on_stale_text_changed(self, *args):
        if self.panel is not None and self.main_window.is_pdf_view():
            self.panel.refresh_strip()

    def _on_preview_host_changed(self, *args):
        self.update_zoom_inset()

    def update_zoom_inset(self):
        '''Keep the zoom buttons and the page number above the log.'''
        host = self.main_window.build_log_preview_host
        panel = self.panel
        inset = 0
        if panel is not None and panel.host is host:
            if host.get_open():
                inset = host.get_sheet_height()
            elif host.get_reveal_bottom_bar():
                inset = host.get_bottom_bar_height()
        self.main_window.preview_panel.set_zoom_controls_bottom_inset(inset)

    def refresh(self):
        '''重新选择宿主；必要时搬动面板并重放当前状态。'''
        panel = self.panel
        if panel is None:
            return
        workspace = ServiceLocator.get_workspace()
        if workspace is None:
            return

        host = self._get_host(workspace)
        if host is None:
            # 欢迎页 / 演示层 / 无 buildable 文档 / 活动视图尚未就绪：
            # 按 hidden 渲染但不改 model 状态，恢复时原样重放。
            if panel.host is not None:
                panel.prepare_for_reparent()
                panel.unbind_host(panel.host)
            self.update_zoom_inset()
            return

        if host is panel.host:
            # 状态落地由 workspace_presenter.apply_build_log_state 负责，
            # 这里只同步高度预算，避免把动画降级成无动画重放。
            self.update_height_budget()
            # 进出 PDF 视图时宿主可能不变，但收起的日志条要跟着出现 / 消失。
            panel.refresh_strip()
            return

        panel.prepare_for_reparent()
        panel.bind_host(host)
        self.update_height_budget()
        self.update_zoom_inset()
        # 搬家后焦点可能仍落在面板子树里；等重排完成再交还编辑器，
        # 不在 set_open 前后直接 grab_focus（会打断展开动画的手感）。
        GLib.idle_add(self._restore_editor_focus_if_needed)

    def _restore_editor_focus_if_needed(self):
        panel = self.panel
        if panel is None:
            return False
        view = panel.view
        root = view.get_root()
        if root is None:
            return False
        focus = root.get_focus()
        if focus is None:
            return False
        if focus is view or view.is_ancestor(focus):
            workspace = ServiceLocator.get_workspace()
            presenter = getattr(workspace, 'presenter', None)
            if presenter is not None:
                presenter.focus_active_document()
        return False

    def update_height_budget(self):
        panel = self.panel
        if panel is None or panel.host is None:
            return
        host_height = panel.host.get_height()
        budget = compute_sheet_budget(host_height)
        if budget != self._last_budget:
            self._last_budget = budget
            panel.set_max_content_height(budget)
        # Before the first allocation the height is unknown, not automatic.
        if host_height > 0:
            panel.set_fixed_content_height(
                fixed_content_height(self._height_fraction, host_height))

    # ---- height set by the user ---------------------------------------

    def _on_resize(self, height):
        panel = self.panel
        if panel is None or panel.host is None:
            return
        fraction = height_fraction(height, panel.host.get_height())
        if fraction is not None:
            self._height_fraction = fraction
            self.update_height_budget()

    def _on_reset_height(self):
        self._height_fraction = 0
        self.update_height_budget()
        self._save_height()

    def _save_height(self):
        workspace = ServiceLocator.get_workspace()
        if workspace is not None:
            workspace.settings.set_value(
                'window_state', 'build_log_height_fraction',
                self._height_fraction)
