#!/usr/bin/env python3
# coding: utf-8

# Copyright (C) 2026-present Sam-Fic
# SPDX-License-Identifier: GPL-3.0-or-later

'''预览页头窄宽连续收敛的真实 GTK 回归测试。

历史缺陷：480px 最小窗口下，预览抽屉页头仍按整排按钮的自然宽度排列，
右侧 Gtk.WindowControls 的关闭按钮被裁出屏幕；AdwToastOverlay 同时报告
请求 498px、可用 470px。这里直接经 layout manager 的真实分配验证：

- 横向测量不把整排按钮反向写回侧栏/窗口；
- 窄于完整工具栏时收起低频操作，窗口按钮与模式切换始终完整；
- 放宽后恢复，且 presenter 的模式可见性不会被收敛状态覆盖；
- More 菜单动作仍驱动原按钮，Diff 导航有等价入口；
- 折叠抽屉时主窗口清除面板硬最小宽，inline 时使用核心宽度。
'''

import builtins
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))
builtins._ = getattr(builtins, '_', lambda message: message)

import gi
gi.require_version('Gtk', '4.0')
gi.require_version('Adw', '1')
from gi.repository import Adw, Gdk, GLib, Gtk

gtk_ready = False
try:
    Gtk.init()
    gtk_ready = Gdk.Display.get_default() is not None
except Exception:
    gtk_ready = False

if gtk_ready:
    Adw.init()
    from setzer.workspace.preview_panel.preview_panel_viewgtk import (
        PreviewPanelView)

WORKSPACE_VIEW = REPO / 'setzer/workspace/workspace_viewgtk.py'


def pump(ms=80):
    loop = GLib.MainLoop()
    GLib.timeout_add(ms, loop.quit)
    loop.run()


def pump_until(predicate, limit=1000):
    context = GLib.MainContext.default()
    for _ in range(limit):
        context.iteration(False)
        if predicate():
            return True
        time.sleep(0.002)
    return False


