#!/usr/bin/env python3
# coding: utf-8

# Copyright (C) 2026-present Sam-Fic
# SPDX-License-Identifier: GPL-3.0-or-later

'''PDF diff 改动的编号角标（当前项正常着色，其余 dim）。

与 AI 批注角标共用同一套 pill 几何、尺寸常量与碰撞避让算法；每个改动块
一个可点击角标，编号取 compare 的改动号 n（与详情弹窗标题、排版裁剪
请求一致）。点击角标走导航的同一条路径 jump_to_diff_change(index)：
居中目标、设为当前项，当前项角标去掉压暗 class，其余保持 dim。
'''

import gi
gi.require_version('Gtk', '4.0')
from gi.repository import GLib, Gtk

from setzer.document.ai_annotations.annotation_badge import BADGE_HEIGHT
from setzer.document.preview import annotation_geometry


_DIMMED_CLASS = 'diff-badge-dimmed'
_HOVERED_CLASS = 'diff-badge-hovered'
# With more changes than this on a page, the numbers would cover the text:
# only the current one and the one under the pointer are shown there.
_CROWDED_PAGE = 12


def badge_entry(rectangle, index):
    '''单个可见 diff 矩形 → 角标描述（纯数据，便于无界面测试）。

    - 文本用 compare 改动号 n（与弹窗标题一致）；缺失时退回可见下标 + 1。
    - 锚点取矩形左上角（未旋转 top-down points），与 AI 批注角标同一锚点。
    - page 从 1-based 转 0-based，与 annotation_geometry.layout_badges 对齐。
    '''
    change_n = rectangle.get('n')
    text = str(change_n) if change_n is not None else str(index + 1)
    key = rectangle.get('block_id')
    if not key:
        key = ('n', change_n) if change_n is not None else ('idx', index)
    page = rectangle.get('page')
    if not isinstance(page, int) or isinstance(page, bool) or page < 1:
        page = 1
    return {
        'key': key,
        'text': text,
        'index': index,
        'page': page - 1,
        'rect': (rectangle['h'], rectangle['v'] - rectangle['height']),
    }


