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
gi.require_version('Adw', '1')
from gi.repository import Gtk, Gio, GLib, Adw

from setzer.widgets.search_entry.search_entry import SearchEntry
from setzer.helpers import a11y
from setzer.helpers import animation_prefs
from setzer.workspace.sidebar.sidebar_viewgtk import build_panel_switch_group
from setzer.workspace.sidebar.sidebar_viewgtk import (
    add_view_menu, build_drag_area, build_tab_row, build_title_row)


# 子视图，顺序即标题菜单里的顺序与 Alt+Up/Down 的循环顺序。
SUBVIEWS = ('structure', 'bookmarks', 'labels', 'bibliography', 'todos')


def subview_title(name):
    return {
        'structure': _('Outline'),
        'bookmarks': _('Bookmarks'),
        'labels': _('Labels'),
        'bibliography': _('Bibliography'),
        'todos': _('To-Dos'),
    }[name]


class DocumentStructurePage(Gtk.Box):

    def __init__(self):
        Gtk.Box.__init__(self)
        self.set_orientation(Gtk.Orientation.VERTICAL)
        # sections/section_widgets：name → 子视图页容器。
        self.sections = dict()
        self.section_widgets = dict()
        self._filter_idle_id = None
        self.add_buttons()

        # 五页子视图 stack（content 态的实体）。
        self.view_stack = Gtk.Stack()
        self.view_stack.set_vexpand(True)
        animation_prefs.set_transition(
            self.view_stack, Gtk.StackTransitionType.CROSSFADE, 150)

        self.no_document_status = Adw.StatusPage()
        self.no_document_status.add_css_class('compact')
        self.no_document_status.add_css_class('sidebar-empty-state')
        self.no_document_status.set_icon_name('document-open-symbolic')
        self.no_document_status.set_title(_('No Document'))
        self.no_document_status.set_description(_('Open a document to see its structure'))
        self.no_document_status.set_vexpand(True)
        self.no_document_status.set_valign(Gtk.Align.CENTER)

        self.content_stack = Gtk.Stack()
        self.content_stack.set_vexpand(True)
        animation_prefs.set_transition(
            self.content_stack, Gtk.StackTransitionType.CROSSFADE, 150)
        self.content_stack.add_named(self.view_stack, 'content')
        self.content_stack.add_named(self.no_document_status, 'no-document')

        self.append(self.content_stack)

        self.search_button.connect('toggled', self.on_search_button_toggled)
        self.search_entry.connect('stop-search', self.on_search_stopped)
        self.search_entry.connect('changed', self.on_search_changed)

        self.view_stack.connect('notify::visible-child', self._on_view_changed)

        # widget 销毁时取消待执行的过滤去抖。
        self.connect('destroy', self._on_destroy)

    def _on_destroy(self, widget=None):
        if self._filter_idle_id is not None:
            try:
                GLib.source_remove(self._filter_idle_id)
            except (ValueError, RuntimeError):
                pass
            self._filter_idle_id = None

    def add_section(self, name, title, widget):
        '''登记子视图页。title 参数保留（原 PreferencesGroup 标题），分组
        标题已由 Adw.SidebarSection / 各页内部承担，此处不再渲染。

        structure 原依赖 PreferencesPage 的整页滚动，拆页后补一个
        ScrolledWindow；Adw.Sidebar 子页自带滚动视口，直接入栈。
        '''
        if name == 'structure':
            container = self._wrap_tree_view(widget)
        else:
            container = widget
        self.view_stack.add_named(container, name)
        self.sections[name] = container
        self.section_widgets[name] = widget
        if hasattr(widget, 'filter_menu'):
            widget.on_filter_changed = self._sync_title
        self._on_view_changed()
        return container

    def _wrap_tree_view(self, widget):
        '''树页容器：滚动列表 + 搜索无命中页（树不走 Adw.Sidebar 的
        placeholder 机制，filter_rows 后无命中时在页内切换）。'''
        scrolled = Gtk.ScrolledWindow()
        scrolled.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scrolled.set_child(widget)

        no_results = Adw.StatusPage()
        no_results.add_css_class('compact')
        no_results.add_css_class('sidebar-empty-state')
        no_results.set_icon_name('action-unavailable-symbolic')
        no_results.set_title(_('No Results'))

        stack = Gtk.Stack()
        animation_prefs.set_transition(
            stack, Gtk.StackTransitionType.CROSSFADE, 150)
        stack.add_named(scrolled, 'list')
        stack.add_named(no_results, 'no-results')
        self._tree_stack = stack
        return stack

    def show_no_document(self):
        self.content_stack.set_visible_child_name('no-document')

    def show_content(self):
        self.content_stack.set_visible_child_name('content')

    def add_buttons(self):
        # 第一行：左上搜索开关，居中是页名与当前子视图名。
        self.search_button = Gtk.ToggleButton()
        self.search_button.set_icon_name('edit-find-symbolic')
        self.search_button.set_can_focus(True)
        self.search_button.add_css_class('flat')
        self.search_button.set_tooltip_text(_('Search Document Structure'))
        self.search_button.update_property(
            [Gtk.AccessibleProperty.LABEL], [_('Search Document Structure')])
        self.toolbar = build_title_row('document_structure', self.search_button)

        # 第二行，面板切换：Adw.ToggleGroup 图标档（当前档高亮），取代原来「单按钮、
        # 图标显示目标面板」的写法；同步由 Sidebar.set_visible_child_name() 统一做。
        self.switch_group = build_panel_switch_group()
        self.tab_toolbar = build_tab_row(self.switch_group)

        # 标题是打开子视图菜单的按钮；右侧的筛选按钮只在当前视图有筛选或
        # 排序时出现。这样每页标题下只有一行档位。
        menu = Gio.Menu()
        for name in SUBVIEWS:
            menu.append(subview_title(name), 'document-page.view::' + name)
        self.view_action = Gio.SimpleAction.new_stateful(
            'view', GLib.VariantType.new('s'), GLib.Variant.new_string(SUBVIEWS[0]))
        self.view_action.connect(
            'activate', lambda action, name: self.show_view(name.get_string()))
        actions = Gio.SimpleActionGroup()
        actions.add_action(self.view_action)
        self.insert_action_group('document-page', actions)
        self.view_button = add_view_menu(self.toolbar, menu, _('Change View'))

        self.filter_button = Gtk.MenuButton(icon_name='filter-symbolic')
        self.filter_button.add_css_class('flat')
        self.filter_button.set_tooltip_text(_('Filter and Sort'))
        a11y.label_widget(self.filter_button, _('Filter and Sort'))
        self.filter_button.set_visible(False)
        self.toolbar.end_box.append(self.filter_button)
        self._sync_title()

        self.search_revealer = Gtk.Revealer()
        animation_prefs.set_transition(
            self.search_revealer, Gtk.RevealerTransitionType.SLIDE_DOWN, 250)
        self.search_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        self.search_box.add_css_class('sidebar-search-bar')

        self.search_entry = SearchEntry()
        self.search_entry.set_hexpand(True)
        self.search_box.append(self.search_entry)

        self.search_revealer.set_child(self.search_box)

        # 工具栏包进 Gtk.WindowHandle：侧栏顶部不是窗口标题栏，否则整条
        # 工具栏不可拖动窗口（issue #15）。WindowHandle 提供与标题栏一致的
        # 空白处拖动 / 双击最大化行为，按钮等子控件仍照常接收点击。
        self.toolbar_handle = Gtk.WindowHandle()
        self.toolbar_handle.set_child(self.toolbar)

        self.append(self.toolbar_handle)
        self.append(build_drag_area(self.tab_toolbar))
        self.append(self.search_revealer)

    # ---------- 子视图切换 ----------

    def get_view(self):
        # Nothing is in the stack while the page is being built.
        stack = getattr(self, 'view_stack', None)
        return stack and stack.get_visible_child_name() or SUBVIEWS[0]

    def show_view(self, name):
        self.view_stack.set_visible_child_name(name)

    def _on_view_changed(self, stack=None, pspec=None):
        name = self.get_view()
        self.view_action.set_state(GLib.Variant.new_string(name))
        widget = self.section_widgets.get(name)
        menu = getattr(widget, 'filter_menu', None)
        self.filter_button.set_menu_model(menu)
        self.filter_button.insert_action_group(
            'filter', widget.filter_actions if menu is not None else None)
        self.filter_button.set_visible(menu is not None)
        self._sync_title()

    def _sync_title(self):
        name = self.get_view()
        # What is left out must be visible without opening the menu.
        text = getattr(self.section_widgets.get(name), 'filter_text', '')
        self.toolbar.title.set_subtitle(
            ' · '.join(filter(None, (subview_title(name), text))))

    def scroll_next_section(self):
        '''Alt+Down 快捷键：原为长页内跨分区滚动，切换式重构后对象消失，
        重绑为下一个子视图档位（循环）。方法名保留以兼容 shortcut_accels.py
        与 symbols_page 的同名鸭子接口。'''
        self._cycle_subview(1)

    def scroll_prev_section(self):
        '''Alt+Up 快捷键，见 scroll_next_section 注释。'''
        self._cycle_subview(-1)

    def _cycle_subview(self, direction):
        index = SUBVIEWS.index(self.get_view())
        self.show_view(SUBVIEWS[(index + direction) % len(SUBVIEWS)])

    # ---------- 搜索过滤 ----------

    def on_search_button_toggled(self, button):
        if button.get_active():
            self.search_entry.set_text('')
            self.search_revealer.set_reveal_child(True)
            self.search_entry.grab_focus()
            self.filter_sections('')
        else:
            self.search_entry.set_text('')
            self.search_revealer.set_reveal_child(False)

    def on_search_stopped(self, entry):
        self.search_button.set_active(False)

    def on_search_changed(self, entry):
        # 去抖：取消上一次待执行的过滤，150ms 停顿后合并为一次 filter_sections。
        if self._filter_idle_id is not None:
            GLib.source_remove(self._filter_idle_id)
        self._filter_idle_id = GLib.timeout_add(150, self._do_filter_sections)
        return True

    def _do_filter_sections(self):
        self._filter_idle_id = None
        self.filter_sections(self.search_entry.get_text())
        return False

    def filter_sections(self, query):
        '''把搜索词下发到全部子视图。

        三个 Adw.Sidebar 子视图走内建 GtkFilter（filter_items 内部同步改写
        placeholder 文案：有搜索词 → No Results）；树页走 filter_rows 并按
        命中与否在页内 list/no-results 两态间切换。搜索全局生效：切换子视图
        可查看各页各自的命中情况，无需页级 no-results 态（已删）。
        '''
        any_tree_visible = self.section_widgets['structure'].filter_rows(query)
        self._tree_stack.set_visible_child_name(
            'no-results' if (query and not any_tree_visible) else 'list')
        for name in ('labels', 'bibliography', 'todos', 'bookmarks'):
            widget = self.section_widgets.get(name)
            if widget is not None and hasattr(widget, 'filter_items'):
                widget.filter_items(query)
