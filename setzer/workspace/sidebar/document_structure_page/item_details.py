#!/usr/bin/env python3
# coding: utf-8

# Copyright (C) 2026-present Sam-Fic
# SPDX-License-Identifier: GPL-3.0-or-later

'''The details of a row in the lists of the document page, in a popover.'''

import os.path

import gi
gi.require_version('Gtk', '4.0')
gi.require_version('Adw', '1')
from gi.repository import GLib, Gtk, Pango

from setzer.app.ui_zoom import UIZoomManager
from setzer.helpers import a11y

_SECTION_COMMANDS = ('part', 'chapter', 'section', 'subsection',
                     'subsubsection', 'paragraph', 'subparagraph')


def line_text(line):
    return _('Line {number}').format(number=str(line + 1))


def get_section_title(document, offset):
    '''The title of the innermost section around ``offset``, or None.'''
    title = None
    for block in document.parser.symbols['blocks']:
        if block[0] > offset:
            break
        if (len(block) > 5 and block[4] in _SECTION_COMMANDS
                and (block[1] is None or block[1] >= offset)):
            title = block[5]
    return title


def reveal_when_ready(source_view, frame_clock, document, line):
    if source_view.get_height() <= 0:
        return GLib.SOURCE_CONTINUE
    buffer = document.source_buffer
    cursor = buffer.get_iter_at_mark(buffer.get_insert())
    # Leave it alone if the user is somewhere else by now.
    if cursor.get_line() == line:
        document.reveal_line(line, mode='context')
    return GLib.SOURCE_REMOVE


def show_usage(workspace, usage):
    document = usage.document
    if document is not None:
        workspace.set_active_document(document)
    else:
        document = workspace.open_document_by_filename(
            usage.filename, notify_on_failure=True)
        if document is None:
            return
        # There is nothing to scroll before the new view has its size.
        document.source_view.add_tick_callback(
            reveal_when_ready, document, usage.line)
    document.reveal_line(usage.line, mode='context', grab_focus=True)


def make_details_button(create_popover):
    '''Button at the end of a row. ``create_popover()`` runs on every click.'''
    button = Gtk.MenuButton(icon_name='info-outline-symbolic')
    button.add_css_class('flat')
    # Only visible on the row in use, see style_gtk.css.
    button.add_css_class('row-hover-button')
    button.set_valign(Gtk.Align.CENTER)
    button.set_tooltip_text(_('Details'))
    a11y.label_widget(button, _('Details'))
    button.set_create_popup_func(
        lambda button: button.set_popover(create_popover()))
    return button


class DetailsPopover(Gtk.Popover):

    def __init__(self, title):
        Gtk.Popover.__init__(self)
        self.set_position(Gtk.PositionType.RIGHT)
        self.box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.box.set_spacing(UIZoomManager.scale_px(12))
        for side in ('top', 'bottom', 'start', 'end'):
            self.box.set_property('margin-' + side, UIZoomManager.scale_px(6))
        self.box.set_size_request(UIZoomManager.scale_px(280), -1)
        self.set_child(self.box)
        label = self._make_label(title)
        label.add_css_class('heading')
        self.box.append(label)
        self._grid = None
        self._buttons = None

    @staticmethod
    def _make_label(text):
        label = Gtk.Label(label=text, xalign=0, wrap=True, selectable=True)
        label.set_wrap_mode(Pango.WrapMode.WORD_CHAR)
        label.set_max_width_chars(40)
        # Otherwise all text is selected when the popover opens.
        label.set_focusable(False)
        return label

    def add_row(self, name, value, uri=None):
        if not value:
            return
        if self._grid is None:
            self._grid = Gtk.Grid(
                column_spacing=UIZoomManager.scale_px(12),
                row_spacing=UIZoomManager.scale_px(6))
            self.box.append(self._grid)
            self._rows = 0
        name_label = Gtk.Label(label=name, xalign=0, yalign=0)
        name_label.add_css_class('dimmed')
        value_label = self._make_label(value)
        value_label.set_hexpand(True)
        if uri is not None:
            value_label.set_markup('<a href="{}">{}</a>'.format(
                GLib.markup_escape_text(uri, -1),
                GLib.markup_escape_text(value, -1)))
        self._grid.attach(name_label, 0, self._rows, 1, 1)
        self._grid.attach(value_label, 1, self._rows, 1, 1)
        self._rows += 1

    def add_usages(self, usages, on_activated):
        title = Gtk.Label(xalign=0)
        title.add_css_class('heading')
        self.box.append(title)
        if not usages:
            title.set_label(_('Not Used'))
            return
        title.set_label(_('Used In') + f' ({len(usages)})')
        self.usage_list = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        self.usage_list.add_css_class('boxed-list')
        for usage in usages:
            content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
            for side in ('top', 'bottom'):
                content.set_property('margin-' + side, UIZoomManager.scale_px(6))
            for side in ('start', 'end'):
                content.set_property('margin-' + side, UIZoomManager.scale_px(12))
            text = Gtk.Label(label=usage.text, xalign=0)
            text.set_ellipsize(Pango.EllipsizeMode.END)
            text.set_max_width_chars(40)
            place = line_text(usage.line)
            if usage.filename:
                place = os.path.basename(usage.filename) + ' · ' + place
            subtitle = Gtk.Label(label=place, xalign=0)
            subtitle.set_ellipsize(Pango.EllipsizeMode.MIDDLE)
            subtitle.add_css_class('caption')
            subtitle.add_css_class('dimmed')
            content.append(text)
            content.append(subtitle)
            row = Gtk.ListBoxRow(child=content)
            row.usage = usage
            self.usage_list.append(row)
        self.usage_list.connect(
            'row-activated', lambda _list, row: self._run(on_activated, row.usage))
        scrolled = Gtk.ScrolledWindow(
            child=self.usage_list, hscrollbar_policy=Gtk.PolicyType.NEVER,
            propagate_natural_height=True,
            max_content_height=UIZoomManager.scale_px(220))
        self.box.append(scrolled)

    def add_button(self, label, callback):
        if self._buttons is None:
            self._buttons = Gtk.Box(homogeneous=True)
            self._buttons.set_spacing(UIZoomManager.scale_px(6))
            self.box.append(self._buttons)
        button = Gtk.Button(label=label, hexpand=True)
        button.connect('clicked', lambda button: self._run(callback))
        self._buttons.append(button)

    def _run(self, callback, *arguments):
        self.popdown()
        callback(*arguments)