class PreviewDiffBadges(object):
    '''每个 Preview 一个：把当前可见改动布置成画布 overlay 角标。

    Only the pages around the viewport have badges. A large diff has hundreds
    of changes, and a button for each made every zoom step, every accepted
    change and every scrolled frame slower.
    '''

    def __init__(self, preview):
        self.preview = preview
        self._buttons = dict()
        # Hidden buttons of pages that scrolled away, ready for the next page.
        self._spare_buttons = list()
        self._page_range = None
        # A visible page has too many changes to show every number.
        self._crowded = False
        self._index_by_button = dict()
        self._hit_markers = list()
        self._hover_index = None
        self._sync_idle_id = None
        self._shutdown = False

        preview.connect('diff_state_changed', self.on_diff_state_changed)
        preview.connect('diff_position_changed', self.on_diff_position_changed)
        preview.connect('layout_changed', self.on_layout_changed)
        preview.connect('pdf_changed', self.on_layout_changed)
        self._size_callback = self.on_layout_changed
        preview.view.content.connect('size_changed', self._size_callback)
        preview.view.content.connect(
            'scrolling_offset_changed', self.on_scrolling_offset_changed)
        self._schedule_sync()

    # ---- 信号入口 ----

    def on_diff_state_changed(self, *arguments):
        self._schedule_sync()

    def on_layout_changed(self, *arguments):
        self._schedule_sync()

    def on_scrolling_offset_changed(self, *arguments):
        if (self._page_range is None or self._sync_idle_id is not None
                or self.preview.layout is None):
            return
        first, last = self._pages_around_viewport(margin=0)
        if first < self._page_range[0] or last > self._page_range[1]:
            # Before the next redraw, so a jump never shows a bare page.
            self._schedule_sync(GLib.PRIORITY_HIGH_IDLE)

    def on_diff_position_changed(self, *arguments):
        # 位置变化只切角标明暗，不重新测量/排版。
        self._update_current_states()
        if self._crowded:
            self._schedule_sync(GLib.PRIORITY_HIGH_IDLE)

    # ---- 同步 ----

    def _schedule_sync(self, priority=GLib.PRIORITY_DEFAULT_IDLE):
        if self._shutdown or self._sync_idle_id is not None:
            return
        self._sync_idle_id = GLib.idle_add(self._sync_idle, priority=priority)

    def _pages_around_viewport(self, margin=1):
        '''First and last page (0-based) within ``margin`` viewports.'''
        content = self.preview.view.content
        layout = self.preview.layout
        top = content.scrolling_offset_y
        extra = margin * content.height
        last_page = len(self.preview.page_sizes) - 1
        first = layout.get_page_by_offset(max(top - extra, 0)) - 1
        last = layout.get_page_by_offset(top + content.height + extra) - 1
        first = min(max(first, 0), last_page)
        return first, min(max(last, first), last_page)

    def _sync_idle(self):
        self._sync_idle_id = None
        if not self._shutdown:
            self._sync()
        return False

    def _sync(self):
        preview = self.preview
        if self._shutdown:
            return
        if not getattr(preview, 'showing_diff_pdf', False):
            self._clear_buttons()
            return
        visible = preview.visible_diff_rectangles()
        self._visible_total = len(visible)
        layout = getattr(preview, 'layout', None)
        page_sizes = getattr(preview, 'page_sizes', None)
        if not visible or layout is None or not page_sizes:
            self._clear_buttons()
            return

        self._page_range = first_page, last_page = self._pages_around_viewport()
        entries = [entry for entry in map(badge_entry, visible,
                                          range(len(visible)))
                   if first_page <= entry['page'] <= last_page]
        entries = self._without_crowd(entries, visible)
        current_keys = {entry['key'] for entry in entries}
        for key in list(self._buttons):
            if key not in current_keys:
                button = self._buttons.pop(key)
                button.set_visible(False)
                button.remove_css_class(_HOVERED_CLASS)
                self._spare_buttons.append(button)

        prepared = []
        # The digits all have the same width, so the length decides the size.
        sizes = dict()
        for entry in entries:
            key = entry['key']
            text = entry['text']
            rectangle = visible[entry['index']]
            button = self._buttons.get(key)
            if button is None and self._spare_buttons:
                button = self._buttons[key] = self._spare_buttons.pop()
            if button is None:
                button = Gtk.Button(label=text)
                button.add_css_class('preview-diff-badge')
                button.add_css_class('numeric')
                button.set_can_focus(False)
                # 画布 overlay 的 Fixed 定位层整体 can_target=False，子按钮
                # 不参与拾取；点击命中由 PreviewController 在 drawing area
                # 的按下事件里命中测试（与 AI 批注角标同一路径）。
                button.set_can_target(False)
                preview.view.content.add_overlay_widget(button)
                self._buttons[key] = button
                self._name_button(button, text)
            elif button.get_label() != text:
                button.set_label(text)
                self._name_button(button, text)
            # A hidden button measures as 0.
            button.set_visible(True)
            undecided = getattr(preview, 'diff_undecided_blocks', None) or ()
            is_undecided = rectangle.get('block_id') in undecided
            if is_undecided:
                button.add_css_class('undecided-badge')
            else:
                button.remove_css_class('undecided-badge')
            kind = (len(text), is_undecided)
            if kind not in sizes:
                sizes[kind] = self._measure_badge(button)
            natural_width, natural_height = sizes[kind]
            prepared.append({
                'key': key,
                'button': button,
                'index': entry['index'],
                'page': entry['page'],
                'rect': entry['rect'],
                'badge_size': (max(BADGE_HEIGHT, natural_width),
                               max(BADGE_HEIGHT, natural_height)),
            })

        laid_out = annotation_geometry.layout_badges(
            prepared, page_sizes,
            getattr(preview, 'rotation', 0), layout.scale_factor)
        margin = layout.get_horizontal_margin(
            preview.view.get_viewport_width())
        positioned = set()
        self._index_by_button = dict()
        self._hit_markers = list()
        for marker in laid_out:
            page_top = layout.get_page_top(marker['page'])
            if page_top is None:
                continue
            left, top, width, height = marker['badge_rect']
            button = marker['button']
            preview.view.content.move_overlay_widget(
                button, margin + left, page_top + top)
            button.set_visible(True)
            self._index_by_button[button] = marker['index']
            self._hit_markers.append({
                'index': marker['index'],
                'text': button.get_label(),
                'canvas_rect': (margin + left, page_top + top, width, height),
            })
            positioned.add(marker['key'])
        for key, button in self._buttons.items():
            if key not in positioned:
                button.set_visible(False)
        self._update_current_states()
        self._update_hovered_states()

    def _without_crowd(self, entries, visible):
        '''Drop the numbers of crowded pages, except the ones that matter.'''
        counts = dict()
        for entry in entries:
            counts[entry['page']] = counts.get(entry['page'], 0) + 1
        self._crowded = any(count > _CROWDED_PAGE for count in counts.values())
        if not self._crowded:
            return entries
        undecided = getattr(self.preview, 'diff_undecided_blocks', None) or ()
        wanted = {self._current_index(), self._hover_index}
        return [entry for entry in entries
                if counts[entry['page']] <= _CROWDED_PAGE
                or entry['index'] in wanted
                or visible[entry['index']].get('block_id') in undecided]

    def _current_index(self):
        total = getattr(self, '_visible_total', None)
        if total is None:
            total = len(self._index_by_button)
        index = getattr(self.preview, 'diff_change_index', None)
        if not isinstance(index, int) or not 0 <= index < total:
            index = 0 if total else None
        return index

    def _name_button(self, button, text):
        label = _('Change {}').format(text)
        button.set_tooltip_text(label)
        button.update_property([Gtk.AccessibleProperty.LABEL], [label])

    def _measure_badge(self, button):
        width = button.measure(Gtk.Orientation.HORIZONTAL, -1)[1]
        height = button.measure(Gtk.Orientation.VERTICAL, -1)[3]
        return width, height

    def _update_current_states(self):
        index = self._current_index()
        for button, position in self._index_by_button.items():
            if position == index:
                button.remove_css_class(_DIMMED_CLASS)
            else:
                button.add_css_class(_DIMMED_CLASS)

    def set_hovered(self, index):
        '''控制器悬停反馈：角标层 can_target=False 收不到 CSS :hover，
        由命中测试显式切换悬停样式。'''
        if index == self._hover_index:
            return
        self._hover_index = index
        self._update_hovered_states()
        if self._crowded:
            self._schedule_sync(GLib.PRIORITY_HIGH_IDLE)

    def _update_hovered_states(self):
        index = self._hover_index
        for button, position in self._index_by_button.items():
            if position == index:
                button.add_css_class(_HOVERED_CLASS)
            else:
                button.remove_css_class(_HOVERED_CLASS)

    def hit_test(self, x_canvas, y_canvas):
        '''画布坐标命中角标：返回 marker dict（含 index / text），无命中 None。'''
        preview = self.preview
        if self._shutdown or not getattr(preview, 'showing_diff_pdf', False):
            return None
        for marker in reversed(self._hit_markers):
            left, top, width, height = marker['canvas_rect']
            if left <= x_canvas <= left + width and top <= y_canvas <= top + height:
                return marker
        return None

    def _clear_buttons(self):
        for button in [*self._buttons.values(), *self._spare_buttons]:
            if button.get_parent() is not None:
                button.unparent()
        self._buttons = dict()
        self._spare_buttons = list()
        self._page_range = None
        self._index_by_button = dict()
        self._hit_markers = list()
        self._hover_index = None
        self._visible_total = None

    def shutdown(self):
        if self._shutdown:
            return
        self._shutdown = True
        if self._sync_idle_id is not None:
            try:
                GLib.source_remove(self._sync_idle_id)
            except (TypeError, ValueError):
                pass
            self._sync_idle_id = None
        for signal, callback in (
                ('diff_state_changed', self.on_diff_state_changed),
                ('diff_position_changed', self.on_diff_position_changed),
                ('layout_changed', self.on_layout_changed),
                ('pdf_changed', self.on_layout_changed)):
            try:
                self.preview.disconnect(signal, callback)
            except (KeyError, TypeError, AttributeError):
                pass
        for signal, callback in (
                ('size_changed', self._size_callback),
                ('scrolling_offset_changed',
                 self.on_scrolling_offset_changed)):
            try:
                self.preview.view.content.disconnect(signal, callback)
            except (KeyError, TypeError, AttributeError):
                pass
        self._clear_buttons()