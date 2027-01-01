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

import gi
gi.require_version('Gtk', '4.0')
from gi.repository import Gtk, Pango


# Indents use at most this share of the width, so that text is left beside
# them in a narrow window.
MAXIMUM_SHARE = 0.4
# Not a string: at the end of the text the character is '', which is in every
# string.
WHITE_SPACE = (' ', '\t')


def get_indent_size(text, tab_width):
    '''White space at the start of text, as (tab stops, spaces after them).'''
    tab_stops, spaces = 0, 0
    for char in text:
        if char == ' ':
            spaces += 1
        elif char == '\t':
            tab_stops += spaces // tab_width + 1
            spaces = 0
        else:
            break
    return tab_stops, spaces


class HangingIndent(object):
    '''The further rows of a wrapped line start below its first character.

    Only the display changes. GTK takes the indent of a line from the tags on
    its first character, so that one gets a tag, one for each indent width.
    '''

    def __init__(self, document):
        self.source_view = document.source_view
        self.source_buffer = document.source_buffer
        # Size to tag. Tags are kept, there are only a few sizes.
        self.tags = dict()
        self.size_by_tag = dict()
        self._tab_stop = 0
        self._char_width = 0
        self._maximum = 0
        self._buffer_handlers = list()
        self._view_handlers = [
            self.source_view.connect('notify::wrap-mode', self._on_wrap_changed),
            self.source_view.connect('notify::tab-width', self._on_tab_width_changed)]
        # Emitted when the width of the text or its font changes.
        self._adjustments = [self.source_view.get_hadjustment(),
                             self.source_view.get_vadjustment()]
        self._adjustment_handlers = [
            adjustment.connect('changed', self._update_sizes)
            for adjustment in self._adjustments]
        self._on_wrap_changed()

    def is_active(self):
        return bool(self._buffer_handlers)

    def _on_wrap_changed(self, *args):
        wrap = self.source_view.get_wrap_mode() != Gtk.WrapMode.NONE
        if wrap == self.is_active():
            return
        if wrap:
            self._buffer_handlers = [
                self.source_buffer.connect_after('insert-text', self._on_insert),
                self.source_buffer.connect_after('delete-range', self._on_delete)]
            self._update_sizes()
            self._update_all()
        else:
            # Without wrapping the tags do nothing and can stay. They are
            # brought up to date when it is switched on again.
            self._disconnect_buffer()

    def _on_tab_width_changed(self, *args):
        if self.is_active():
            self._update_sizes()
            self._update_all()

    def _on_insert(self, buffer, end, text, length):
        start = buffer.get_iter_at_offset(end.get_offset() - len(text))
        self._update_lines(start.get_line(), end.get_line())

    def _on_delete(self, buffer, start, end):
        self._update_lines(start.get_line(), start.get_line())

    def _update_all(self):
        self._update_lines(0, self.source_buffer.get_line_count() - 1)

    def _update_lines(self, first, last):
        buffer = self.source_buffer
        tab_width = self.source_view.get_tab_width()
        line_iter = buffer.get_iter_at_line(first)[1]
        for line in range(first, last + 1):
            size = (0, 0)
            if line_iter.get_char() in WHITE_SPACE:
                text_end = line_iter.copy()
                while text_end.get_char() in WHITE_SPACE:
                    text_end.forward_char()
                size = get_indent_size(
                    line_iter.get_slice(text_end), tab_width)
            self._set_size(line_iter, size)
            line_iter.forward_line()

    def _set_size(self, line_iter, size):
        present = [tag for tag in line_iter.get_tags()
                   if tag in self.size_by_tag]
        wanted = self._get_tag(size) if any(size) else None
        if present == ([wanted] if wanted else []):
            return
        end = line_iter.copy()
        end.forward_char()
        for tag in present:
            if tag is not wanted:
                self.source_buffer.remove_tag(tag, line_iter, end)
        if wanted is not None and wanted not in present:
            self.source_buffer.apply_tag(wanted, line_iter, end)

    def _get_tag(self, size):
        if size not in self.tags:
            tag = self.source_buffer.create_tag(
                None, indent=self._get_indent(size))
            self.tags[size] = tag
            self.size_by_tag[tag] = size
        return self.tags[size]

    def _get_indent(self, size):
        tab_stops, spaces = size
        width = tab_stops * self._tab_stop + spaces * self._char_width
        # Negative: for all rows but the first one.
        return -round(min(width, self._maximum))

    def _update_sizes(self, *args):
        if not self.is_active():
            return
        layout = Pango.Layout.new(self.source_view.get_pango_context())
        layout.set_text(' ' * 100, -1)
        char_width = layout.get_size()[0] / Pango.SCALE / 100
        # GtkSourceView puts its tab stops at whole pixels.
        layout.set_text(' ' * self.source_view.get_tab_width(), -1)
        tab_stop = layout.get_pixel_size()[0]
        maximum = self.source_view.get_visible_rect().width * MAXIMUM_SHARE
        if maximum <= 0:
            # No size yet
            maximum = self._maximum or 10000
        if (tab_stop, char_width, maximum) == (
                self._tab_stop, self._char_width, self._maximum):
            return
        self._tab_stop, self._char_width = tab_stop, char_width
        self._maximum = maximum
        for size, tag in self.tags.items():
            indent = self._get_indent(size)
            # Every change lays out the text again.
            if tag.props.indent != indent:
                tag.props.indent = indent

    def _disconnect_buffer(self):
        for handler in self._buffer_handlers:
            self.source_buffer.disconnect(handler)
        self._buffer_handlers = list()

    def shutdown(self):
        self._disconnect_buffer()
        for handler in self._view_handlers:
            self.source_view.disconnect(handler)
        self._view_handlers = list()
        for adjustment, handler in zip(self._adjustments, self._adjustment_handlers):
            adjustment.disconnect(handler)
        self._adjustment_handlers = list()
