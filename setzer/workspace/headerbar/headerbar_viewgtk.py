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
from gi.repository import Gtk, Adw, GLib

from setzer.app.ui_zoom import UIZoomManager
from setzer.helpers import a11y, animation_prefs
from setzer.helpers.ellipsize import ellipsize_window_title
from setzer.keyboard_shortcuts import shortcut_tooltips
from setzer.popovers.popover_manager import PopoverManager

# HeaderBar / .sidebar-toolbar 的内容高度预算；上下各 6px 后总高 46px。
TOOLBAR_CONTENT_HEIGHT = 34
HEADERBAR_FALLBACK_HEIGHT = 46


def title_needs_compact_mode(required_height, content_height=TOOLBAR_CONTENT_HEIGHT):
    '''双行标题是否已超过工具栏内容预算。

    只比较自然高度与最小高度中的较大者：字体或图标变大时不能把控件压到
    其 minimum size 以下。刚好 34px 时仍保留目录副标题。
    '''
    return required_height > content_height


class HeaderBar(object):
    '''组合持有 Adw.HeaderBar（Adw.HeaderBar 是 final 类型，不能被子类化）。

    所有子控件作为本 wrapper 的普通属性暴露，外部属性访问（view_switch /
    center_button / menu_button 等）零改动；唯一需要 .widget 前缀的是把
    headerbar 本身加进容器的调用（见 workspace_viewgtk add_top_bar）。
    '''

    def __init__(self):
        self.widget = Adw.HeaderBar()
        # 主窗口标题栏专用钩子：style_gtk.css 用它把上下内边距统一成 6px
        # （总高 46px），避免 libadwaita 默认的 7px 底距破坏全应用 6px 节奏。
        # 加类而非改全局 headerbar，对话框/弹窗标题栏保持 libadwaita 默认。
        self.widget.add_css_class('setzer-headerbar')

        # build button wrapper (contains Build / stop / clean / timer)
        # 主要操作放在标题栏起始侧，紧跟侧栏开关（GNOME HIG, Header Bars）；
        # 右侧只留视图切换与主菜单。
        self.build_wrapper = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        self.build_wrapper.add_css_class('header-build-group')
        # Not one group with the sidebar button: a wider gap between them.
        self.build_wrapper.set_margin_start(UIZoomManager.scale_px(6))

        # sidebar toggles — 合并为单一按钮控制侧栏显隐
        self.sidebar_toggle = Gtk.ToggleButton()
        self.sidebar_toggle.set_child(Gtk.Image(icon_name='sidebar-show-symbolic'))
        # tooltip 中的快捷键随设置动态渲染（F9 为 GNOME 约定的左侧栏开关）
        shortcut_tooltips.set_tooltip(self.sidebar_toggle, _('Toggle Sidebar'), 'sidebar_left')
        self.sidebar_toggle.update_property(
            [Gtk.AccessibleProperty.LABEL],
            [_('Toggle Sidebar')])

        self.widget.pack_start(self.sidebar_toggle)
        self.widget.pack_start(self.build_wrapper)

        # 打开与新建文档都不占用顶栏：统一收进汉堡菜单（见
        # HamburgerMenu.build_static_items），打开另有 Ctrl+O 与文档切换器。

        # AI 按钮：两态，由 presenter 按批注条数切换图标与提示——无批注时裸启动
        # AI Fix 配置的 Agent CLI（不预填 prompt，用户自行输入，工作目录 = 活动
        # LaTeX 文档所在目录），有批注时把所有已打开文档的批注发给 Agent。
        # 只在内嵌终端不可用时显示：否则侧栏 AI 页已有同样的入口。初始隐藏。
        # 图标句柄单独存一份：presenter 换的是 paintable，不重建 child。
        self.agent_terminal_button = Gtk.Button()
        self.agent_terminal_icon = Gtk.Image(icon_name='ai-slop-symbolic')
        self.agent_terminal_button.set_child(self.agent_terminal_icon)
        self.agent_terminal_button.set_tooltip_text(_('Open AI Agent in Terminal'))
        self.agent_terminal_button.update_property(
            [Gtk.AccessibleProperty.LABEL], [_('Open AI Agent in Terminal')])
        self.agent_terminal_button.add_css_class('flat')
        self.agent_terminal_button.set_visible(False)
        # AI 按钮：左侧组最右位（pack_start 按调用顺序从左到右排列）。
        self.widget.pack_start(self.agent_terminal_button)

        # TeXWerk 实时协作入口：默认隐藏（主入口在汉堡菜单），开启
        # show_collab_share_button 且有已保存活动文档时显示（CollabHeaderController 控制）。
        self.share_button = Gtk.Button()
        self.share_button.set_icon_name('connected-dots-symbolic')
        self.share_button.set_tooltip_text(_('Share Project for Live Collaboration'))
        self.share_button.update_property(
            [Gtk.AccessibleProperty.LABEL], [_('Share Project for Live Collaboration')])
        self.share_button.add_css_class('flat')
        self.share_button.set_visible(False)
        self.widget.pack_start(self.share_button)

        # workspace menu (standard Libadwaita main menu via Gio.Menu)
        self.hamburger = PopoverManager.create_popover('hamburger_menu')
        self.menu_button = self.hamburger.get_menu_button()

        # 工作区视图：编辑器 / 分栏 / 只看 PDF。窄窗放不下分栏，那一档
        # 整个移除（见 set_split_available）。交换两列在主菜单的 View 里。
        self.view_switch = Adw.ToggleGroup()
        self.view_switch.set_valign(Gtk.Align.CENTER)
        self._split_available = None
        self.view_names_shown = False
        # 程序化同步时压掉 notify::active-name 的回写。
        self.syncing_view_switch = False
        self.set_split_available(True)

        # pack_end 后入先出，右侧组从左到右：视图切换 → menu。
        # 构建日志没有标题栏按钮：入口是底部日志抽屉的摘要条。
        # 极窄窗口里主菜单移到侧栏（见 MainWindow._update_main_menu_place），
        # 空盒在标题栏里保住它的位置。
        self.menu_slot = Gtk.Box()
        self.menu_slot.append(self.menu_button)
        self.widget.pack_end(self.menu_slot)
        self.widget.pack_end(self.view_switch)

        # title / open documents popover
        self.open_docs_popover = PopoverManager.get_popover('document_switcher')

        # Adw.WindowTitle provides the title + subtitle (document name / folder)
        self.document_title = Adw.WindowTitle()
        self.document_title.set_title('')
        self.document_title.set_subtitle('')
        # 标题是文件名、副标题是目录路径：都保留头尾（中间省略），完整内容见 tooltip。
        ellipsize_window_title(self.document_title)

        # 文件名右侧的下箭头，暗示该按钮可点击（展开已打开文档列表）
        self.center_down_arrow = Gtk.Image(icon_name='pan-down-symbolic')
        self.center_down_arrow.add_css_class('dimmed')
        self.center_box = Gtk.Box(spacing=UIZoomManager.scale_px(6))
        self.center_box.append(self.document_title)
        self.center_box.append(self.center_down_arrow)

        self.center_button = Gtk.Button()
        self.center_button.add_css_class('header-document-title')
        shortcut_tooltips.set_tooltip(self.center_button, _('Show Open Documents'), 'show_open_docs')
        self.center_button.set_halign(Gtk.Align.CENTER)
        self.center_button.set_child(self.center_box)
        self.center_button.add_css_class('flat')
        self.center_button.connect('clicked', self._on_center_button_clicked)

        # 不依赖 Adw.HeaderBar 内部 .start/.end 盒名称：这些都是本应用自己
        # pack 进去的按钮，统一打标后由 CSS 清除重复的上下 padding。动态
        # 创建的 build/clean 按钮由 .header-build-group 后代选择器覆盖。
        for toolbar_button in (
                self.sidebar_toggle,
                self.agent_terminal_button,
                self.center_button):
            toolbar_button.add_css_class('headerbar-toolbar-button')
        self.menu_button.add_css_class('headerbar-menu-button')
        # Like in a header bar, also when it is in the sidebar.
        self.menu_button.add_css_class('flat')

        # 完整标题/目录与当前可见副标题分开保存：空间不足时只暂时隐藏
        # subtitle，不能把 presenter 写入的目录路径真正丢掉。
        self._document_title_text = ''
        self._document_subtitle_text = ''
        self._document_title_compact = False
        self._path_hidden = False
        self._title_relayout_id = None
        self._title_settings = None
        self._title_settings_handler_ids = []
        self._title_scale_handler_id = None

        self.center_title_welcome = Adw.WindowTitle()
        self.center_title_welcome.set_title(_('Welcome to NeoSetzer'))

        self.center_widget = Gtk.Stack()
        self.center_widget.set_valign(Gtk.Align.FILL)
        self.center_widget.add_named(self.center_button, 'button')
        self.center_widget.add_named(self.center_title_welcome, 'welcome')
        # welcome↔document 模式切换时加 CROSSFADE 过渡（200ms 与 libadwaita
        # 默认动画时长一致）。与 Sidebar 的过渡行为对称，避免标题中心区域
        # 在打开/关闭文档时硬切。
        animation_prefs.set_transition(
            self.center_widget, Gtk.StackTransitionType.CROSSFADE, 200)

        self.widget.set_title_widget(self.center_widget)

        self._install_title_metrics_listeners()
        self.center_button.connect('destroy', self._on_title_button_destroy)

    def set_split_available(self, available):
        '''A narrow window has no room for the editor and the PDF together.'''
        if available == self._split_available:
            return
        self._split_available = available
        self._build_view_switch()

    def set_view_names_shown(self, shown):
        '''Names beside the icons, if the window is wide enough for them.'''
        if shown == self.view_names_shown:
            return
        self.view_names_shown = shown
        self._build_view_switch()

    def _build_view_switch(self):
        # Adw.Toggle has no visible property and add() only appends, so the
        # group is built again.
        self.syncing_view_switch = True
        try:
            active = self.view_switch.get_active_name()
            self.view_switch.remove_all()
            # Icons are all the same width, names are not.
            self.view_switch.set_homogeneous(not self.view_names_shown)
            for name, icon_name, label, tooltip in (
                    ('editor', 'view-editor-symbolic', _('Editor'), _('Editor')),
                    ('split', 'view-split-symbolic', _('Split'), _('Editor and PDF')),
                    ('pdf', 'view-pdf-symbolic', _('PDF'), _('PDF'))):
                if name == 'split' and not self._split_available:
                    continue
                toggle = Adw.Toggle(name=name, tooltip=tooltip)
                if self.view_names_shown:
                    toggle.set_child(Adw.ButtonContent(
                        icon_name=icon_name, label=label))
                else:
                    toggle.set_icon_name(icon_name)
                self.view_switch.add(toggle)
            a11y.label_toggle_group(self.view_switch)
            if active == 'split' and not self._split_available:
                active = 'editor'
            self.view_switch.set_active_name(active or 'editor')
        finally:
            self.syncing_view_switch = False

    def set_work_area_view(self, view):
        '''Show the current view, without asking for a change.'''
        self.syncing_view_switch = True
        try:
            self.view_switch.set_active_name(view)
        finally:
            self.syncing_view_switch = False

    def set_document_title(self, title, subtitle):
        '''更新完整文档标题；副标题是否可见由垂直空间决定。'''
        self._document_title_text = title or ''
        self._document_subtitle_text = subtitle or ''
        if not self._document_subtitle_text:
            self._document_title_compact = False
        self.document_title.set_title(self._document_title_text)
        # 中间省略会藏起文本中段，tooltip 始终给出完整标题与目录。
        if self._document_subtitle_text:
            self.document_title.set_tooltip_text(
                '{}\n{}'.format(self._document_title_text, self._document_subtitle_text))
        else:
            self.document_title.set_tooltip_text(self._document_title_text or None)
        if self._document_title_compact:
            # 修改标记变化会频繁刷新标题。已折叠时继续保持单行，避免每次
            # 刷新都先冒出双行、再被 idle 收起造成一帧高度跳动。
            self.document_title.set_subtitle('')
        else:
            self.document_title.set_subtitle(self._document_subtitle_text)
        self._schedule_title_relayout()

    def set_path_hidden(self, hidden):
        '''A narrow window only shows the file name. The path is in the tooltip.'''
        if hidden == self._path_hidden:
            return
        self._path_hidden = hidden
        self._evaluate_document_title()

    def _install_title_metrics_listeners(self):
        '''系统字体/DPI 或显示器缩放变化后重新评估双行标题。

        不使用 GTK4 不会触发的 notify::width/height。监听的是字体设置和
        scale-factor，且把多次通知合并到一个 idle 回调。
        '''
        try:
            settings = Gtk.Settings.get_default()
            if settings is not None:
                self._title_settings = settings
                for property_name in ('gtk-font-name', 'gtk-xft-dpi', 'gtk-theme-name'):
                    handler_id = settings.connect(
                        'notify::' + property_name, self._schedule_title_relayout)
                    self._title_settings_handler_ids.append(handler_id)
        except (TypeError, AttributeError, RuntimeError):
            if self._title_settings is not None:
                for handler_id in self._title_settings_handler_ids:
                    self._title_settings.disconnect(handler_id)
            self._title_settings = None
            self._title_settings_handler_ids = []
        try:
            self._title_scale_handler_id = self.center_button.connect(
                'notify::scale-factor', self._schedule_title_relayout)
        except (TypeError, AttributeError, RuntimeError):
            self._title_scale_handler_id = None

    def _schedule_title_relayout(self, *args):
        if self._title_relayout_id is not None:
            return
        self._title_relayout_id = GLib.idle_add(self._evaluate_document_title)

    def _evaluate_document_title(self):
        self._title_relayout_id = None
        if not self.center_button.get_visible():
            return False

        subtitle = self._document_subtitle_text
        if not subtitle:
            if self._document_title_compact:
                self._document_title_compact = False
                self.document_title.set_subtitle('')
            self.document_title.set_tooltip_text(self._document_title_text or None)
            return False

        if self._path_hidden:
            self._document_title_compact = True
            self.document_title.set_subtitle('')
            return False

        # 先恢复双行，测量的是实际要显示的内容，而不是上一次折叠后的单行。
        if self._document_title_compact:
            self.document_title.set_subtitle(subtitle)
        minimum, natural, _minimum_baseline, _natural_baseline = self.center_button.measure(
            Gtk.Orientation.VERTICAL, -1)
        required_height = max(minimum, natural)
        # 内容高度预算随有效 UI 倍率放大（34px × 1.5 = 51px）：CSS 里的
        # 按钮 min-height 已缩放，预算不缩会把正常双行标题误判为超高而折叠
        # 副标题（分数缩放下路径消失）。
        compact = title_needs_compact_mode(
            required_height, UIZoomManager.scale_px(TOOLBAR_CONTENT_HEIGHT))
        self._document_title_compact = compact
        # 中间省略会藏起路径中段，tooltip 始终给出完整标题与目录。
        self.document_title.set_tooltip_text(
            '{}\n{}'.format(self._document_title_text, subtitle))
        if compact:
            self.document_title.set_subtitle('')
        else:
            self.document_title.set_subtitle(subtitle)
        return False

    def _on_title_button_destroy(self, widget):
        if self._title_relayout_id is not None:
            GLib.source_remove(self._title_relayout_id)
            self._title_relayout_id = None
        if self._title_settings is not None:
            for handler_id in self._title_settings_handler_ids:
                self._title_settings.disconnect(handler_id)
        self._title_settings_handler_ids = []
        self._title_settings = None
        if self._title_scale_handler_id is not None:
            self.center_button.disconnect(self._title_scale_handler_id)
            self._title_scale_handler_id = None

    def _on_center_button_clicked(self, button):
        self.open_docs_popover.open()
