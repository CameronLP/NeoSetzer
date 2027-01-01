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
        # 页码胶囊移出工具栏后，480 宽已放得下全部工具按钮（见下一条）；
        # 更窄的 300 才触发收敛，窗口按钮必须仍完整落在工具栏内。
        self._set_width(300)
        content_width = self.panel.toolbar.get_width()
        self.assertLess(self.controls.get_allocation().width, 200)
        self.assertLessEqual(self._allocation_right(self.controls),
                             content_width)
        self.assertTrue(self.controls.get_visible())
        self.assertTrue(self.panel.mode_switch_overlay.get_visible())
        self.assertTrue(self.panel.page_spin.get_visible())
        self.assertTrue(self.panel.more_button.get_visible())
        self.assertFalse(self.panel.detach_button.get_visible())
        self.assertFalse(self.panel.area_select_toggle.get_visible())

    def test_min_window_width_fits_toolbar_without_overflow(self):
        # 页码不再占工具栏宽度：480px 最小窗口下不需要收进 More 菜单。
        self._set_width(480)
        self.assertFalse(self.panel.more_button.get_visible())
        self.assertTrue(self.panel.detach_button.get_visible())
        self.assertTrue(self.panel.magnifier_toggle.get_visible())
        self.assertTrue(self.controls.get_visible())

    def test_page_indicator_is_overlay_capsule_not_toolbar_child(self):
        self.assertIs(self.panel.page_indicator.get_parent(),
                      self.panel.stack_overlay)
        self.assertIs(self.panel.page_spin.get_parent(),
                      self.panel.page_indicator)
        self.assertIs(self.panel.paging_of_label.get_parent(),
                      self.panel.page_indicator)
        self.assertNotIn(self.panel.page_indicator,
                         self.panel._toolbar_children())
        self.assertNotIn(self.panel.paging_of_label,
                         self.panel._reflow_widgets())

    def test_zoom_capsule_order(self):
        button = self.panel.presentation_button
        self.assertIs(button.get_parent(), self.panel.zoom_controls)
        order = [self.panel.zoom_controls.get_first_child()]
        while order[-1].get_next_sibling() is not None:
            order.append(order[-1].get_next_sibling())
        self.assertEqual(order, [
            self.panel.magnifier_toggle, self.panel.zoom_out_button, self.panel.zoom_level_button,
            self.panel.zoom_in_button, self.panel.fit_width_button, button])
        self.assertNotIn(button, self.panel._reflow_widgets())
        # Only there to leave the fullscreen mode.
        self.assertFalse(button.get_visible())
        # 窄栏收起工具时，全屏按钮仍留在胶囊里。
        button.set_visible(True)
        self.panel.zoom_controls.set_visible(True)
        self._set_width(300)
        self.assertTrue(self.panel.more_button.get_visible())
        self.assertTrue(button.get_mapped())

    def test_capsule_minimum_width_does_not_depend_on_mode(self):
        self.panel.zoom_controls.set_visible(True)
        width = self.panel.zoom_capsule_minimum_width()
        self.assertGreater(width, 34 * 4)
        self.panel.presentation_button.set_visible(True)
        self.panel.fit_width_button.set_visible(False)
        self.panel.zoom_controls.set_visible(False)
        self.assertEqual(self.panel.zoom_capsule_minimum_width(), width)
        self.assertFalse(self.panel.zoom_controls.get_visible())
        self.assertFalse(self.panel.fit_width_button.get_visible())

    def test_zoom_capsule_stays_while_fullscreen_without_pdf(self):
        '''没有 PDF 时胶囊隐藏；全屏中必须保留，否则没有退出按钮。'''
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
        for mode in ('pdf', 'diff', 'snippet'):
            for presenting in (False, True):
                with self.subTest(mode=mode, presenting=presenting):
                    presenter.mode = mode
                    presenter.workspace.is_preview_presentation.return_value = (
                        presenting)
                    presenter.update_buttons()
                    self.assertEqual(
                        self.panel.zoom_controls.get_visible(), presenting)
                    self.assertEqual(
                        self.panel.presentation_button.get_visible(), presenting)
                    if presenting:
                        button = self.panel.presentation_button
                        self.assertTrue(button.get_visible())
                        self.assertTrue(button.get_sensitive())

    def test_modes_first_tools_last(self):
        '''The row continues the editor's toolbar: the modes come first, so
        that no tool of the PDF is next to the editor's search button.'''
        children = self.panel._toolbar_children()
        self.assertEqual(children, [
            self.panel.mode_switch_overlay,
            self.panel.diff_view_switch, self.panel.diff_refresh_button,
            self.panel.center_spacer, self.panel.stale_label,
            self.panel.diff_count_label, self.panel.search_button,
            self.panel.area_select_toggle,
            self.panel.detach_button, self.panel.more_button, self.controls])

    def test_link_address_is_above_the_log(self):
        from setzer.document.preview.preview_viewgtk import TargetBarRevealer
        self._set_width(500)
        self.panel.page_indicator.set_visible(True)
        self.panel.zoom_controls.set_visible(True)
        pump(60)
        page = self.panel.stack.get_height()
        floating = self.panel.zoom_controls.get_margin_bottom()
        revealer = TargetBarRevealer()
        label = Gtk.Label(label='https://example.org/' + 'a' * 300)
        label.set_ellipsize(3)
        revealer.set_child(label)
        bar = self.panel.target_bar_placeholder
        bar.append(revealer)
        revealer.set_progress_handler(self.panel.set_target_bar_progress)
        self.panel.set_zoom_controls_bottom_inset(50)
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
        for capsule in (self.panel.zoom_controls, self.panel.page_indicator):
            self.assertEqual(
                capsule.get_margin_bottom(), floating + 50 + height)
        revealer._set_progress(0.0)
        self.panel.set_zoom_controls_bottom_inset(0)
        self.assertEqual(self.panel.zoom_controls.get_margin_bottom(), floating)

    def test_stale_text_moves_to_the_log(self):
        self._set_width(700)
        minimum = self.panel.core_minimum_width()
        self.panel.stale_label.set_text('Old PDF')
        for in_log in (True, False):
            self.panel.set_stale_text_in_log(in_log)
            pump(60)
            self.assertEqual(self.panel.stale_label.get_visible(), not in_log)
            self.assertEqual(self.panel.center_spacer.get_visible(), in_log)
            self.assertEqual(self.panel.core_minimum_width(), minimum)
            # The tools stay at the end of the row.
            self.assertGreater(
                self.panel.area_select_toggle.get_allocation().x, 350)

    def test_capsule_visibility_follows_its_children(self):
        # 先给足够宽度，避免自然宽度很小触发窄宽让位。
        self._set_width(520)
        self.assertTrue(self.panel.page_indicator.get_visible())
        self.panel.set_item_visible(self.panel.paging_of_label, False)
        self.panel.page_spin.set_visible(False)
        self.assertTrue(pump_until(
            lambda: not self.panel.page_indicator.get_visible()))
        self.panel.page_spin.set_visible(True)
        self.assertTrue(pump_until(
            lambda: self.panel.page_indicator.get_visible()))

    def test_narrow_panel_compacts_then_suppresses_page_capsule(self):
        zoom_width, full_width, compact_width = (
            self.panel._measure_floating_widths())
        reserved = 18 + 18 + self.panel.FLOATING_CAPSULES_GAP
        inset = self.panel.FLOATING_OVERLAY_INSET
        padding = 20  # _TOOLBAR_HORIZONTAL_PADDING at 100% zoom
        full_min = zoom_width + full_width + reserved + inset - padding
        compact_min = zoom_width + compact_width + reserved + inset - padding

        self._set_width(int((compact_min + full_min) / 2))
        self.assertFalse(self.panel.paging_of_label.get_visible())
        self.assertTrue(self.panel.page_indicator.get_visible())

        self._set_width(compact_min - 15)
        self.assertFalse(self.panel.page_indicator.get_visible())

        self._set_width(full_min + 30)
        self.assertTrue(self.panel.paging_of_label.get_visible())
        self.assertTrue(self.panel.page_indicator.get_visible())

    def test_bottom_inset_moves_both_capsules_together(self):
        self.panel.set_zoom_controls_bottom_inset(40)
        self.assertEqual(self.panel.zoom_controls.get_margin_bottom(), 52)
        self.assertEqual(self.panel.page_indicator.get_margin_bottom(), 52)
        self.panel.set_zoom_controls_bottom_inset(0)
        self.assertEqual(self.panel.zoom_controls.get_margin_bottom(), 12)
        self.assertEqual(self.panel.page_indicator.get_margin_bottom(), 12)

    def test_page_runs_behind_the_floating_controls(self):
        # 胶囊浮在页面之上，不在面板底部留出空条。
        margin = self.panel.stack.get_margin_bottom()
        self.panel.zoom_controls.set_visible(True)
        pump(60)
        self.assertEqual(self.panel.stack_inset.get_margin_bottom(), 0)
        self.assertEqual(self.panel.stack.get_margin_bottom(), margin)
        # 最后一页之后的空白要盖过胶囊顶边。
        from setzer.document.preview.preview_layouter import (
            FLOATING_CONTROLS_CLEARANCE)
        self.assertGreaterEqual(
            FLOATING_CONTROLS_CLEARANCE,
            self.panel.ZOOM_CONTROLS_MARGIN
            + self.panel.zoom_controls.get_height())

    def test_wide_width_restores_overflow_items(self):
        self._set_width(300)
        self.assertTrue(self.panel.more_button.get_visible())
        self._set_width(900)
        self.assertFalse(self.panel.more_button.get_visible())
        self.assertTrue(self.panel.detach_button.get_visible())
        self.assertTrue(self.panel.magnifier_toggle.get_visible())

    def test_presenter_hidden_item_stays_hidden_after_reflow(self):
        self._set_width(430)
        self.panel.set_item_visible(self.panel.magnifier_toggle, False)
        self.assertFalse(self.panel.magnifier_toggle.get_visible())
        self._set_width(900)
        self.assertFalse(self.panel.magnifier_toggle.get_visible())
        self.panel.set_item_visible(self.panel.magnifier_toggle, True)
        self.assertTrue(self.panel.magnifier_toggle.get_visible())

    def test_overflow_action_drives_original_button(self):
        self._set_width(300)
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
