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
# along with this program. If not, see <http://www.gnu.org/licenses/>

import gi
gi.require_version('Gtk', '4.0')
gi.require_version('Adw', '1')
from gi.repository import Adw, Gtk


class _InsetLayout(Gtk.LayoutManager):
    '''Gives the child the whole width, and the height without the inset.'''

    def do_get_request_mode(self, widget):
        return Gtk.SizeRequestMode.CONSTANT_SIZE

    def do_measure(self, widget, orientation, for_size):
        # Without the inset. A margin would raise the smallest height of the
        # window while the log is open.
        child = widget.get_child()
        if child is None:
            return 0, 0, -1, -1
        minimum, natural, _minimum, _natural = child.measure(orientation, -1)
        return minimum, natural, -1, -1

    def do_allocate(self, widget, width, height, baseline):
        child = widget.get_child()
        if child is None:
            return
        minimum = child.measure(Gtk.Orientation.VERTICAL, width)[0]
        child.allocate(
            width, max(minimum, height - widget.inset), -1, None)


class AboveBuildLog(Adw.Bin):
    '''Content of an Adw.BottomSheet that ends where the sheet begins.

    The sheet lies on top of its content and would hide the last lines. The
    content follows the animation of the sheet. That is cheap for a text view:
    its width stays, so no line has to be wrapped again.
    '''

    def __init__(self, sheet, child):
        Adw.Bin.__init__(self)
        self.inset = 0
        # on_inset_changed(difference), before the new height applies.
        self.on_inset_changed = None
        self._sheet = sheet
        self.set_layout_manager(_InsetLayout())
        self.set_child(child)
        for name in ('open', 'reveal-bottom-bar', 'sheet-height',
                     'bottom-bar-height'):
            sheet.connect('notify::' + name, self._update)

    def get_hidden_height(self):
        '''How much height the log takes from the child right now.'''
        child = self.get_child()
        if child is None:
            return 0
        return max(self.get_height() - child.get_height(), 0)

    def _update(self, sheet, parameter):
        if sheet.get_open():
            inset = sheet.get_sheet_height()
        elif sheet.get_reveal_bottom_bar():
            inset = sheet.get_bottom_bar_height()
        else:
            inset = 0
        if inset == self.inset:
            return
        difference = inset - self.inset
        self.inset = inset
        if self.on_inset_changed is not None:
            self.on_inset_changed(difference)
        self.queue_allocate()


def keep_cursor_in_view(text_view, difference):
    '''Scroll before the log takes this much more height from the text.'''
    if difference <= 0:
        return
    buffer = text_view.get_buffer()
    cursor = text_view.get_iter_location(
        buffer.get_iter_at_mark(buffer.get_insert()))
    visible = text_view.get_visible_rect()
    bottom = visible.y + visible.height
    if not visible.y <= cursor.y < bottom:
        return
    # One more line, so that the cursor is not at the very edge.
    hidden = cursor.y + 2 * cursor.height - (bottom - difference)
    if hidden > 0:
        adjustment = text_view.get_vadjustment()
        # The text is not shorter yet. Near the end of the file it could not be
        # scrolled far enough, and the line would end up behind the log.
        adjustment.set_page_size(adjustment.get_page_size() - difference)
        adjustment.set_value(adjustment.get_value() + hidden)
