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

'''Build Log 底部面板的装配层。

持有视图 + presenter + controller，并把 workspace 的三态
（hidden / peek / expanded）落到当前 AdwBottomSheet 宿主上。
宿主由预览面板 / 帮助面板 / 每个文档的编辑器卡片提供，BuildLogPlacement 负责选择。
'''

from gi.repository import GLib

from setzer.helpers.build_status_text import is_clean_build
from setzer.helpers import animation_prefs
import setzer.workspace.build_log.build_log_panel_viewgtk as view_module
import setzer.workspace.build_log.build_log_presenter as presenter_module
import setzer.workspace.build_log.build_log_controller as controller_module


def configure_host(host):
    '''所有构建日志 AdwBottomSheet 宿主的统一配置。

    非模态：不显示遮罩、不抢焦点、编辑器保持可输入。不显示库自带的
    拖拽手柄（顶部小横条），标题栏不再为它预留 36px；收起/关闭走
    面板按钮与 Esc。can_close 必须为 True，否则展开态滑动收起会被
    直接拒绝（prepare_cb）。
    '''
    host.set_modal(False)
    host.set_can_open(True)
    host.set_can_close(True)
    host.set_show_drag_handle(False)
    host.set_full_width(True)


class BuildLogPanel(object):

    # A little longer than the animation of .build-log-flash.
    FLASH_TIME = 1000

    def __init__(self, main_window):
        self.main_window = main_window
        self.view = view_module.BuildLogPanelView(main_window)
        self.presenter = None
        self.controller = None
        self.build_log = None

        self.host = None
        self._syncing = False
        self._flash_timeout_id = None
        # The problems the user closed the strip for, see _shown_state().
        self._dismissed_problems = None
        self._dismissed_build = None
        # 宿主 → (notify::open, close-attempt) 的 handler id。程序化切换
        # 宿主/状态期间，忽略这两个信号。
        self._host_handler_ids = {}

        self.view.bottom_bar.on_expand = self.on_bar_expand
        self.view.bottom_bar.on_close = self.on_bar_close
        self.view.bottom_bar.on_go_to_error = self.on_go_to_error
        self.view.collapse_button.connect('clicked', self.on_collapse_clicked)
        self.view.close_button.connect('clicked', self.on_close_clicked)

    def wire(self, build_log):
        self.build_log = build_log
        self.presenter = presenter_module.BuildLogPanelPresenter(
            build_log, self.view)
        self.controller = controller_module.BuildLogPanelController(
            build_log, self.view)
        self.controller.presenter = self.presenter
        # After the presenter, which updates the text first.
        build_log.connect('build_log_finished_adding', self.on_build_finished)

    # ---- 宿主绑定 -----------------------------------------------------

    def bind_host(self, host):
        '''把面板挂到新的 AdwBottomSheet 宿主上。'''
        if host is self.host:
            return
        if self.host is not None:
            self.unbind_host(self.host)
        configure_host(host)
        self.host = host
        host.set_sheet(self.view)
        host.set_bottom_bar(self.view.bottom_bar)
        if host not in self._host_handler_ids:
            open_id = host.connect('notify::open', self.on_host_open_notify)
            close_id = host.connect('close-attempt', self.on_host_close_attempt)
            self._host_handler_ids[host] = (open_id, close_id)
        self.apply_state(self._current_state(), animate=False)

    def unbind_host(self, host):
        '''把面板从宿主上摘下（保持面板内部状态）。'''
        self._syncing = True
        try:
            host.set_open(False)
            host.set_reveal_bottom_bar(False)
            host.set_sheet(None)
            host.set_bottom_bar(None)
        finally:
            self._syncing = False
        if self.host is host:
            self.host = None
        # 文档关闭时宿主随视图销毁：断开并释放引用，避免每关一个文档
        # 泄漏一个 GObject wrapper；重新挂载会重新连接。
        handler_ids = self._host_handler_ids.pop(host, None)
        if handler_ids is not None:
            for handler_id in handler_ids:
                host.disconnect(handler_id)

    def _current_state(self):
        if self.build_log is None:
            return 'hidden'
        return self.build_log.get_state()

    # ---- 三态落地 -----------------------------------------------------

    def _get_problems(self):
        '''The document and its numbers of errors and warnings, or None.'''
        document = self.build_log.document if self.build_log is not None else None
        build_system = getattr(document, 'build_system', None)
        if (build_system is None
                or not getattr(build_system, 'document_has_been_built', False)):
            return None
        errors = build_system.get_error_count()
        warnings = build_system.get_warning_count()
        if is_clean_build(errors, warnings):
            return None
        return document, errors, warnings

    def _shown_state(self, state):
        '''A closed log leaves its strip after a bad build.

        It is the only place that shows the errors and warnings. The state of
        the log itself does not change. Once closed, the strip stays away
        until a build gives other numbers, or until the next build that the
        user starts fails. Builds while typing do not bring it back.
        '''
        if state != 'hidden':
            return state
        problems = self._get_problems()
        dismissed = self._dismissed_problems
        if dismissed is not None and (
                self.build_log.document is dismissed[0]) and (
                problems != dismissed or self._has_failed_again(problems)):
            dismissed = self._dismissed_problems = self._dismissed_build = None
        if problems is None or problems == dismissed:
            return state
        return 'peek'

    def _has_failed_again(self, problems):
        document, errors = problems[:2]
        build_system = document.build_system
        return (errors > 0 and not build_system.is_auto_build
                and build_system.build_log_data is not self._dismissed_build)

    def is_strip_shown(self):
        return self.host is not None and self.host.get_reveal_bottom_bar()

    def refresh_strip(self):
        '''The build result changed.'''
        if self._current_state() == 'hidden':
            self.apply_state('hidden')
        else:
            self.update_status_summary()

    def on_build_finished(self, build_log, has_been_built):
        self.refresh_strip()

    def apply_state(self, state, animate=True):
        host = self.host
        if host is None:
            return
        # peek 摘要条在恢复/切换后也要有正确的计数文本。
        self.update_status_summary()
        shown_state = self._shown_state(state)
        skip_animation = (not animate) or animation_prefs.is_reduced()
        self._syncing = True
        try:
            if skip_animation:
                with animation_prefs.no_transition():
                    self._apply_to_host(host, shown_state)
            else:
                self._apply_to_host(host, shown_state)
        finally:
            self._syncing = False
        if state == 'expanded':
            self.ensure_populated()

    def _apply_to_host(self, host, state):
        if state == 'hidden':
            host.set_open(False)
            host.set_reveal_bottom_bar(False)
        elif state == 'peek':
            host.set_open(False)
            host.set_reveal_bottom_bar(True)
        else:
            host.set_reveal_bottom_bar(True)
            host.set_open(True)

    def flash(self):
        '''Light the panel up in the error colour once.'''
        if animation_prefs.is_reduced():
            return
        self._end_flash()
        for widget in (self.view.flash_layer, self.view.bottom_bar):
            widget.add_css_class('build-log-flash')
        self._flash_timeout_id = GLib.timeout_add(
            self.FLASH_TIME, self._on_flash_done)

    def _on_flash_done(self):
        self._flash_timeout_id = None
        self._end_flash()
        return False

    def _end_flash(self):
        if self._flash_timeout_id is not None:
            GLib.source_remove(self._flash_timeout_id)
            self._flash_timeout_id = None
        for widget in (self.view.flash_layer, self.view.bottom_bar):
            widget.remove_css_class('build-log-flash')

    def ensure_populated(self):
        '''展开时补一次内容重建（hidden/peek 期间 populate 只置 dirty）。'''
        if self.presenter is None:
            return
        if getattr(self.presenter, '_dirty', False):
            self.presenter._update_filter_dropdowns()
        self.presenter.populate()

    def update_status_summary(self):
        if self.presenter is not None:
            self.presenter._update_status_summary()

    def set_max_content_height(self, height):
        self.view.set_max_content_height(height)

    def set_fixed_content_height(self, height):
        self.view.set_fixed_content_height(height)

    def prepare_for_reparent(self):
        self.view.prepare_for_reparent()

    # ---- 用户交互 -----------------------------------------------------

    def _request(self, state, origin='user'):
        if self.build_log is not None:
            self.build_log.request_state(state, origin=origin)

    def on_bar_expand(self):
        self._request('expanded')

    def _close(self):
        problems = self._dismissed_problems = self._get_problems()
        # Every build makes a new one.
        self._dismissed_build = (None if problems is None else
                                 problems[0].build_system.build_log_data)
        if self._current_state() == 'hidden':
            # Only the strip was there, so there is no change of state.
            self.apply_state('hidden')
        else:
            self._request('hidden')

    def on_go_to_error(self):
        self.controller.go_to_first_error()

    def on_bar_close(self):
        self._close()

    def on_collapse_clicked(self, button):
        self._request('peek')

    def on_close_clicked(self, button):
        self._close()

    def on_host_open_notify(self, host, gparam):
        '''宿主 open 变化（用户点摘要条 / 拖拽 / 内建 Esc）。'''
        if host is not self.host or self._syncing:
            return
        if host.get_open():
            self._request('expanded')
        else:
            self._request('peek')

    def on_host_close_attempt(self, host):
        '''已收起（peek）时用户再次关闭。'''
        if host is not self.host or self._syncing:
            return
        self._close()
