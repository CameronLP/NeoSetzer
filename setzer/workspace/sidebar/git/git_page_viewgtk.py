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

"""侧栏 Git 页视图：工具栏（Git 内档位 + 面板切换器）+ 内容。

Git 从 Document Structure 页的一个分区升级为独立面板页。内容直接复用
GitSectionView（repository / init / no-document / unavailable 四态）。

第二行是 Git 页内部的 Changes/Commits 文字档位（Adw.ToggleGroup，驱动
GitSectionView.set_repo_view）——与 VSCode Source Control 的差异点：两块
内容不同屏展现，一次只看一个。第一行右侧仍是与其他页互为镜像的面板切换器。

内容不用 Adw.PreferencesPage + PreferencesGroup 包裹：那条链路上 expand
标记不会传给分组内容，页内剩余高度到不了 GitSectionView，空状态只会顶在
页面顶端无法垂直居中（实测）。改用普通 vexpand Box 直接装，手动补 12px
水平边距对齐其他页（其他页的这 12px 来自 PreferencesPage clamp box 的
margin，见 style_gtk.css 对 .ai-page 的注释）。
"""

import builtins


def _(s):
    '''翻译函数。运行时委托 builtins._（由 setzer.in 注入 trans.gettext），
    未注入时回退到原字符串——便于开发/测试。'''
    fn = getattr(builtins, '_', None)
    return s if fn is None else fn(s)


import gi
gi.require_version('Gtk', '4.0')
gi.require_version('Adw', '1')
from gi.repository import Gtk, Adw
from setzer.helpers import animation_prefs
from setzer.app.ui_zoom import UIZoomManager

from setzer.workspace.sidebar.sidebar_viewgtk import build_panel_switch_group
from setzer.workspace.sidebar.sidebar_viewgtk import name_panel_tabs

class GitPageView(Gtk.Box):

    def __init__(self, content):
        Gtk.Box.__init__(self)
        self.set_orientation(Gtk.Orientation.VERTICAL)
        self.content = content

        # ---- 顶部工具栏（与其他侧栏页同款 .sidebar-toolbar）----
        self.toolbar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=UIZoomManager.scale_px(6))
        self.toolbar.add_css_class('sidebar-toolbar')
        self.toolbar.set_valign(Gtk.Align.START)

        # 右：与其他页互为镜像的面板切换器（sidebar_viewgtk 统一同步）。
        self.switch_group = build_panel_switch_group()
        self.switch_group.set_halign(Gtk.Align.END)
        self.switch_group.set_hexpand(True)
        self.toolbar.append(name_panel_tabs(self.switch_group))

        # 工具栏包进 Gtk.WindowHandle：侧栏顶部不是窗口标题栏，否则整条
        # 工具栏不可拖动窗口（issue #15）。空白处可拖动 / 双击最大化，
        # 按钮等子控件仍照常接收点击。
        self.toolbar_handle = Gtk.WindowHandle()
        self.toolbar_handle.set_child(self.toolbar)
        self.append(self.toolbar_handle)

        # Second row: Changes / Commits by name, like the views of the
        # Document page. Only a repository has them.
        self.view_toggle = Adw.ToggleGroup()
        self.view_toggle.set_homogeneous(True)
        self.view_toggle.set_hexpand(True)
        self.view_toggle.add(Adw.Toggle(name='changes', label=_('Changes')))
        self.view_toggle.add(Adw.Toggle(name='commits', label=_('Commits')))
        self.view_toggle.set_active_name('changes')
        self.view_toggle.connect('notify::active', self.on_view_toggle)
        self.subview_toolbar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        self.subview_toolbar.add_css_class('sidebar-toolbar')
        self.subview_toolbar.add_css_class('subview-row')
        self.subview_toolbar.append(self.view_toggle)
        self.subview_toolbar_handle = Gtk.WindowHandle()
        self.subview_toolbar_handle.set_child(self.subview_toolbar)
        self.append(self.subview_toolbar_handle)
        content.content_stack.connect(
            'notify::visible-child-name', self._sync_view_toggle_visibility)
        self._sync_view_toggle_visibility()

        # Search in the commits, in the corner and below the toolbar like the
        # search of the other pages.
        self.search_button = Gtk.ToggleButton()
        self.search_button.set_icon_name('edit-find-symbolic')
        self.search_button.add_css_class('flat')
        self.search_button.set_tooltip_text(_('Search Commits'))
        self.search_button.update_property(
            [Gtk.AccessibleProperty.LABEL], [_('Search Commits')])
        self.toolbar.prepend(self.search_button)
        search_box = Gtk.Box()
        search_box.add_css_class('sidebar-search-bar')
        search_box.append(content.history_search)
        self.search_revealer = Gtk.Revealer()
        animation_prefs.set_transition(
            self.search_revealer, Gtk.RevealerTransitionType.SLIDE_DOWN, 250)
        self.search_revealer.set_child(search_box)
        self.append(self.search_revealer)
        self.search_button.connect('toggled', self.on_search_button_toggled)
        content.history_search.connect('stop-search', self.on_search_stopped)
        content.content_stack.connect(
            'notify::visible-child-name', self._sync_search_visibility)
        self._sync_search_visibility()

        # ---- 内容：GitSectionView（vexpand 链路见模块 docstring）----
        content_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        content_box.set_vexpand(True)
        # 横向 margin 归零：10px 边缘线改由页面内部承担——列表卡片的边距必须
        # 落在滚动视口内（ListBox margin，见 .git-card-list），其它控件由
        # .git-section-box > * 补同样的边距。加在这里（scroller 外）无效，
        # 视口会把卡片的 box-shadow 裁掉。
        # 底部 12px：列表滚到底时，卡片下沿到窗口底不贴边（先例：统计页）。
        content_box.set_margin_bottom(UIZoomManager.scale_px(12))
        content_box.append(content)
        self.append(content_box)

    def on_view_toggle(self, group, pspec=None):
        name = group.get_active_name()
        if name is not None:
            self.content.set_repo_view(name)
        if name != 'commits':
            self.search_button.set_active(False)

    def on_search_button_toggled(self, button):
        active = button.get_active()
        self.content.history_search.set_text('')
        self.search_revealer.set_reveal_child(active)
        if active:
            self.view_toggle.set_active_name('commits')
            self.content.history_search.grab_focus()

    def on_search_stopped(self, entry):
        self.search_button.set_active(False)

    def _sync_search_visibility(self, stack=None, pspec=None):
        has_repository = (
            self.content.content_stack.get_visible_child_name() == 'repository')
        self.search_button.set_visible(has_repository)
        if not has_repository:
            self.search_button.set_active(False)

    def _sync_view_toggle_visibility(self, stack=None, pspec=None):
        self.subview_toolbar_handle.set_visible(
            self.content.content_stack.get_visible_child_name() == 'repository')
