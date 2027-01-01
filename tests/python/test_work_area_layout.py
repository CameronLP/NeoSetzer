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
# along with this program. If not, see <http://www.gnu.org/licenses/>.

'''Editor and PDF share one header bar and can change sides.'''

import builtins
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
builtins._ = getattr(builtins, '_', lambda message: message)

import gi
gi.require_version('Gtk', '4.0')
gi.require_version('Adw', '1')
from gi.repository import Adw, Gdk, GLib, Gtk

gtk_ready = False
try:
    gtk_ready = bool(Gtk.init_check()) and Gdk.Display.get_default() is not None
except Exception:
    gtk_ready = False

if gtk_ready:
    Adw.init()
    from setzer.widgets.split_resize_handle import SplitResizeHandle
    from setzer.workspace.workspace import Workspace
    from setzer.workspace.workspace_presenter import WorkspacePresenter
    from setzer.workspace.workspace_viewgtk import MainWindow


@unittest.skipUnless(gtk_ready, 'GTK display not available')
class PreviewPositionTest(unittest.TestCase):

    def setUp(self):
        split = Adw.OverlaySplitView()
        split.set_sidebar(Gtk.Box())
        split.set_content(Gtk.Box())
        split.set_sidebar_position(Gtk.PackType.END)
        self.window = SimpleNamespace(
            preview_split=split,
            preview_resize_handle=SplitResizeHandle(
                split, Gtk.PackType.END, 0.15, 0.85, inside_sidebar=True))

    def test_handle_stays_between_editor_and_pdf(self):
        handle = self.window.preview_resize_handle
        self.assertEqual(handle.get_halign(), Gtk.Align.START)
        self.assertFalse(handle._sidebar_at_start())

        MainWindow.set_preview_position(self.window, 'start')
        self.assertEqual(self.window.preview_split.get_sidebar_position(),
                         Gtk.PackType.START)
        self.assertEqual(handle.get_halign(), Gtk.Align.END)
        self.assertTrue(handle._sidebar_at_start())

        MainWindow.set_preview_position(self.window, 'end')
        self.assertEqual(handle.get_halign(), Gtk.Align.START)

    def test_left_sidebar_handle_is_unchanged(self):
        handle = SplitResizeHandle(
            self.window.preview_split, Gtk.PackType.START, 0.1, 0.45)
        self.assertEqual(handle.get_halign(), Gtk.Align.START)


@unittest.skipUnless(gtk_ready, 'GTK display not available')
class WindowButtonsTest(unittest.TestCase):

    def _update(self, presenting):
        import setzer.workspace.workspace_viewgtk as module
        window = SimpleNamespace(
            headerbar=SimpleNamespace(widget=Adw.HeaderBar()),
            mode_stack=None,
            preview_window_controls=SimpleNamespace(
                get_empty=lambda: False, set_visible=mock.Mock()),
            _schedule_left_collapse=lambda: None,
            _schedule_adaptive_widths=lambda: None)
        workspace = SimpleNamespace(
            is_preview_presentation=lambda: presenting)
        with mock.patch.object(module, 'ServiceLocator', SimpleNamespace(
                is_initialized=lambda: True,
                get_workspace=lambda: workspace)):
            MainWindow._on_panel_window_controls_changed(window)
        return window

    def test_buttons_stay_in_header_bar(self):
        window = self._update(presenting=False)
        self.assertTrue(window.headerbar.widget.get_show_end_title_buttons())
        window.preview_window_controls.set_visible.assert_called_with(False)

    def test_fullscreen_pdf_takes_the_buttons(self):
        window = self._update(presenting=True)
        self.assertFalse(window.headerbar.widget.get_show_end_title_buttons())
        window.preview_window_controls.set_visible.assert_called_with(True)


