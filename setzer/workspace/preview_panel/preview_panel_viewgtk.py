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
from gi.repository import Adw, Gdk, Gio, GLib, Gtk, Pango

from setzer.app.ui_zoom import UIZoomManager
from setzer.document.ime_preedit import ImePreeditTracker
from setzer.helpers import a11y
from setzer.keyboard_shortcuts import shortcut_tooltips
from setzer.popovers.popover_manager import PopoverManager
from setzer.workspace.preview_panel.mode_switch import ModeSwitch
from setzer.workspace.build_log.above_build_log import AboveBuildLog

# ngettext 在生产环境由启动脚本注入 builtins；这里取 builtins 上的那份，
# 缺失（测试/未注入）时退回 gettext 的同名函数，保证模块可独立导入。
import builtins as _builtins
import gettext as _gettext
_ngettext = getattr(_builtins, 'ngettext', _gettext.ngettext)
import setzer.workspace.preview_panel.snippet_preview_view as snippet_preview_view


def _scaled_px(value):
    '''Python 侧 layout 像素常量（spacing / margin）按有效 UI 倍率换算。'''
    return UIZoomManager.scale_px(value)


class _PreviewToolbarLayout(Gtk.BoxLayout):
    '''按实际分配宽度收敛预览页头，并断开侧栏宽度反馈环。

    与 ShortcutsBar / StatusBar 同理：横向 min/nat 返回 0，工具栏不再把
    整排按钮的宽度经 preview_panel → Adw.OverlaySplitView 反向写回侧栏。
    收敛钩子必须位于 layout manager 的 do_allocate；设有 layout manager 的
    Gtk.Box 不会执行 widget 自己的 do_size_allocate（gtk-pitfalls 3.3）。
    '''

    def __init__(self, view):
        Gtk.BoxLayout.__init__(self)
        # toolbar 是普通 Gtk.Box，不是 PreviewPanelView；不能把回调的
        # widget 当成视图调用 reflow_for_width。
        self.view = view

    def do_measure(self, widget, orientation, for_size):
        if orientation == Gtk.Orientation.HORIZONTAL:
            return (0, 0, -1, -1)
        return Gtk.BoxLayout.do_measure(self, widget, orientation, for_size)

    def do_allocate(self, widget, width, height, baseline):
        self.view.reflow_for_width(width)
        Gtk.BoxLayout.do_allocate(self, widget, width, height, baseline)


