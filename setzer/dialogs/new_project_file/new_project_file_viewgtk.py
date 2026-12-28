#!/usr/bin/env python3
# coding: utf-8

# Copyright (C) 2026-present Sam-Fic
# SPDX-License-Identifier: GPL-3.0-or-later

import gi
gi.require_version('Gtk', '4.0')
gi.require_version('Adw', '1')
from gi.repository import Adw, Gtk

from setzer.app.ui_zoom import UIZoomManager
from setzer.dialogs.helpers.dialog_viewgtk import DialogView


class NewProjectFileView(DialogView):

    def __init__(self, main_window, folder, main_name):
        DialogView.__init__(self, main_window)

        self.set_content_width(UIZoomManager.scale_px(400))
        self.headerbar.set_show_start_title_buttons(False)
        self.headerbar.set_show_end_title_buttons(False)
        self.headerbar.set_title_widget(Adw.WindowTitle(title=_('New File')))

        self.cancel_button = Gtk.Button.new_with_mnemonic(_('_Cancel'))
        self.headerbar.pack_start(self.cancel_button)
        self.create_button = Gtk.Button.new_with_mnemonic(_('C_reate'))
        self.create_button.add_css_class('suggested-action')
        self.headerbar.pack_end(self.create_button)
        self.set_default_widget(self.create_button)

        self.name_row = Adw.EntryRow(title=_('Name, such as sections/results'))
        self.name_row.set_activates_default(True)
        self.type_row = Adw.ComboRow(title=_('Type'))
        self.type_row.set_model(Gtk.StringList.new(['LaTeX (.tex)', 'BibTeX (.bib)']))
        self.include_row = Adw.SwitchRow(
            title=_('Include in {name}').format(name=main_name), active=True)
        self.include_row.set_use_markup(False)

        group = Adw.PreferencesGroup()
        for row in (self.name_row, self.type_row, self.include_row):
            group.add(row)

        # Where the file goes, or what is wrong with the name.
        self.folder = folder
        self.message = Gtk.Label(xalign=0, wrap=True)
        self.message.add_css_class('caption')

        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL,
                          spacing=UIZoomManager.scale_px(12))
        for side in ('top', 'bottom', 'start', 'end'):
            getattr(content, 'set_margin_' + side)(UIZoomManager.scale_px(12))
        content.append(group)
        content.append(self.message)
        self.topbox.append(content)

    def show_message(self, message):
        self.message.set_label(
            message or _('In {folder}').format(folder=self.folder))
        for widget in (self.message, self.name_row):
            if message is None:
                widget.remove_css_class('error')
            else:
                widget.add_css_class('error')