@unittest.skipUnless(gtk_ready, 'GTK display not available')
class WorkAreaViewTest(unittest.TestCase):
    '''Editor, split and PDF view, with real widgets and the real logic.'''

    def setUp(self):
        self.window = window = Adw.Window(default_width=900, default_height=500)
        window.document_stack = Gtk.Box()
        self.editor = Gtk.TextView(hexpand=True)
        window.document_stack.append(self.editor)
        window.sidebar_split = None
        window.preview_panel = Gtk.Button(label='PDF', hexpand=True)
        window.preview_panel.set_stale_text_in_log = lambda in_log: None
        window.preview_sidebar_overlay = Gtk.Overlay()
        window.preview_sidebar_overlay.set_child(window.preview_panel)
        split = window.preview_split = Adw.OverlaySplitView()
        split.set_pin_sidebar(True)
        split.set_content(window.document_stack)
        split.set_sidebar(window.preview_sidebar_overlay)
        window.preview_resize_handle = SplitResizeHandle(
            split, Gtk.PackType.END, 0.15, 0.85, inside_sidebar=True)
        window.preview_sidebar_overlay.add_overlay(window.preview_resize_handle)
        window.pdf_view_host = Gtk.Box()
        window.work_area_stack = Gtk.Stack()
        window.work_area_stack.add_named(split, 'split')
        window.work_area_stack.add_named(window.pdf_view_host, 'pdf')
        window.set_content(window.work_area_stack)
        window._schedule_left_collapse = lambda: None
        window._schedule_adaptive_widths = lambda: None
        window.is_pdf_view = lambda: MainWindow.is_pdf_view(window)
        window.set_pdf_view = lambda value: MainWindow.set_pdf_view(window, value)
        self.shown = []
        window.headerbar = SimpleNamespace(
            set_work_area_view=self.shown.append,
            set_split_available=lambda available: None)

        workspace = self.workspace = Workspace.__new__(Workspace)
        self.saved = {}
        workspace.show_preview = False
        workspace.preview_only = False
        workspace.preview_presentation = False
        workspace.preview_popped_out = False
        workspace._pane_state_transient = {'sidebar': False, 'preview': False}
        workspace.settings = SimpleNamespace(
            set_value=lambda section, item, value:
                self.saved.__setitem__(item, value))
        document = SimpleNamespace(
            view=SimpleNamespace(source_view=self.editor), preview=None)
        workspace.get_active_document = lambda: document
        workspace.get_preview_target_document = lambda: document

        presenter = self.presenter = WorkspacePresenter.__new__(
            WorkspacePresenter)
        presenter.workspace = workspace
        presenter.main_window = window
        presenter._restoring_pane_state = False
        presenter._pre_narrow_state = None
        presenter._schedule_presentation_zoom_refit = lambda: None
        presenter._preview_should_show = (
            lambda show, suppress_unbuilt=True: show)
        workspace.presenter = presenter
        workspace.add_change_code = (
            lambda code, *args: code == 'set_show_preview'
            and presenter.on_set_show_preview(workspace))
        split.connect('notify::collapsed',
                      presenter._on_split_collapsed_changed)
        window.connect('notify::focus-widget',
                       presenter._on_focus_widget_changed)
        workspace.set_work_area_view('editor')
        window.present()
        self.spin()

    def tearDown(self):
        self.window.destroy()

    def spin(self, milliseconds=60):
        loop = GLib.MainLoop()
        GLib.timeout_add(milliseconds, loop.quit)
        loop.run()

    def view(self):
        self.spin()
        name = self.window.work_area_stack.get_visible_child_name()
        shown = self.window.preview_split.get_show_sidebar()
        view = ('pdf' if name == 'pdf' else 'split' if shown else 'editor')
        self.assertEqual(self.shown[-1], view)
        # The panel is always reachable from the place that owns it.
        self.assertIs(self.window.preview_panel.get_parent(),
                      self.window.preview_sidebar_overlay)
        return view

    def test_switch_between_all_views(self):
        for view in ('split', 'pdf', 'editor', 'pdf', 'split', 'editor'):
            self.workspace.set_work_area_view(view)
            self.assertEqual(self.view(), view)
            self.assertEqual(self.saved.get('preview_only', False),
                             view == 'pdf')
            self.assertEqual(
                self.window.preview_resize_handle.get_visible(),
                view == 'split')

    def test_hiding_the_pdf_from_pdf_view_shows_the_editor(self):
        self.workspace.set_work_area_view('pdf')
        self.workspace.set_show_preview(False)
        self.assertEqual(self.view(), 'editor')
        self.workspace.set_show_preview(True)
        self.assertEqual(self.view(), 'split')

    def test_shortcut_shows_and_hides_the_pdf(self):
        self.workspace.main_window = self.window
        for view in ('split', 'editor', 'split'):
            self.workspace.toggle_preview()
            self.assertEqual(self.view(), view)
        self.workspace.set_work_area_view('pdf')
        self.workspace.toggle_preview()
        self.assertEqual(self.view(), 'editor')

    def test_focus_in_hidden_editor_reveals_it(self):
        self.workspace.set_work_area_view('pdf')
        self.assertEqual(self.view(), 'pdf')
        self.editor.grab_focus()
        self.assertEqual(self.view(), 'split')

    def test_narrow_window_shows_one_at_a_time(self):
        self.window.preview_split.set_collapsed(True)
        self.assertEqual(self.view(), 'editor')
        self.workspace.set_show_preview(True)
        self.assertEqual(self.view(), 'pdf')
        self.workspace.reveal_editor()
        self.assertEqual(self.view(), 'editor')

    def test_build_does_not_cover_editor_in_narrow_window(self):
        self.workspace.set_work_area_view('split')
        self.window.preview_split.set_collapsed(True)
        self.assertEqual(self.view(), 'editor')
        self.presenter.update_preview_visibility(False)
        self.assertEqual(self.view(), 'editor')

    def test_split_returns_when_window_is_wide_again(self):
        self.workspace.set_work_area_view('split')
        self.window.preview_split.set_collapsed(True)
        self.assertEqual(self.view(), 'editor')
        self.window.preview_split.set_collapsed(False)
        self.assertEqual(self.view(), 'split')

    def test_pdf_view_survives_resizing(self):
        self.workspace.set_work_area_view('pdf')
        for collapsed in (True, False):
            self.window.preview_split.set_collapsed(collapsed)
            self.assertEqual(self.view(), 'pdf')

    def test_pdf_chosen_in_narrow_window_stays(self):
        self.window.preview_split.set_collapsed(True)
        self.workspace.set_work_area_view('pdf')
        self.window.preview_split.set_collapsed(False)
        self.assertEqual(self.view(), 'pdf')


