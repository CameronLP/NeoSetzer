#!/usr/bin/env python3
# coding: utf-8

# Copyright (C) 2026-present Sam-Fic
# SPDX-License-Identifier: GPL-3.0-or-later

import gi
gi.require_version('Gtk', '4.0')
gi.require_version('Adw', '1')
from gi.repository import Adw, Gtk

from setzer.app.ui_zoom import UIZoomManager
from setzer.workspace.sidebar.document_stats.document_stats import DocumentStats


class DocumentStatsDialog(object):
    '''Word, character and line counts of the document.'''

    def __init__(self, main_window, workspace):
        self.main_window = main_window
        self.workspace = workspace
        self.stats = None
        self.view = None

    def run(self):
        if self.stats is None:
            self.stats = DocumentStats(self.workspace)
            self.setup()
        self.stats.set_active(True)
        self.view.present(self.main_window)

    def setup(self):
        self.view = Adw.Dialog()
        self.view.set_title(_('Statistics'))
        # Size S (docs/ui-guidelines.md 6.5): a narrow list. High enough
        # for all groups, as the numbers come in after it is opened.
        self.view.set_content_width(UIZoomManager.scale_px(400))
        self.view.set_content_height(UIZoomManager.scale_px(560))

        headerbar = Adw.HeaderBar()
        headerbar.set_show_end_title_buttons(False)
        close_button = Gtk.Button(label=_('Close'))
        close_button.connect('clicked', lambda button: self.view.close())
        headerbar.pack_start(close_button)

        scrolled = Gtk.ScrolledWindow()
        scrolled.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scrolled.set_child(self.stats.view)

        toolbar_view = Adw.ToolbarView()
        toolbar_view.add_top_bar(headerbar)
        toolbar_view.set_content(scrolled)
        self.view.set_child(toolbar_view)
        self.view.connect('closed', self.on_closed)

    def on_closed(self, dialog):
        self.stats.set_active(False)