class PreviewPanelView(Gtk.Box):
    '''PDF 预览面板的视图层。

    Pass-12 重构：与左侧栏（Symbols / Document Structure）保持一致的
    "内嵌工具栏 + 内容区" 结构：
      - 顶部 .sidebar-toolbar 工具栏按三段排列：模式切换档位与当前档位
        专属控件在左，页码与缩放一组居中，查找与 More 菜单在右。放大镜、
        区域选择、独立窗口这些低频工具始终在 More 菜单里。页面上不悬浮
        常驻的页码或缩放，正文不被遮挡。
      - 下方 .preview-card 内容区：PDF stack，带边距与圆角，呈"卡片"外观；
        构建日志的 AdwBottomSheet 宿主也放在这层卡片内部，只在卡片范围内
        覆盖 PDF 下部。
    工具栏样式与左侧栏统一（.sidebar-toolbar CSS class），不再使用 Gtk.ActionBar
    （原 ActionBar 在面板顶部绘制了一条 inset 分隔线，与左侧栏样式不一致）。
    主窗口标题栏横跨编辑器与预览两列（workspace_viewgtk.work_area_overlay），
    本面板整体排在它下方，工具栏与编辑器快捷栏处在同一行。
    '''

    # 右侧 Diff 导航到卡片内缘的距离，避开 PDF 滚动条。
    FLOATING_RIGHT_MARGIN = 18
    CARD_BOTTOM_MARGIN = 6

    # 收起顺序：先收 − / +（百分比菜单里有全部档位），再隐藏瞬时状态，
    # 页码用得最多，留到最后。窗口按钮、模式切换、百分比菜单不参与收起。
    # diff 档专属的切换器/来源说明只在 diff 时出现。
    _COLLAPSE_ORDER = (
        'zoom_out_button', 'zoom_in_button',
        'diff_view_switch', 'diff_count_label', 'diff_refresh_button',
        'search_button', 'page_indicator',
    )
    # 两个缩放按钮同进同退。
    _COLLAPSE_TOGETHER = {
        'zoom_out_button': ('zoom_out_button', 'zoom_in_button'),
        'zoom_in_button': ()}
    # 不论多宽都只在 More 菜单里的低频工具。
    _MENU_ONLY = ('magnifier_toggle', 'area_select_toggle', 'detach_button')
    # 判定余量覆盖按钮阴影、CSS 取整与 1px 渲染误差；放宽时额外要求一个
    # 迟滞带，避免分栏宽度 ±1px 抖动让按钮反复进出 More 菜单。
    _REFLOW_SAFETY_MARGIN = 4
    _REFLOW_HYSTERESIS = 8
    # .sidebar-toolbar 左右各 10px（--setzer-spacing-edge）。do_allocate
    # 的宽度已扣除它；写给面板/分栏的 size request 是外宽，需要加回。
    _TOOLBAR_HORIZONTAL_PADDING = 20
    # 能进 More 菜单的按钮，按菜单里的顺序。
    _ACTIONABLE_OVERFLOW = (
        'diff_refresh_button', 'search_button', 'magnifier_toggle',
        'area_select_toggle', 'detach_button')

    def __init__(self):
        Gtk.Box.__init__(self)
        self.set_orientation(Gtk.Orientation.VERTICAL)
        # 横向尺寸由实际分配决定，不把整排按钮的自然宽度反向写回分栏。
        self.add_css_class('preview')
        # ---- 顶部内嵌工具栏（与左侧栏 .sidebar-toolbar 统一外观）----
        self.toolbar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=_scaled_px(6))
        self.toolbar.add_css_class('sidebar-toolbar')
        self.toolbar.set_valign(Gtk.Align.START)
        self.toolbar.set_halign(Gtk.Align.FILL)
        # 必须在添加子件前设置。窗口/分栏宽度变化经 do_allocate 触发收敛，
        # 而不是依赖异步 resize 回调（拖动时会有明显延迟）。
        toolbar_layout = _PreviewToolbarLayout(self)
        # 替换 layout manager 会丢失 Gtk.Box 原先的 spacing；必须显式同步，
        # 否则实际排列与收敛求和会使用两套间距。
        toolbar_layout.set_spacing(self.toolbar.get_spacing())
        self.toolbar.set_layout_manager(toolbar_layout)
        self._last_reflow_width = None
        self._last_content_width = 0
        self._width_cache = {}
        self._dirty_widths = set()
        self._collapsed = set()
        self._base_visible = {}
        self._applying_visibility = False
        self._reflow_pending = False
        self._overflow_menu_pending = False
        self._overflow_menu_dirty = False
        self._menu_actions = {}
        self._menu_action_sources = {}
        self._menu_action_group = None
        self._more_button_width = 0

        # 预览内容模式：PDF / TikZ 片段图的菜单，加上独立的 Review 按钮，见
        # mode_switch.py。三种模式都是「当前文档的投影」；帮助与当前文档
        # 无关，是独立参考资料窗口（help_window.py），不该出现在这里。
        self.mode_switch = ModeSwitch()

        # 页码指示器（可输入跳转）：SpinButton + "of N" 标签，在工具栏中间。
        self.page_spin = Gtk.SpinButton()
        self.page_spin.set_range(1, 1)
        self.page_spin.set_increments(1, 1)
        self.page_spin.set_digits(0)
        self.page_spin.set_halign(Gtk.Align.CENTER)
        self.page_spin.set_hexpand(False)
        self.page_spin.set_editable(True)
        self.page_spin.set_can_focus(True)
        # 数字居中（GTK CSS 不支持 text-align，需用 Editable 接口设置）。
        self.page_spin.set_alignment(0.5)
        for child in self.page_spin:
            if isinstance(child, Gtk.Button):
                child.set_visible(False)
        self.page_spin.add_css_class('preview-page-entry')
        a11y.label_widget(self.page_spin, _('Page number'))
        # GTK 的 SpinButton 第一次 Enter 只提交输入文本、第二次才发
        # activate（官方文档如此）。页码输入需要单次 Enter 即跳页，
        # 所以在捕获阶段先提交，再主动发 activate。
        self._page_spin_key_controller = Gtk.EventControllerKey()
        self._page_spin_key_controller.set_propagation_phase(
            Gtk.PropagationPhase.CAPTURE)
        self._page_spin_key_controller.connect(
            'key-pressed', self._on_page_spin_key_pressed)
        self.page_spin.add_controller(self._page_spin_key_controller)
        # 组字期间 Enter 归输入法（选词），CAPTURE 早于页码框内部 Gtk.Text 的
        # IM 过滤，不先问 tracker 会在选词时提前提交并跳页（gtk-pitfalls §4.11）。
        self.ime_preedit = ImePreeditTracker(self.page_spin)

        self.paging_of_label = Gtk.Label()
        self.paging_of_label.set_xalign(0)
        self.paging_of_label.set_hexpand(False)
        self.paging_of_label.add_css_class('dimmed')

        self.page_indicator = Gtk.Box(
            orientation=Gtk.Orientation.HORIZONTAL,
            spacing=_scaled_px(4))  # 4px：xs 档，页码框与 of N 的微间隙
        self.page_indicator.add_css_class('preview-page-indicator')
        self.page_indicator.set_valign(Gtk.Align.CENTER)
        # 与缩放分成两小组。
        self.page_indicator.set_margin_end(_scaled_px(12))
        self.page_indicator.append(self.page_spin)
        self.page_indicator.append(self.paging_of_label)
        self.page_spin.connect(
            'notify::visible', self._on_page_indicator_child_visible)
        self.paging_of_label.connect(
            'notify::visible', self._on_page_indicator_child_visible)
        # 页数文案变化（如 9→10）会改变宽度，工具栏要重新收敛。
        self.paging_of_label.connect(
            'notify::label', self._on_page_indicator_child_visible)

        # 待审 / 已接受切换：两档用短文字，完整说明放 tooltip。窄宽时按
        # _COLLAPSE_ORDER 优先收起。位置在常驻工具之后（见下方 append 块）。
        # 只在 diff 档且结果可用时显示。内部 name 保留 'full' 以兼容 presenter 逻辑。
        self.diff_view_switch = Adw.ToggleGroup()
        self.diff_view_switch.set_valign(Gtk.Align.CENTER)
        self.diff_view_switch.add(Adw.Toggle(
            name='full', label=_('Pending'),
            tooltip=_('Show changes awaiting review')))
        self.diff_view_switch.add(Adw.Toggle(
            name='accepted', label=_('Accepted'),
            tooltip=_('Show accepted changes (click one to restore it)')))
        self.diff_view_switch.set_active_name('full')
        self.diff_view_switch.set_visible(False)

        # Diff 的改动计数 + 来源说明 + 刷新状态：合并为一行居中显示在空白区。
        # 显示时接管 center_spacer 的 hexpand 弹簧，让自己真正居中。
        self._diff_refreshing = False
        self._diff_count_text = ''
        self._diff_source_text = ''
        self.diff_count_label = Gtk.Label()
        self.diff_count_label.add_css_class('dimmed')
        self.diff_count_label.set_xalign(0.5)
        self.diff_count_label.set_halign(Gtk.Align.CENTER)
        self.diff_count_label.set_hexpand(True)
        self.diff_count_label.set_ellipsize(Pango.EllipsizeMode.END)
        self.diff_count_label.set_max_width_chars(48)
        self.diff_count_label.set_margin_start(_scaled_px(12))
        self.diff_count_label.set_margin_end(_scaled_px(12))
        self.diff_count_label.set_visible(False)

        # 工具栏中段的弹簧，始终占位。
        self.center_spacer = Gtk.Box(hexpand=True)

        # 构建失败而仍显示上一版 PDF 时，工具栏下方的横幅。它说的是持续状态，
        # 下一次成功构建后消失，也可以用按钮提前收起；错误本身在底部日志条里。
        self.stale_banner = Adw.Banner(
            title=_('Build failed. Showing the previous PDF'),
            button_label=_('Dismiss'))

        # 缩放右侧的弹簧，与左侧那段空白一起把页码和缩放放在中间。
        self.end_spacer = Gtk.Box(hexpand=True)

        # 缩放控件。放不下时只留百分比，它的菜单里有全部档位。
        self.zoom_out_button = Gtk.Button(icon_name='list-remove-symbolic')
        self.zoom_out_button.set_tooltip_text(_('Zoom Out'))
        self.zoom_out_button.update_property(
            [Gtk.AccessibleProperty.LABEL], [_('Zoom Out')])
        self.zoom_out_button.add_css_class('flat')

        self.zoom_level_label = Gtk.Label()
        self.zoom_level_label.set_xalign(0.5)
        self.zoom_level_label.set_halign(Gtk.Align.CENTER)
        # 「209.5%」与「211.0%」的自然宽度并不完全相同。fit 缩放变化时
        # 标签宽度也会改变分栏最小宽度，再反向触发一次 fit 计算；固定请求
        # 宽度可切断这条反馈路径，并避免百分比数字左右跳动。
        self.zoom_level_label.set_width_chars(6)
        self.zoom_level_label.set_max_width_chars(6)
        self.zoom_level_label.set_ellipsize(Pango.EllipsizeMode.END)
        self.zoom_level_button = Gtk.MenuButton()
        self.zoom_level_button.set_popover(PopoverManager.create_popover('preview_zoom_level').view)
        self.zoom_level_button.set_tooltip_text(_('Set Zoom Level'))
        self.zoom_level_button.update_property(
            [Gtk.AccessibleProperty.LABEL], [_('Set Zoom Level')])
        self.zoom_level_button.add_css_class('flat')
        self.zoom_level_button.set_child(self.zoom_level_label)
        self.zoom_level_button.set_always_show_arrow(True)

        self.zoom_in_button = Gtk.Button(icon_name='list-add-symbolic')
        self.zoom_in_button.set_tooltip_text(_('Zoom In'))
        self.zoom_in_button.update_property(
            [Gtk.AccessibleProperty.LABEL], [_('Zoom In')])
        self.zoom_in_button.add_css_class('flat')

        # 放大镜开关：开启时按住左键显示放大镜；关闭则左键不触发放大镜
        # （悬停光标也恢复普通箭头），便于将来按住拖动选择 PDF 文字等交互。
        self.magnifier_toggle = Gtk.ToggleButton()
        self.magnifier_toggle.set_icon_name('preview-magnifier-symbolic')
        self.magnifier_toggle.set_tooltip_text(
            _('Magnifier: hold left mouse button on the PDF to zoom'))
        self.magnifier_toggle.update_property(
            [Gtk.AccessibleProperty.LABEL],
            [_('Magnifier: hold left mouse button on the PDF to zoom')])
        self.magnifier_toggle.add_css_class('flat')

        # AI 矩形框选是独立模式：不改变普通文字选择、链接和块吸附。
        # edit-select-all-symbolic 是 Adwaita 自带图标，勿用仅第三方主题
        # 才有的 tool-rectangle-symbolic。
        self.area_select_toggle = Gtk.ToggleButton()
        self.area_select_toggle.set_icon_name('edit-select-all-symbolic')
        area_tooltip = _('Select an Area for AI Annotation')
        self.area_select_toggle.set_tooltip_text(area_tooltip)
        self.area_select_toggle.update_property(
            [Gtk.AccessibleProperty.LABEL], [area_tooltip])
        self.area_select_toggle.add_css_class('flat')

        # 主题重着色（Match theme colors）与外部 PDF 查看器不占工具栏位置：
        # 两者都是低频动作，收进预览区右键菜单（Open in external PDF viewer
        # 也在同一组）。

        # 退出全窗口演示。只在演示中显示：平时只看 PDF 用标题栏的视图切换，
        # 进入演示用 View 菜单或快捷键。ToggleButton 的 active 态表示处于演示；presenter 会同步图标/tooltip/读屏名。
        self.presentation_button = Gtk.ToggleButton()
        self.presentation_button.set_icon_name('view-fullscreen-symbolic')
        presentation_tooltip = _('Fullscreen PDF Preview')
        self.presentation_button.set_tooltip_text(presentation_tooltip)
        self.presentation_button.update_property(
            [Gtk.AccessibleProperty.LABEL], [presentation_tooltip])
        self.presentation_button.add_css_class('flat')
        self.presentation_button.set_visible(False)

        # 弹出为独立窗口：多显示器场景下把预览拖到另一块屏。图标 window-new-symbolic
        # 是 GNOME「新建/弹出窗口」惯用图标。popped_out 状态下此按钮由 presenter 隐藏
        # （独立窗口已 detached，收回走窗口关闭按钮）。
        self.search_button = Gtk.Button(icon_name='edit-find-symbolic')
        self.search_button.set_tooltip_text(_('Search in PDF'))
        self.search_button.update_property(
            [Gtk.AccessibleProperty.LABEL], [_('Search in PDF')])
        self.search_button.add_css_class('flat')

        self.detach_button = Gtk.Button(icon_name='window-new-symbolic')
        self.detach_button.set_tooltip_text(_('Open in a Separate Window'))
        self.detach_button.update_property(
            [Gtk.AccessibleProperty.LABEL], [_('Open in a Separate Window')])
        self.detach_button.add_css_class('flat')

        # 手动刷新 diff 按钮：非 PhiTeX 引擎（latexdiff）时显示，
        # 触发重新排版并比较。PhiTeX 实时引擎自动刷新，不需要这个。
        self.diff_refresh_button = Gtk.Button(icon_name='view-refresh-symbolic')
        self.diff_refresh_button.set_tooltip_text(_('Refresh Diff'))
        self.diff_refresh_button.update_property(
            [Gtk.AccessibleProperty.LABEL], [_('Refresh Diff')])
        self.diff_refresh_button.add_css_class('flat')
        self.diff_refresh_button.set_visible(False)

        # 刷新中提示已合并到 diff_count_label（见上方），不再单独建 widget。
        self.diff_refreshing_label = None

        # 来源说明已合并到 diff_count_label（见上方），不再单独建 widget。
        self.diff_source_label = None

        # Diff 改动导航：右侧竖排悬浮圆形按钮（上一处 / 接受当前 / 下一处）。
        # 不再占工具栏位置：PDF 画布右缘中段对齐，浮在内容之上、不随页面滚动。
        # 上方另挂一枚独立的「全部接受 / 接受其余」胶囊按钮（不在胶囊组
        # 内部——「待定」在详情弹窗里；这里是批量接受的主入口）。
        self.diff_nav_group = Gtk.Box(orientation=Gtk.Orientation.VERTICAL,
                                      spacing=_scaled_px(8))
        self.diff_nav_group.set_halign(Gtk.Align.END)
        self.diff_nav_group.set_valign(Gtk.Align.CENTER)
        self.diff_nav_group.set_margin_end(_scaled_px(self.FLOATING_RIGHT_MARGIN))
        self.diff_accept_all_button = Gtk.Button(
            icon_name='circle-check-symbolic')
        self.diff_accept_all_button.add_css_class('preview-diff-accept-all')
        self.diff_accept_all_button.set_visible(False)
        self._on_diff_accept_all = None
        self.diff_accept_all_button.connect(
            'clicked', lambda button: self._on_diff_accept_all
            and self._on_diff_accept_all())
        self.diff_nav_group.append(self.diff_accept_all_button)
        self.diff_nav = Gtk.Box(orientation=Gtk.Orientation.VERTICAL,
                                spacing=_scaled_px(6))
        self.diff_nav.add_css_class('preview-diff-controls')
        self.diff_nav_group.append(self.diff_nav)
        self.diff_nav_prev_button = Gtk.Button(icon_name='go-up-symbolic')
        self.diff_nav_prev_button.set_tooltip_text(_('Previous Change'))
        self.diff_nav_prev_button.update_property(
            [Gtk.AccessibleProperty.LABEL], [_('Previous Change')])
        self.diff_nav_prev_button.add_css_class('preview-diff-nav-button')
        self.diff_nav.append(self.diff_nav_prev_button)
        # "接受当前这块"：审阅时最常用的动作，给一个不必点进弹窗的路径。
        # 图标用 object-select（Adwaita 里确有的一张）。
        self.diff_accept_button = Gtk.Button(icon_name='object-select-symbolic')
        self.diff_accept_button.set_tooltip_text(
            _('Accept This Change (Stop Marking It)'))
        self.diff_accept_button.update_property(
            [Gtk.AccessibleProperty.LABEL],
            [_('Accept this change')])
        self.diff_accept_button.add_css_class('preview-diff-nav-button')
        self.diff_nav.append(self.diff_accept_button)
        self.diff_nav_next_button = Gtk.Button(icon_name='go-down-symbolic')
        self.diff_nav_next_button.set_tooltip_text(_('Next Change'))
        self.diff_nav_next_button.update_property(
            [Gtk.AccessibleProperty.LABEL], [_('Next Change')])
        self.diff_nav_next_button.add_css_class('preview-diff-nav-button')
        self.diff_nav.append(self.diff_nav_next_button)
        self.diff_nav.set_visible(False)
        self._on_diff_accept_current = None
        # 初始隐藏；presenter 首次 update_buttons 按内容决定显隐。
        for widget in self.zoom_widgets():
            widget.set_visible(False)
        for widget in self._reflow_widgets():
            self._base_visible[widget] = widget.get_visible()
            widget.connect(
                'notify::visible', self._on_external_visibility_changed)
            if isinstance(widget, Gtk.Label):
                widget.connect('notify::label', self._on_reflow_content_changed)
            else:
                widget.connect('notify::sensitive',
                               self._on_button_state_changed)
                if isinstance(widget, Gtk.ToggleButton):
                    widget.connect('notify::active',
                                   self._on_button_state_changed)
        self._collapsed = self._menu_only_widgets()
        self._applying_visibility = True
        for widget in self._collapsed:
            widget.set_visible(False)
        self._applying_visibility = False
        self.zoom_level_button.connect(
            'notify::visible', self._on_core_item_visibility_changed)
        self.mode_switch.connect('notify::visible',
                                 self._on_core_item_visibility_changed)
        # 模式名长短不同、菜单也会隐去，之后工具栏要重新收敛。
        self.mode_switch.connect('mode-changed',
                                 self._on_core_item_visibility_changed)
        self.mode_switch.menu_button.connect(
            'notify::visible', self._on_core_item_visibility_changed)
        self.diff_accept_button.connect(
            'clicked', lambda button: self._on_diff_accept_current
            and self._on_diff_accept_current())
        self._on_diff_nav_previous = None
        self._on_diff_nav_next = None
        self.diff_nav_prev_button.connect('clicked', self._on_diff_nav_prev_clicked)
        self.diff_nav_next_button.connect('clicked', self._on_diff_nav_next_clicked)

        # 分段控件在窗口控制组之前；窗口控制组由 MainWindow 接到其后，
        # 仅在主窗口内嵌右栏展开时可见。
        #
        # 窄宽收纳入口：被收起的按钮/状态在这里仍可操作。默认在首次 reflow
        # 确认没有溢出项后隐藏。
        self.more_button = Gtk.MenuButton()
        self.more_button.set_icon_name('view-more-symbolic')
        self.more_button.add_css_class('flat')
        self.more_button.connect(
            'notify::active', self._on_more_button_active_changed)
        shortcut_tooltips.set_tooltip(self.more_button, _('More Options'))
        a11y.label_widget(self.more_button, _('More Options'))

        # 工具栏行序集中在此声明——构造顺序不表达布局意图，读代码时只需要看
        # 这一处。本行与编辑器快捷栏在同一水平线上，行首放档位切换：它说明这一列
        # 正在看什么，也把编辑器的查找按钮与 PDF 工具隔开。
        #   左：模式切换档位 → 当前档位专属控件
        #   中：hexpand 弹簧（空白或 Diff 计数），
        #       然后页码与缩放一组，居中
        #   右：查找 → More 菜单；退出演示的按钮在最后
        # MainWindow 之后
        # 还会 prepend 返回按钮、append 窗口控制组，占住行首与行尾。
        # 首次分配前 more_button 保持可见，让 _refresh_width_cache 量到真实
        # 宽度；宽窗的第一次 do_allocate 会在绘制前把它收起，不会闪一帧。
        for widget in (
            self.mode_switch, self.diff_view_switch,
            self.diff_refresh_button,
            self.center_spacer, self.diff_count_label,
            self.page_indicator, self.zoom_out_button,
            self.zoom_level_button, self.zoom_in_button, self.end_spacer,
            self.search_button, self.magnifier_toggle,
            self.area_select_toggle, self.detach_button,
            self.more_button, self.presentation_button,
        ):
            self.toolbar.append(widget)

        # 工具栏包进 Gtk.WindowHandle：侧栏顶部不是窗口标题栏，否则整条
        # 工具栏不可拖动窗口（issue #15）。空白处可拖动 / 双击最大化，
        # 按钮等子控件仍照常接收点击。
        self.toolbar_handle = Gtk.WindowHandle()
        self.toolbar_handle.set_child(self.toolbar)
        self.append(self.toolbar_handle)
        self.append(self.stale_banner)

        # ---- PDF 内容区：带边距 + 圆角的 card ----
        # set_overflow(HIDDEN) 让 PDF drawingarea 被裁剪到 border-radius 圆角内。
        # GTK4 CSS 不支持 overflow 属性，必须用 widget API。
        self.stack = Gtk.Stack()
        self.stack.set_vexpand(True)
        self.stack.set_overflow(Gtk.Overflow.HIDDEN)

        # 各模式的空状态页（§5.3：无内容时不留白板）。PDF / 片段两档各有
        # 一份，文案与各自「什么时候会有内容」对应；diff 档由每文档一份的
        # DiffEmptyView 承担。
        self.pdf_status_page = Adw.StatusPage()
        self.pdf_status_page.set_icon_name('document-properties-symbolic')
        self.pdf_status_page.set_title(_('No Preview Available'))
        self.stack.add_named(self._status_card(self.pdf_status_page),
                             'pdf_status')

        self.snippet_status_page = Adw.StatusPage()
        self.snippet_status_page.set_icon_name('image-x-generic-symbolic')
        self.snippet_status_page.set_title(_('TikZ Snippet Preview'))
        self.snippet_status_page.set_description(
            _('Put the cursor inside a tikzpicture to preview it here'))
        self.stack.add_named(self._status_card(self.snippet_status_page),
                             'snippet_status')

        # 片段图视图：全应用共享一个（与每文档一份的 PDF 视图不同），
        # 只有当前可见文档驱动它——后台标签页不编译。
        self.snippet_view = snippet_preview_view.SnippetPreviewView()
        self.stack.add_named(self.snippet_view, 'snippet')

        # 圆角裁剪在分数缩放下是亚像素抗锯齿的，边缘像素会混入最底层子件
        # 颜色。PDF 页是白色，直接贴边会在卡片边缘留下 1px 白缝。让 stack
        # 相对卡片内缘内缩 1px：边缘只与卡片底色混合；sheet/摘要条仍铺满。
        self.stack_inset = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.stack.set_margin_top(UIZoomManager.scale_px(1))
        self.stack.set_margin_bottom(UIZoomManager.scale_px(1))
        self.stack.set_margin_start(UIZoomManager.scale_px(1))
        self.stack.set_margin_end(UIZoomManager.scale_px(1))
        self.stack_inset.append(self.stack)

        # stack 的 overflow:HIDDEN 只服务卡片圆角裁剪；悬浮控件放 overlay 层，
        # 才不会被裁掉。
        self.stack_overlay = Gtk.Overlay()
        self.stack_overlay.set_vexpand(True)
        # The build log opens here when it is set to the preview side. The page
        # ends where the log begins, so that its end can still be reached.
        self.build_log_host = Adw.BottomSheet()
        self.build_log_host.set_vexpand(True)
        self.stack_overlay.set_child(
            AboveBuildLog(self.build_log_host, self.stack_inset))
        self.stack_overlay.add_overlay(self.diff_nav_group)
        # The address of the link under the pointer, on the bottom edge of the
        # page or right above the build log. PreviewPanelPresenter puts the
        # target_label_revealer of the current PreviewView into it. It covers
        # the page instead of resizing it, and must not take the pointer from
        # the link below it.
        self.target_bar_placeholder = Gtk.Box()
        self.target_bar_placeholder.set_can_target(False)
        self.target_bar_placeholder.set_valign(Gtk.Align.END)
        self.stack_overlay.add_overlay(self.target_bar_placeholder)

        self.build_log_host.set_content(self.stack_overlay)

        # 面板级 ToastOverlay 包住整个内容区，toast 画在所有悬浮控件之上。
        self.toast_overlay = Adw.ToastOverlay()
        self.toast_overlay.set_vexpand(True)
        self.toast_overlay.set_child(self.build_log_host)

        self.content_frame = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.content_frame.add_css_class('preview-card')
        self.content_frame.add_css_class('preview-content-frame')
        self.content_frame.set_overflow(Gtk.Overflow.HIDDEN)
        self.content_frame.set_vexpand(True)
        # CSS 已把 .preview-content-frame 的底边距清零，底边距只在这里设置。
        self.content_frame.set_margin_bottom(_scaled_px(self.CARD_BOTTOM_MARGIN))
        self.content_frame.append(self.toast_overlay)
        self.append(self.content_frame)

    # ------- 窄宽度连续收敛 -------

    def set_item_visible(self, widget, visible):
        '''presenter 设置基础可见性的唯一入口（兼容无通知的重复隐藏）。'''
        visible = bool(visible)
        if widget in self._reflow_widgets():
            shown = visible and widget not in self._collapsed
        else:
            shown = visible
        # 高频调用方（缩放动画期间每帧调用的 update_label / update_buttons）
        # 常常只是重申同一状态；状态未变时直接返回，避免无意义地失效 reflow
        # 并同步递归重算整个工具栏。
        if (self._base_visible.get(widget) == visible
                and widget.get_visible() == shown):
            return
        self._base_visible[widget] = visible
        if widget.get_visible() != shown:
            self._applying_visibility = True
            try:
                widget.set_visible(shown)
            finally:
                self._applying_visibility = False
        if shown and self._is_base_visible(widget):
            # 新显示/文本可能有变化；只失效该控件的缓存。
            self._width_cache.pop(widget, None)
            self._dirty_widths.discard(widget)
        self._last_reflow_width = None
        if widget in self._actionable_widgets():
            self._schedule_overflow_menu_refresh()
        # 立即在当前宽度重算：重新显示一个刚恢复基础可见性的按钮时，不能
        # 一直等到下一次窗口 resize 才决定它是否应进入 overflow。
        if self._last_content_width > 1:
            self.reflow_for_width(self._last_content_width)
        else:
            self.request_reflow()
        GLib.idle_add(self._notify_core_width_changed)

    def _on_external_visibility_changed(self, widget, parameter):
        '''区分 presenter 的基础可见性变化与本视图的收敛隐藏。

        presenter 仍沿用既有 set_visible() 调用，不要求逐个改成新 API。
        非收敛期间的 visible 通知视为基础状态；收敛期间由 _apply_collapsed
        发出的通知只是同一结果的回声，不能把 _base_visible 改成 False。'''
        if not self._applying_visibility:
            self._base_visible[widget] = bool(widget.get_visible())
            self._last_reflow_width = None
            self.request_reflow()
            GLib.idle_add(self._notify_core_width_changed)

    def _is_base_visible(self, widget):
        return self._base_visible.get(widget, True)

    def _on_page_spin_key_pressed(self, _controller, keyval, _keycode, state):
        if self.ime_preedit.is_composing:
            return False
        if keyval not in (Gdk.KEY_Return, Gdk.KEY_KP_Enter):
            return False
        blocked = (Gdk.ModifierType.CONTROL_MASK
                   | Gdk.ModifierType.ALT_MASK
                   | Gdk.ModifierType.SHIFT_MASK)
        if state & blocked:
            return False
        self.page_spin.update()
        self.page_spin.emit('activate')
        return True

    def _on_reflow_content_changed(self, widget, parameter=None):
        # 隐藏控件 measure()=0：可见控件立即失效，隐藏控件标记脏位，等重新
        # 可见时再测量；其余控件沿用缓存，避免侧栏动画每帧重复 Pango 测量。
        self._dirty_widths.add(widget)
        if widget.get_visible():
            self._width_cache.pop(widget, None)
        self._last_reflow_width = None
        self.request_reflow()

    def _on_core_item_visibility_changed(self, widget, parameter=None):
        '''模式切换不参与收起，但会改变核心宽度。'''
        self._last_reflow_width = None
        self.request_reflow()
        GLib.idle_add(self._notify_core_width_changed)

    def _on_page_indicator_child_visible(self, _widget, _pspec):
        '''页码跟随两个子控件显隐；presenter 直接 set_visible 时也生效。'''
        self._on_reflow_content_changed(self.page_indicator)
        self.set_item_visible(
            self.page_indicator,
            self.page_spin.get_visible() or self.paging_of_label.get_visible())

    def _notify_core_width_changed(self):
        '''通知主窗口重算 inline 侧栏下限与三栏折叠阈值。'''
        window = self.get_root()
        refresh = getattr(window, '_schedule_adaptive_widths', None)
        if callable(refresh):
            refresh()
        return False

    def _on_button_state_changed(self, widget, parameter):
        # 已打开的菜单不能换模型，但 action 的 enabled/state 可以就地更新；
        # 模型结构（哪些项出现）等菜单关闭后再重建。
        for name, source in self._menu_action_sources.items():
            if source is not widget:
                continue
            action = self._menu_actions.get(name)
            if action is None:
                continue
            action.set_enabled(widget.get_sensitive())
            if isinstance(widget, Gtk.ToggleButton):
                action.set_state(
                    GLib.Variant.new_boolean(widget.get_active()))
        self._schedule_overflow_menu_refresh()

    def request_reflow(self):
        '''文本、计数或模式变化后补算；这些变化不改变工具栏的分配宽度。'''
        if self._reflow_pending:
            return
        self._reflow_pending = True
        GLib.idle_add(self._reflow_after_change)

    def _reflow_after_change(self):
        self._reflow_pending = False
        self._last_reflow_width = None
        width = self._last_content_width
        if width <= 1:
            outer_width = self.toolbar.get_width()
            width = max(1,
                        outer_width
                        - _scaled_px(self._TOOLBAR_HORIZONTAL_PADDING))
        if width > 1:
            self.reflow_for_width(width)
        return False

    @staticmethod
    def _measure_natural(widget):
        minimum, natural, _baseline_min, _baseline_nat = widget.measure(
            Gtk.Orientation.HORIZONTAL, -1)
        return max(minimum, natural)

    def _refresh_width_cache(self):
        '''隐藏控件 measure() 返回 0，必须缓存其最后可见宽度。

        可见控件也只在首次或内容变化（脏位）时测量：侧栏开合动画每帧都会
        经过 reflow_for_width，重复 measure 走完整 Pango 排版的代价远高于
        后面的纯算术收敛。'''
        for widget in self._reflow_widgets():
            if not widget.get_visible():
                continue
            if widget in self._dirty_widths or widget not in self._width_cache:
                self._width_cache[widget] = self._measure_natural(widget)
                self._dirty_widths.discard(widget)
        if self.more_button.get_visible() and self._more_button_width <= 0:
            self._more_button_width = self._measure_natural(self.more_button)

    def zoom_widgets(self):
        return (self.zoom_out_button, self.zoom_level_button,
                self.zoom_in_button)

    def _menu_only_widgets(self):
        return {getattr(self, name) for name in self._MENU_ONLY}

    def _collapse_groups(self):
        '''收起顺序，每组控件同进同退。'''
        for name in self._COLLAPSE_ORDER:
            names = self._COLLAPSE_TOGETHER.get(name, (name,))
            group = {getattr(self, name) for name in names
                     if self._is_base_visible(getattr(self, name))}
            if group:
                yield group

    def _reflow_widgets(self):
        return tuple(getattr(self, name)
                     for name in self._COLLAPSE_ORDER + self._MENU_ONLY)

    def _toolbar_children(self):
        children = []
        child = self.toolbar.get_first_child()
        while child is not None:
            children.append(child)
            child = child.get_next_sibling()
        return children

    def _toolbar_spacing_total(self, visible_count):
        if visible_count <= 1:
            return 0
        spacing = self.toolbar.get_spacing()
        return spacing * (visible_count - 1)

    def _required_width(self, collapsed):
        '''候选可见子件按完整自然宽度排列所需的内容宽度。

        与 layout manager 的 do_allocate 宽度同口径（已扣除 CSS padding）。
        状态文本与两个 spacer 是 hexpand 弹簧，宽度记 0，但
        仍占两侧 spacing，因此计入数量。'''
        total = 0
        visible_count = 0
        for child in self._toolbar_children():
            if child is self.more_button:
                continue
            if child in collapsed:
                continue
            if child in self._reflow_widgets() and not self._is_base_visible(child):
                continue
            if not child.get_visible() and child not in collapsed:
                # 候选恢复项当前虽不可见，仍按缓存宽度判断恢复后能否放下；
                # 非收敛子件（如尚未显示的返回按钮）不做候选恢复。
                if child not in self._reflow_widgets():
                    continue
            if child in (self.diff_count_label, self.center_spacer,
                         self.end_spacer):
                if not child.get_visible():
                    continue
                width = 0
            else:
                width = self._width_cache.get(child)
                if width is None:
                    width = self._measure_natural(child)
                if width <= 0 and child in self._reflow_widgets():
                    # 启动早期不可见控件量到 0，不能据此误判“放得下”。
                    width = 34 if isinstance(child, Gtk.Button) else 0
            total += width
            visible_count += 1
        if self._has_actionable_overflow(collapsed):
            total += self._more_button_width or self._measure_natural(
                self.more_button)
            visible_count += 1
        return total + self._toolbar_spacing_total(visible_count)

    def _actionable_widgets(self):
        return tuple(getattr(self, name) for name in self._ACTIONABLE_OVERFLOW)

    def _has_actionable_overflow(self, collapsed):
        return any(widget in collapsed and self._is_base_visible(widget)
                   for widget in self._actionable_widgets())

    def _compute_collapsed(self, allocated_width):
        if allocated_width <= 1:
            return set(self._collapsed)
        budget = allocated_width - _scaled_px(self._REFLOW_SAFETY_MARGIN)
        collapsed = self._collapsed | self._menu_only_widgets()

        # 先尝试放回：按收起顺序的逆序恢复，并要求迟滞带。以当前集合为
        # 起点，阈值附近的 ±1px 分配抖动不会造成来回翻转。
        for group in reversed(list(self._collapse_groups())):
            if not group & collapsed:
                continue
            candidate = collapsed - group
            if (self._required_width(candidate)
                    + _scaled_px(self._REFLOW_HYSTERESIS) <= budget):
                collapsed = candidate
            else:
                break

        # 再按优先级收起，直到所有保留项完整放得下。
        for group in self._collapse_groups():
            if self._required_width(collapsed) <= budget:
                break
            collapsed |= group
        return collapsed

    def _apply_collapsed(self, collapsed):
        changed = collapsed != self._collapsed
        self._applying_visibility = True
        try:
            for widget in self._reflow_widgets():
                visible = self._is_base_visible(widget) and widget not in collapsed
                if widget.get_visible() != visible:
                    widget.set_visible(visible)
            more_visible = self._has_actionable_overflow(collapsed)
            if self.more_button.get_visible() != more_visible:
                self.more_button.set_visible(more_visible)
        finally:
            self._applying_visibility = False
        self._sync_center_spring()
        self._collapsed = set(collapsed)
        if changed:
            self._schedule_overflow_menu_refresh()

    def _sync_center_spring(self):
        '''确保中段空白始终有一个控件占据 hexpand 弹簧。

        diff_count_label 可见时由它居中；否则由 center_spacer 占据。
        '''
        count_shown = self.diff_count_label.get_visible()
        expand = not count_shown
        if self.center_spacer.get_hexpand() != expand:
            self.center_spacer.set_hexpand(expand)
        # 中间那组两侧各一段弹簧；只剩百分比菜单时它靠右，挨着查找。
        self.end_spacer.set_visible(self.page_indicator.get_visible()
                                    or self.zoom_out_button.get_visible())

    def _balance_center(self, content_width):
        '''两段弹簧等宽只会把中间那组放在剩余空间的中点；左右两侧控件
        不一样宽，给较窄一侧的弹簧补上差额，才是整行的正中。'''
        sides = [0, 0]
        side = 0
        spacing = self.toolbar.get_spacing()
        middle = (self.diff_count_label, self.page_indicator,
                  *self.zoom_widgets(), self.end_spacer)
        for child in self._toolbar_children():
            if child is self.center_spacer:
                side = 1
            elif child.get_visible() and child not in middle:
                width = self._width_cache.get(child)
                if width is None:
                    width = self._measure_natural(child)
                sides[side] += width + spacing
        free = content_width - self._required_width(self._collapsed)
        if self.diff_count_label.get_visible():
            free -= self._width_cache.get(self.diff_count_label, 0)
        missing = sides[0] - sides[1]
        pad = min(abs(missing), max(0, free))
        for widget, width in ((self.end_spacer, pad if missing > 0 else 0),
                              (self.center_spacer, pad if missing < 0 else 0)):
            wanted = width or -1
            if widget.get_size_request()[0] != wanted:
                widget.set_size_request(wanted, -1)

    def _update_diff_center_text(self):
        '''把刷新状态、计数与来源说明合并为一行居中显示。

        格式："Updating… · 98 changes · Comparing the working tree…"
        只有其中一部分时不加分隔符。
        '''
        parts = []
        if self._diff_refreshing:
            parts.append(_('Updating\u2026'))
        if self._diff_count_text:
            parts.append(self._diff_count_text)
        if self._diff_source_text:
            parts.append(self._diff_source_text)
        combined = ' \u00b7 '.join(parts)
        if combined:
            self.diff_count_label.set_text(combined)
            self.diff_count_label.set_tooltip_text(combined)
            self.set_item_visible(self.diff_count_label, True)
        else:
            self.diff_count_label.set_text('')
            self.diff_count_label.set_tooltip_text(None)
            self.set_item_visible(self.diff_count_label, False)
        self._sync_center_spring()
        self._last_reflow_width = None
        self.request_reflow()

    def reflow_for_width(self, content_width):
        '''按 layout manager 给出的内容宽度在分配前同步收敛。'''
        if content_width <= 1:
            return
        if content_width == self._last_reflow_width:
            return
        self._last_reflow_width = content_width
        self._last_content_width = content_width
        collapsed = set(self._collapsed)
        for _pass in range(len(self._COLLAPSE_ORDER) + 1):
            self._refresh_width_cache()
            collapsed = self._compute_collapsed(content_width)
            if collapsed == self._collapsed:
                break
            self._apply_collapsed(collapsed)
        # 即使集合没变，也要重新应用基础可见性：presenter 可能刚刚直接
        # show 过某个本应收起的按钮。
        self._apply_collapsed(collapsed)
        self._balance_center(content_width)

    def _on_more_button_active_changed(self, button, parameter):
        if not button.get_active() and self._overflow_menu_dirty:
            self._schedule_overflow_menu_refresh()

    def _schedule_overflow_menu_refresh(self):
        self._overflow_menu_dirty = True
        if self._overflow_menu_pending:
            return
        # Gtk.MenuButton 的 popover 正在使用模型时调用 set_menu_model 会
        # 拆掉 popover，按钮可能停在按下态（gtk-pitfalls 1.5）。等关闭后
        # 由 notify::active 再调度。
        if self.more_button.get_active():
            return
        self._overflow_menu_pending = True
        GLib.idle_add(self._refresh_overflow_menu)

    def _refresh_overflow_menu(self):
        self._overflow_menu_pending = False
        if self.more_button.get_active():
            return False
        # 菜单只承载可操作项；纯状态标签收起后不生成不可点击的菜单项。
        model = Gio.Menu()
        for name in self._ACTIONABLE_OVERFLOW:
            widget = getattr(self, name)
            if widget not in self._collapsed or not self._is_base_visible(widget):
                continue
            item = self._create_overflow_item(name, widget)
            if item is not None:
                model.append_item(item)
        self.more_button.set_menu_model(model)
        self._overflow_menu_dirty = False
        return False

    def _create_overflow_item(self, name, widget):
        '''为收起的按钮建立等价菜单项，点击仍走原按钮的控制器。'''
        labels = {
            'search_button': _('Search in PDF'),
            'area_select_toggle': _('Select an Area for AI Annotation'),
            'detach_button': _('Open in a Separate Window'),
            'magnifier_toggle': _('Magnifier'),
            'diff_refresh_button': _('Refresh Diff'),
        }
        action_names = {
            'search_button': 'search',
            'area_select_toggle': 'area-select',
            'detach_button': 'detach',
            'magnifier_toggle': 'magnifier',
            'diff_refresh_button': 'diff-refresh',
        }
        if name in labels:
            action_name = action_names[name]
            action = self._ensure_button_action(action_name, widget)
            action.set_enabled(widget.get_sensitive())
            item = Gio.MenuItem.new(
                labels[name], 'preview-panel.' + action_name)
        else:
            return None
        return item

    def _ensure_button_action(self, name, widget):
        '''把原按钮的 clicked/toggled 暴露为 preview-panel.* 菜单动作。'''
        action = self._menu_actions.get(name)
        if action is not None:
            return action
        if isinstance(widget, Gtk.ToggleButton):
            action = Gio.SimpleAction.new_stateful(
                name, None, GLib.Variant.new_boolean(widget.get_active()))
        else:
            action = Gio.SimpleAction.new(name, None)

        def activate(action, parameter, source=widget):
            if isinstance(source, Gtk.ToggleButton):
                source.set_active(not source.get_active())
            else:
                source.emit('clicked')

        action.connect('activate', activate)
        if self._menu_action_group is None:
            self._menu_action_group = Gio.SimpleActionGroup()
            # 挂在面板而不是 toolbar：工具栏的直接子件会在独立窗口中搬迁，
            # action group 留在面板上，两个顶层窗口都能沿祖先链解析。
            self.insert_action_group('preview-panel', self._menu_action_group)
        self._menu_action_group.add_action(action)
        self._menu_actions[name] = action
        self._menu_action_sources[name] = widget
        return action

    def core_minimum_width(self):
        '''返回窄宽布局必须保留的核心内容宽度（不含 CSS padding）。

        主窗口把它作为侧栏宽度请求；Gtk.Widget 的 measure 会把自身 CSS
        padding 加回，因此这里与 do_allocate 一样只算子件排列区。
        可收起项按「全部收进 More 菜单」计算，避免当前模式和计数让阈值跳动。'''
        width = self._required_width(set(self._reflow_widgets()))
        return width + _scaled_px(self._TOOLBAR_HORIZONTAL_PADDING)

    @staticmethod
    def _status_card(status_page):
        '''把 StatusPage 包进与内容区一致的卡片，避免空状态贴边/露底色。'''
        status_page.add_css_class('compact')
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        card.set_hexpand(True)
        card.set_vexpand(True)
        card.add_css_class('preview-card')
        card.set_overflow(Gtk.Overflow.HIDDEN)
        card.append(status_page)
        return card

    def show_mode_status(self, mode):
        '''显示当前模式对应的空状态页（PDF / 片段）。

        diff 有自己的状态视图（DiffEmptyView），不在本 stack 里；这里按
        mode 兜底到 PDF，避免切模式时留在错误页。'''
        name = 'snippet_status' if mode == 'snippet' else 'pdf_status'
        self.stack.set_visible_child_name(name)

    def set_zoom_percentage(self, text):
        '''百分比写标签，并让 menubutton 的读屏描述带上数值。

        MenuButton 的 LABEL 是「Set zoom level」，读屏听不到百分比；
        DESCRIPTION 放纯数字文本，不引入新的可译字符串。'''
        self.zoom_level_label.set_text(text)
        self.zoom_level_button.update_property(
            [Gtk.AccessibleProperty.DESCRIPTION], [text])

    def set_bottom_inset(self, inset):
        '''把底部的链接目标提示条上移，避开构建日志面板。

        inset 是面板可见高度；0 表示恢复默认贴底位置。
        '''
        self.target_bar_placeholder.set_margin_bottom(max(0, int(inset)))

    def set_diff_toggle_visible(self, enabled):
        '''启用/禁用审阅模式。非 LaTeX / 没有预览工具链时按钮置灰而不是
        消失，让「这份文档不支持」在界面上可见。'''
        self.mode_switch.set_review_enabled(bool(enabled))

    def set_diff_unread(self, unread):
        """显示/隐藏「有新改动」圆点。只表达事实，不承担计数。"""
        self.mode_switch.set_unread(bool(unread))

    def set_diff_refreshing(self, refreshing):
        self._diff_refreshing = bool(refreshing)
        self._update_diff_center_text()
        self.diff_refresh_button.set_sensitive(not refreshing)

    def set_diff_refresh_button_visible(self, visible):
        self.set_item_visible(self.diff_refresh_button, bool(visible))

    def set_diff_source_hint(self, text):
        '''设置来源说明（与计数合并显示，None/空串 = 无说明）。'''
        self._diff_source_text = text or ''
        self._update_diff_center_text()

    def set_diff_view_switch_visible(self, visible):
        self.set_item_visible(self.diff_view_switch, bool(visible))

    def set_diff_view_switch_sensitive(self, sensitive):
        for name in ('full', 'accepted'):
            toggle = self.diff_view_switch.get_toggle_by_name(name)
            if toggle is not None:
                toggle.set_enabled(bool(sensitive))

    def set_diff_view_mode(self, mode):
        '''把切换器拨到 full/accepted；未知名字不赋值（ToggleGroup 会报错）。'''
        if self.diff_view_switch.get_toggle_by_name(mode) is None:
            return
        self.diff_view_switch.set_active_name(mode)

    def set_diff_count(self, count, accepted=False):
        """显示"N 处改动 / N 处已接受"（与来源说明合并居中）。"""
        if not count:
            self._diff_count_text = ''
        elif accepted:
            self._diff_count_text = _('{} accepted').format(count)
        else:
            self._diff_count_text = _ngettext(
                '{} change', '{} changes', count).format(count)
        self._update_diff_center_text()

    def set_diff_nav_visible(self, visible):
        '''导航组跟着 diff 档走：只有正看着 diff PDF 且确有改动/可接受项时才给
        （否则一排 0/0 的死按钮只是占位）。'''
        self.set_item_visible(self.diff_nav_group, visible)

    def set_diff_nav_buttons_visible(self, visible):
        '''只控制右侧胶囊本体（批量接受按钮可独立于胶囊显示）。'''
        self.diff_nav.set_visible(bool(visible))

    def set_diff_accept_all(self, visible, label='', tooltip=''):
        '''上方批量接受按钮：仅图标，动作名与说明由 tooltip 承载。'''
        label = label or ''
        tooltip = tooltip or ''
        if label and tooltip:
            tooltip_text = '{} — {}'.format(label, tooltip)
        else:
            tooltip_text = label or tooltip
        self.diff_accept_all_button.set_tooltip_text(tooltip_text or None)
        self.diff_accept_all_button.update_property(
            [Gtk.AccessibleProperty.LABEL],
            [label or tooltip_text or _('Accept All')])
        if tooltip:
            self.diff_accept_all_button.update_property(
                [Gtk.AccessibleProperty.DESCRIPTION], [tooltip])
        self.diff_accept_all_button.set_visible(bool(visible))

    def set_diff_accept_all_handler(self, handler):
        self._on_diff_accept_all = handler

    def set_diff_nav_state(self, index, total, accepted_mode=False):
        '''index 0-based、total 为改动处数：更新三个悬浮按钮的禁用状态。

        两端不循环：审阅是有终点的线性过程，最后一处再点"下一处"跳回
        第一处会让人分不清"看完了"还是"又开始了"；当前位置的编号由 PDF
        上的改动角标表达，工具栏不再单列 "1/101" 计数。'''
        self.diff_accept_button.set_visible(not accepted_mode)
        if total <= 0:
            self.diff_nav_prev_button.set_sensitive(False)
            self.diff_nav_next_button.set_sensitive(False)
            self.diff_accept_button.set_sensitive(False)
            return
        self.diff_nav_prev_button.set_sensitive(index > 0)
        self.diff_nav_next_button.set_sensitive(index < total - 1)
        if not accepted_mode:
            self.diff_accept_button.set_sensitive(True)

    def set_diff_nav_handlers(self, previous, next_, accept=None):
        self._on_diff_nav_previous = previous
        self._on_diff_nav_next = next_
        if accept is not None:
            self._on_diff_accept_current = accept

    def _on_diff_nav_prev_clicked(self, button):
        if self._on_diff_nav_previous is not None:
            self._on_diff_nav_previous()

    def _on_diff_nav_next_clicked(self, button):
        if self._on_diff_nav_next is not None:
            self._on_diff_nav_next()