@unittest.skipUnless(gtk_ready, 'GTK display not available')
class ShowLineInPdfTest(unittest.TestCase):

    def setUp(self):
        self.pdf_view = True
        self.workspace = Workspace.__new__(Workspace)
        self.presenter = mock.Mock()
        self.presenter.get_mode.return_value = 'snippet'
        self.workspace.main_window = SimpleNamespace(
            is_pdf_view=lambda: self.pdf_view,
            preview_panel=SimpleNamespace(presenter=self.presenter))
        self.target = mock.Mock()
        self.target.preview.can_forward_sync_diff.return_value = False
        self.sync = self.target.build_system.forward_sync_to_line
        self.workspace.get_preview_target_document = lambda: self.target
        buffer = Gtk.TextBuffer()
        buffer.set_text('a\n\\section{One}\nb')
        self.document = SimpleNamespace(
            get_filename=lambda: '/home/user/a.tex', source_buffer=buffer)

    def test_open_file(self):
        self.assertTrue(
            self.workspace.show_line_in_pdf(self.document, 1))
        self.sync.assert_called_once_with(
            '/home/user/a.tex', 2, '\\section{One}')
        self.presenter.set_mode.assert_called_once_with('pdf')

    def test_text_is_used_when_the_editor_is_visible_or_no_sync(self):
        self.pdf_view = False
        self.assertFalse(
            self.workspace.show_line_in_pdf(self.document, 1))
        self.pdf_view = True
        self.target.build_system.can_forward_sync.return_value = False
        self.assertFalse(
            self.workspace.show_line_in_pdf(self.document, 1))
        self.sync.assert_not_called()

    def test_changes_view_uses_its_own_pdf(self):
        self.target.preview.can_forward_sync_diff.return_value = True
        self.assertTrue(
            self.workspace.show_line_in_pdf(self.document, 1))
        self.target.preview.forward_sync_diff.assert_called_once_with(
            self.document, cursor_line=2)
        self.sync.assert_not_called()


