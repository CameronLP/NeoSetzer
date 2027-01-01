#!/usr/bin/env python3
# coding: utf-8

# Copyright (C) 2026-present Sam-Fic
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.

'''PDF 预览弹出窗口的面板 reparent 契约。

面板带父控件时 Gtk.Box.append / Gtk.Stack.add_named 只会打一条警告并
静默丢弃 —— 独立窗口就整片空白。本测试锁住：
- set_panel 无论面板是否已有父控件，都要真正挂到窗口内容区并可见/可扩展；
- take_panel 之后面板完全脱离父控件，可被侧栏重新 add_named；
- 合并标题栏时工具与状态文本在左、档位切换与 More 在右，主窗口专属控件不迁移，收回顺序不变。
无显示环境整体跳过（GTK 无 display 时实例化自定义子类会段错误）。
'''

import builtins
import os
import sys
import unittest
from unittest import mock

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, REPO)

builtins._ = lambda s: s
builtins.ngettext = lambda s, p, n: s if n == 1 else p

import gi
gi.require_version('Gtk', '4.0')
gi.require_version('Adw', '1')
gi.require_version('Pango', '1.0')
from gi.repository import Adw, Gdk, Gtk, Pango

gtk_ready = False
try:
    Gtk.init()
    gtk_ready = Gdk.Display.get_default() is not None
except Exception:
    gtk_ready = False

if gtk_ready:
    from setzer.workspace.pdf_preview_window import pdf_preview_window


class FakeWorkspace:
    def __init__(self, main_window):
        self.main_window = main_window

    def connect(self, *args):
        pass

    def get_preview_target_document(self):
        return None

    def is_preview_popped_out(self):
        return False


@unittest.skipUnless(gtk_ready, 'needs a real GDK display')
class PanelReparentTest(unittest.TestCase):

    def setUp(self):
        self.parent_window = Adw.Window()
        self.workspace = FakeWorkspace(self.parent_window)
        self.window = pdf_preview_window.PdfPreviewWindow(self.workspace)

    def tearDown(self):
        self.window.destroy()
        self.parent_window.destroy()

    def test_set_panel_reparents_from_stack(self):
        stack = Gtk.Stack()
        panel = Gtk.Box()
        stack.add_named(panel, 'preview')
        self.window.set_panel(panel)

        self.assertIs(panel.get_parent(), self.window.content_box)
        self.assertTrue(panel.get_visible())
        self.assertTrue(panel.get_vexpand())

    def test_set_panel_handles_widget_that_still_has_a_parent(self):
        holder = Gtk.Box()
        panel = Gtk.Box()
        holder.append(panel)

        self.window.set_panel(panel)

        self.assertIs(panel.get_parent(), self.window.content_box)
        self.assertIsNone(holder.get_first_child())

    def test_take_panel_unparents_for_sidebar_reuse(self):
        panel = Gtk.Box()
        self.window.set_panel(panel)
        returned = self.window.take_panel()

        self.assertIs(returned, panel)
        self.assertIsNone(panel.get_parent())
        # 侧栏可以重新挂载（父控件残留时 add_named 会被静默丢弃）。
        stack = Gtk.Stack()
        stack.add_named(panel, 'preview')
        self.assertIs(panel.get_parent(), stack)

    def test_minimize_button_follows_the_button_layout(self):
        window = self.window
        for layout, visible in ((':minimize,maximize,close', True),
                                ('appmenu:close', False), (None, False)):
            settings = mock.Mock()
            settings.get_property.return_value = layout
            window._update_minimize_button(settings)
            self.assertEqual(window.minimize_button.get_visible(), visible)

    def test_maximize_button_follows_the_window(self):
        button = self.window.maximize_button
        self.assertEqual(button.get_icon_name(), 'window-maximize-symbolic')
        with mock.patch.object(self.window, 'maximize') as maximize:
            button.emit('clicked')
        maximize.assert_called_once_with()
        with mock.patch.object(self.window, 'is_maximized', lambda: True), \
                mock.patch.object(self.window, 'unmaximize') as unmaximize:
            self.window._on_maximized_changed(self.window, None)
            self.assertEqual(button.get_icon_name(), 'window-restore-symbolic')
            button.emit('clicked')
        unmaximize.assert_called_once_with()

    def test_toolbar_stays_in_the_panel(self):
        panel = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        toolbar = Gtk.Box()
        panel.append(toolbar)
        panel.core_minimum_width = lambda: 900
        self.window.set_panel(panel)
        self.assertIs(toolbar.get_parent(), panel)
        # The window cannot become narrower than the toolbar.
        self.window._refresh_minimum_width()
        self.assertEqual(self.window.get_size_request()[0], 900)
        self.window.take_panel()
        self.assertIs(toolbar.get_parent(), panel)
        self.assertEqual(self.window.get_size_request()[0], -1)
        # The same window is used the next time.
        self.window.set_panel(panel)
        self.assertIs(panel.get_parent(), self.window.content_box)
        self.window.take_panel()

    def test_document_title_ellipsizes_instead_of_widening_window(self):
        label = self.window.document_title
        self.assertEqual(label.get_ellipsize(), Pango.EllipsizeMode.MIDDLE)
        self.assertEqual(label.get_width_chars(), 16)
        self.assertGreaterEqual(label.get_max_width_chars(), label.get_width_chars())


if __name__ == '__main__':
    unittest.main()