@unittest.skipUnless(gtk_ready, 'GTK display not available')
class PreviewToolbarNarrowReflowTest(unittest.TestCase):

    def setUp(self):
        # 这些用例按 100% 逻辑像素写死宽度阈值（480/420/900）；真实高 DPI
        # 桌面上 UIZoomManager 会自动放大 Python 侧 margin/spacing，先把有效
        # 倍率固定为 1，避免测试随运行机器缩放比例漂移。
        from setzer.app.ui_zoom import UIZoomManager
        self._saved_zoom_state = (
            UIZoomManager.zoom_level, UIZoomManager.system_scale,
            UIZoomManager._explicit_init, UIZoomManager._dpi_ready,
            UIZoomManager._level_restored)
        UIZoomManager.zoom_level = 1.0
        UIZoomManager.system_scale = 1.0
        UIZoomManager._explicit_init = True
        UIZoomManager._dpi_ready = True
        UIZoomManager._level_restored = True

        def restore_zoom_state():
            UIZoomManager.zoom_level = self._saved_zoom_state[0]
            UIZoomManager.system_scale = self._saved_zoom_state[1]
            UIZoomManager._explicit_init = self._saved_zoom_state[2]
            UIZoomManager._dpi_ready = self._saved_zoom_state[3]
            UIZoomManager._level_restored = self._saved_zoom_state[4]

        self.addCleanup(restore_zoom_state)
        self.window = Gtk.Window()
        self.holder = Gtk.Fixed()
        self.panel = PreviewPanelView()
        self.panel.paging_of_label.set_text('of 120')
        self.panel.page_spin.set_visible(True)
        self.panel.set_item_visible(self.panel.paging_of_label, True)
        for widget in self.panel.zoom_widgets():
            self.panel.set_item_visible(widget, True)
        self.controls = Gtk.WindowControls(side=Gtk.PackType.END)
        self.controls.set_visible(True)
        self.panel.toolbar.append(self.controls)
        self.holder.put(self.panel, 0, 0)
        self.window.set_child(self.holder)
        self.window.present()
        pump(120)
        self.addCleanup(self.window.destroy)

    def _set_width(self, width):
        self.panel.set_size_request(width, -1)
        self.assertTrue(
            pump_until(lambda: self.panel.toolbar.get_width() == width),
            '工具栏未分配到请求宽度：%s / %s'
            % (width, self.panel.toolbar.get_width()))
        pump(60)

    def _allocation_right(self, widget):
        allocation = widget.get_allocation()
        return allocation.x + allocation.width

    def test_narrow_width_keeps_window_controls_inside_toolbar(self):
        # 360 只放得下核心控件，窗口按钮必须仍完整落在工具栏内。
        self._set_width(360)
        content_width = self.panel.toolbar.get_width()
        self.assertLess(self.controls.get_allocation().width, 200)
        self.assertLessEqual(self._allocation_right(self.controls),
                             content_width)
        self.assertTrue(self.controls.get_visible())
        self.assertTrue(self.panel.mode_switch.get_visible())
        self.assertTrue(self.panel.zoom_level_button.get_visible())
        self.assertTrue(self.panel.more_button.get_visible())
        self.assertFalse(self.panel.detach_button.get_visible())
        self.assertFalse(self.panel.area_select_toggle.get_visible())

    def _shown(self, *names):
        return [getattr(self.panel, name).get_visible() for name in names]

    def _width_for(self, *hidden):
        '''Just enough room for everything but these.'''
        panel = self.panel
        # 20: _TOOLBAR_HORIZONTAL_PADDING at 100% zoom
        return (panel._required_width({getattr(panel, n) for n in hidden})
                + panel._REFLOW_HYSTERESIS + 20)

    def test_zoom_buttons_go_first_and_together(self):
        zoom = ('zoom_out_button', 'zoom_in_button')
        others = ('zoom_level_button', 'search_button', 'more_button')
        self._set_width(900)
        self.assertEqual(self._shown(*zoom, *others), [True] * 5)
        self._set_width(self._width_for(*zoom, *self.panel._MENU_ONLY))
        self.assertEqual(self._shown(*zoom), [False] * 2)
        self.assertEqual(self._shown(*others), [True] * 3)

    def test_page_number_goes_last(self):
        hidden = ('zoom_out_button', 'zoom_in_button', 'search_button',
                  *self.panel._MENU_ONLY)
        self._set_width(self._width_for(*hidden))
        self.assertEqual(self._shown(*hidden), [False] * 6)
        self.assertEqual(
            self._shown('page_indicator', 'zoom_level_button', 'more_button'),
            [True] * 3)
        self._set_width(360)
        self.assertFalse(self.panel.page_indicator.get_visible())

    def test_page_and_zoom_are_in_the_middle(self):
        self._set_width(900)
        pump(60)
        left = self.panel.page_indicator.get_allocation().x
        right = self._allocation_right(self.panel.zoom_in_button)
        content = self.panel.toolbar.get_width() - 20
        self.assertAlmostEqual((left + right) / 2, content / 2, delta=12)

    def test_rare_tools_are_always_in_the_menu(self):
        for width in (1200, 900, 360):
            self._set_width(width)
            self.assertEqual(
                self._shown(*self.panel._MENU_ONLY, 'more_button'),
                [False, False, False, True])
        model = self.panel.more_button.get_menu_model()
        actions = [model.get_item_attribute_value(
            index, 'action', GLib.VariantType.new('s')).get_string()
            for index in range(model.get_n_items())]
        self.assertEqual(actions, ['preview-panel.' + name for name in (
            'search', 'magnifier', 'area-select', 'detach')])

    def test_exit_button_of_the_fullscreen_mode_never_collapses(self):
        button = self.panel.presentation_button
        self.assertFalse(button.get_visible())
        button.set_visible(True)
        self._set_width(360)
        self.assertTrue(button.get_mapped())

    def test_buttons_without_pdf(self):
        '''没有 PDF 时没有缩放；全屏中必须保留退出按钮。'''
        from setzer.workspace.preview_panel.preview_panel_presenter import (
            PreviewPanelPresenter)
        presenter = PreviewPanelPresenter.__new__(PreviewPanelPresenter)
        presenter.view = self.panel
        presenter.document = None
        presenter.workspace = mock.Mock()
        presenter.workspace.is_preview_popped_out.return_value = False
        for name in ('_sync_target_document', '_sync_area_tool',
                     '_sync_diff_navigator'):
            setattr(presenter, name, mock.Mock())
        self._set_width(900)
        for mode in ('pdf', 'diff', 'snippet'):
            for presenting in (False, True):
                with self.subTest(mode=mode, presenting=presenting):
                    presenter.mode = mode
                    presenter.workspace.is_preview_presentation.return_value = (
                        presenting)
                    presenter.update_buttons()
                    for widget in self.panel.zoom_widgets():
                        self.assertFalse(widget.get_visible())
                    button = self.panel.presentation_button
                    self.assertEqual(button.get_visible(), presenting)
                    self.assertTrue(not presenting or button.get_sensitive())

    def test_modes_first_tools_last(self):
        '''The row continues the editor's toolbar: the modes come first, so
        that no tool of the PDF is next to the editor's search button.'''
        children = self.panel._toolbar_children()
        self.assertEqual(children, [
            self.panel.mode_switch,
            self.panel.diff_view_switch, self.panel.diff_refresh_button,
            self.panel.center_spacer,
            self.panel.diff_count_label,
            self.panel.page_indicator, self.panel.zoom_out_button,
            self.panel.zoom_level_button, self.panel.zoom_in_button,
            self.panel.end_spacer, self.panel.search_button,
            self.panel.magnifier_toggle, self.panel.area_select_toggle,
            self.panel.detach_button, self.panel.more_button,
            self.panel.presentation_button, self.controls])

    def test_link_address_is_above_the_log(self):
        from setzer.document.preview.preview_viewgtk import TargetBarRevealer
        self._set_width(500)
        pump(60)
        page = self.panel.stack.get_height()
        revealer = TargetBarRevealer()
        label = Gtk.Label(label='https://example.org/' + 'a' * 300)
        label.set_ellipsize(3)
        revealer.set_child(label)
        bar = self.panel.target_bar_placeholder
        bar.append(revealer)
        self.panel.set_bottom_inset(50)
        revealer._set_progress(1.0)
        pump(60)
        height = label.measure(Gtk.Orientation.VERTICAL, -1)[1]
        self.assertGreater(height, 0)
        bounds = bar.compute_bounds(self.panel.stack_overlay)[1]
        self.assertEqual(
            round(bounds.get_y() + bounds.get_height()),
            self.panel.stack_overlay.get_height() - 50)
        self.assertEqual(round(bounds.get_height()), height)
        # The page keeps its size and the link below keeps the pointer.
        self.assertEqual(self.panel.stack.get_height(), page)
        self.assertFalse(bar.get_can_target())

    def _page_top(self):
        return self.panel.content_frame.compute_bounds(self.panel)[1].get_y()

    def test_old_pdf_banner_is_between_toolbar_and_page(self):
        self._set_width(360)
        minimum = self.panel.measure(Gtk.Orientation.HORIZONTAL, -1)[0]
        top = self._page_top()
        banner = self.panel.stale_banner
        self.assertFalse(banner.get_revealed())
        self.assertIs(banner.get_prev_sibling(), self.panel.toolbar_handle)
        self.assertIs(banner.get_next_sibling(), self.panel.content_frame)
        banner.set_revealed(True)
        self.assertTrue(pump_until(lambda: self._page_top() > top + 20))
        self.assertEqual(
            self.panel.measure(Gtk.Orientation.HORIZONTAL, -1)[0], minimum)

    def test_page_number_visibility_follows_its_children(self):
        self._set_width(900)
        self.assertTrue(self.panel.page_indicator.get_visible())
        self.panel.set_item_visible(self.panel.paging_of_label, False)
        self.panel.page_spin.set_visible(False)
        self.assertTrue(pump_until(
            lambda: not self.panel.page_indicator.get_visible()))
        self.panel.page_spin.set_visible(True)
        self.assertTrue(pump_until(
            lambda: self.panel.page_indicator.get_visible()))

    def test_wide_width_restores_overflow_items(self):
        self._set_width(360)
        self.assertFalse(self.panel.search_button.get_visible())
        self._set_width(900)
        self.assertTrue(self.panel.search_button.get_visible())

    def test_presenter_hidden_item_stays_hidden_after_reflow(self):
        self._set_width(430)
        self.panel.set_item_visible(self.panel.search_button, False)
        self._set_width(900)
        self.assertFalse(self.panel.search_button.get_visible())
        self.panel.set_item_visible(self.panel.search_button, True)
        self.assertTrue(self.panel.search_button.get_visible())

    def test_overflow_action_drives_original_button(self):
        self._set_width(360)
        button = self.panel.detach_button
        clicks = []
        button.connect('clicked', lambda source: clicks.append(source))
        self.assertFalse(button.get_visible())
        action = self.panel._menu_actions.get('detach')
        self.assertIsNotNone(action)
        action.activate(None)
        self.assertEqual(clicks, [button])

    def test_diff_navigation_stays_out_of_toolbar_and_overflow(self):
        self.assertIs(self.panel.diff_nav_group.get_parent(),
                      self.panel.stack_overlay)
        # 工具栏里不再有 diff 导航；它不该被折进 More 菜单。
        self.assertNotIn(self.panel.diff_nav_group,
                         self.panel._toolbar_children())
        self.assertNotIn(self.panel.diff_nav_group,
                         self.panel._reflow_widgets())
        self.panel.set_diff_nav_state(1, 9)
        self.panel.set_diff_nav_visible(True)
        self._set_width(430)
        pump(80)
        model = self.panel.more_button.get_menu_model()
        if model is None:
            return
        label_type = GLib.VariantType.new('s')
        for index in range(model.get_n_items()):
            label = model.get_item_attribute_value(index, 'label', label_type)
            if label is not None:
                self.assertNotEqual(
                    label.get_string(), 'Review Changes Since the Baseline')

    def test_horizontal_measure_does_not_request_full_toolbar(self):
        minimum, natural = self.panel.toolbar.measure(
            Gtk.Orientation.HORIZONTAL, -1)[:2]
        self.assertEqual((minimum, natural), (0, 0))
        self.assertLess(self.panel.core_minimum_width(), 400)


class WorkspaceWidthWiringTest(unittest.TestCase):

    def test_collapsed_drawer_clears_panel_size_request(self):
        source = WORKSPACE_VIEW.read_text(encoding='utf-8')
        start = source.index('def _refresh_adaptive_widths')
        end = source.index('def _update_left_collapse', start)
        block = source[start:end]
        self.assertIn('self.preview_split.get_collapsed()', block)
        self.assertIn('self.preview_panel.set_size_request(-1, -1)', block)
        self.assertIn('self.preview_panel.core_minimum_width()', block)

    def test_threshold_does_not_include_window_controls(self):
        '''窗口按钮留在横跨两列的标题栏里，不占预览工具栏的宽度。'''
        source = WORKSPACE_VIEW.read_text(encoding='utf-8')
        start = source.index('def _measure_panel_threshold_width')
        end = source.index('def _measure_toolbar_width', start)
        block = source[start:end]
        self.assertNotIn('self.preview_window_controls', block)


if __name__ == '__main__':
    unittest.main()
