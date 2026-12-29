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
from gi.repository import Gdk, Gtk, Pango
from setzer.app.ui_zoom import UIZoomManager
from setzer.helpers.ellipsize import ellipsize_middle
from setzer.workspace.sidebar.document_stats.stats_text import (
    format_number, format_texcount_missing_markup, share_widths)


class _ShareLayout(Gtk.LayoutManager):

    def do_get_request_mode(self, widget):
        return Gtk.SizeRequestMode.CONSTANT_SIZE

    def do_measure(self, widget, orientation, for_size):
        size = 0
        if orientation == Gtk.Orientation.VERTICAL:
            size = UIZoomManager.scale_px(6)
        return size, size, -1, -1

    def do_allocate(self, widget, width, height, baseline):
        gap = UIZoomManager.scale_px(2)
        widths = share_widths(
            widget.counts, width, gap, UIZoomManager.scale_px(3))
        x = 0
        for part, part_width in zip(widget.parts, widths):
            part.set_child_visible(part_width > 0)
            if part_width > 0:
                rectangle = Gdk.Rectangle()
                rectangle.x, rectangle.y = x, 0
                rectangle.width, rectangle.height = part_width, height
                part.size_allocate(rectangle, -1)
                x += part_width + gap


class ShareBar(Gtk.Box):
    '''Thin bar that shows how the words are split.

    The rows below it carry the same information as text.
    '''

    def __init__(self, names):
        Gtk.Box.__init__(self)
        self.set_layout_manager(_ShareLayout())
        self.counts = [0] * len(names)
        self.parts = []
        for name in names:
            part = Gtk.Box()
            part.add_css_class('stats-share')
            part.add_css_class(name)
            self.append(part)
            self.parts.append(part)

    def set_counts(self, counts):
        known = None not in counts and sum(counts) > 0
        if known:
            self.counts = list(counts)
            self.queue_allocate()
        self.set_visible(known)


class StatsGroup(Gtk.Box):
    '''Heading with a list of names and numbers.'''

    def __init__(self, title, rows, share=()):
        Gtk.Box.__init__(self, orientation=Gtk.Orientation.VERTICAL,
                         spacing=UIZoomManager.scale_px(6))
        self._shown = None

        self.heading = Gtk.Label(label=title)
        self.heading.set_xalign(0)
        self.heading.add_css_class('heading')
        ellipsize_middle(self.heading)
        self.append(self.heading)

        self.share = share
        self.share_bar = ShareBar(share)
        self.share_bar.set_visible(False)
        self.append(self.share_bar)

        self.list = Gtk.ListBox()
        self.list.set_selection_mode(Gtk.SelectionMode.NONE)
        self.list.add_css_class('boxed-list')
        self.list.add_css_class('compact-rows')
        self.append(self.list)

        self.rows = dict()
        self.numbers = dict()
        for name, label in rows:
            number = Gtk.Label()
            number.add_css_class('numeric')
            row = self._create_row(
                label, number, name if name in share else None)
            self.list.append(row)
            self.rows[name] = row
            self.numbers[name] = number
        self.set_visible(False)

    @staticmethod
    def _create_row(name, number, share_class):
        # Adw.ActionRow is at least 50px high, too much for this many rows.
        label = Gtk.Label(label=name)
        label.set_xalign(0)
        label.set_hexpand(True)
        label.set_wrap(True)
        label.set_wrap_mode(Pango.WrapMode.WORD_CHAR)

        box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL,
                      spacing=UIZoomManager.scale_px(12))
        box.set_margin_top(UIZoomManager.scale_px(6))
        box.set_margin_bottom(UIZoomManager.scale_px(6))
        box.set_margin_start(UIZoomManager.scale_px(12))
        box.set_margin_end(UIZoomManager.scale_px(12))
        if share_class is not None:
            dot = Gtk.Box()
            dot.set_valign(Gtk.Align.CENTER)
            dot.set_size_request(UIZoomManager.scale_px(8), UIZoomManager.scale_px(8))
            dot.add_css_class('stats-share')
            dot.add_css_class('dot')
            dot.add_css_class(share_class)
            box.append(dot)
        box.append(label)
        box.append(number)

        row = Gtk.ListBoxRow()
        row.set_activatable(False)
        row.set_focusable(False)
        row.set_child(box)
        return row

    def show_counts(self, counts, title=None, tooltip=None):
        '''Show name -> number. Names that are left out are hidden, None is
        a number that is not known (yet). No counts hide the whole group.'''
        # Called every two seconds, so only touch the widgets on a change.
        shown = (counts, title, tooltip)
        if shown == self._shown:
            return
        self._shown = shown
        if title is not None:
            self.heading.set_text(title)
        self.heading.set_tooltip_text(tooltip)
        for name, row in self.rows.items():
            row.set_visible(name in counts)
            if name in counts:
                self.numbers[name].set_text(format_number(counts[name]))
        self.share_bar.set_counts([counts.get(name) for name in self.share])
        self.set_visible(bool(counts))


class DocumentStatsView(Gtk.Box):

    def __init__(self):
        Gtk.Box.__init__(self)
        self.set_orientation(Gtk.Orientation.VERTICAL)
        self.set_spacing(UIZoomManager.scale_px(18))
        # 水平 10px 与全侧栏内容统一（工具栏/搜索框边缘线）；底部 12 保证
        # 滚到底时下沿不贴边。
        self.set_margin_top(UIZoomManager.scale_px(6))
        self.set_margin_bottom(UIZoomManager.scale_px(12))
        self.set_margin_start(UIZoomManager.scale_px(10))  # --setzer-spacing-edge
        self.set_margin_end(UIZoomManager.scale_px(10))

        words = [
            ('words', _('Words')),
            ('header_words', _('In headers')),
            ('outside_words', _('In captions etc.')),
        ]
        characters = [
            ('chars', _('Characters')),
            ('chars_no_spaces', _('Without spaces')),
        ]
        share = [name for name, label in words]
        self.whole_document = StatsGroup(_('Whole Document'), words, share)
        self.append(self.whole_document)

        self.current_file = StatsGroup(
            '', words + characters + [('lines', _('Lines'))], share)
        self.append(self.current_file)

        self.selection = StatsGroup(
            _('Selection'), [('words', _('Words'))] + characters)
        self.append(self.selection)

        self.label_texcount_missing = self._create_note()
        self.label_texcount_missing.set_markup(format_texcount_missing_markup())
        self.label_texcount_missing.set_visible(False)
        self.append(self.label_texcount_missing)

        note = self._create_note()
        note.set_text(_('These counts are updated after the document is saved'))
        self.append(note)

    @staticmethod
    def _create_note():
        label = Gtk.Label()
        label.set_wrap(True)
        label.set_wrap_mode(Pango.WrapMode.WORD_CHAR)
        label.set_xalign(0)
        label.add_css_class('dimmed')
        label.add_css_class('caption')
        return label