@unittest.skipUnless(gtk_ready, 'GTK display not available')
class ViewSwitchTest(unittest.TestCase):

    def setUp(self):
        from setzer.workspace.headerbar.headerbar_viewgtk import HeaderBar
        self.bar = HeaderBar.__new__(HeaderBar)
        self.bar.view_switch = Adw.ToggleGroup()
        self.bar._split_available = None
        self.bar.view_names_shown = False
        self.bar.syncing_view_switch = False
        self.bar.set_split_available(True)
        self.requests = []
        self.bar.view_switch.connect('notify::active-name', self._changed)

    def _changed(self, switch, pspec):
        if not self.bar.syncing_view_switch:
            self.requests.append(switch.get_active_name())

    def names(self):
        switch = self.bar.view_switch
        return [switch.get_toggle(index).get_name()
                for index in range(switch.get_n_toggles())]

    def test_build_is_beside_the_sidebar_button(self):
        source = (ROOT / 'setzer/workspace/headerbar/headerbar_viewgtk.py'
                  ).read_text(encoding='utf-8')
        order = [line.strip() for line in source.splitlines()
                 if 'self.widget.pack_' in line]
        self.assertEqual(order[:2], [
            'self.widget.pack_start(self.sidebar_toggle)',
            'self.widget.pack_start(self.build_wrapper)'])
        self.assertEqual(order[-2:], [
            'self.widget.pack_end(self.menu_slot)',
            'self.widget.pack_end(self.view_switch)'])

    def test_narrow_window_has_no_split(self):
        self.bar.set_work_area_view('split')
        self.bar.set_split_available(False)
        self.assertEqual(self.names(), ['editor', 'pdf'])
        self.assertEqual(self.bar.view_switch.get_active_name(), 'editor')
        self.bar.set_split_available(True)
        self.assertEqual(self.names(), ['editor', 'split', 'pdf'])

    def test_names_in_a_wide_window(self):
        self.bar.set_work_area_view('split')
        self.bar.set_view_names_shown(True)
        switch = self.bar.view_switch
        self.assertEqual(
            [switch.get_toggle(index).get_child().get_label()
             for index in range(switch.get_n_toggles())],
            ['Editor', 'Split', 'PDF'])
        self.assertEqual(switch.get_active_name(), 'split')
        self.bar.set_view_names_shown(False)
        self.assertEqual(switch.get_toggle(0).get_icon_name(),
                         'view-editor-symbolic')
        self.assertEqual(switch.get_active_name(), 'split')
        self.assertEqual(self.requests, [])

    def test_names_and_path_follow_the_window_width(self):
        from setzer.workspace.workspace_viewgtk import MainWindow
        state = SimpleNamespace(width=1400, collapsed=False)
        window = SimpleNamespace(
            get_width=lambda: state.width,
            preview_split=SimpleNamespace(
                get_collapsed=lambda: state.collapsed),
            headerbar=self.bar)
        hidden = []
        self.bar.set_path_hidden = hidden.append

        def shown(width, collapsed=False):
            state.width, state.collapsed = width, collapsed
            MainWindow._update_headerbar_labels(window)
            return self.bar.view_names_shown

        self.assertTrue(shown(1400))
        # It does not jump back and forth at the limit.
        self.assertTrue(shown(1240))
        self.assertFalse(shown(1200))
        self.assertFalse(shown(1240))
        self.assertFalse(shown(600, collapsed=True))
        self.assertEqual(hidden, [False, False, False, False, True])

    def test_only_the_user_asks_for_a_change(self):
        self.bar.set_work_area_view('pdf')
        self.bar.set_split_available(False)
        self.assertEqual(self.requests, [])
        self.assertEqual(self.bar.view_switch.get_active_name(), 'pdf')
        self.bar.view_switch.set_active_name('editor')
        self.assertEqual(self.requests, ['editor'])


if __name__ == '__main__':
    unittest.main()
