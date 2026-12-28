#!/usr/bin/env python3
# coding: utf-8

# Copyright (C) 2026-present Sam-Fic
# SPDX-License-Identifier: GPL-3.0-or-later

import gi
gi.require_version('Gtk', '4.0')
from gi.repository import GLib

from setzer.popovers.helpers.gio_menu_builder import GioMenuBuilder


class BibTeXSortMenu(GioMenuBuilder):

    def __init__(self, popover_manager=None):
        GioMenuBuilder.__init__(self)

        for sort_by, label in (
                ('key', _('Sort by Citation Key')),
                ('author', _('Sort by Author')),
                ('title', _('Sort by Title')),
                ('year', _('Sort by Year'))):
            self.add_action_button(
                'main', label, 'win.sort-bibtex-entries', GLib.Variant('s', sort_by))
        self.add_separator()
        self.add_action_button(
            'main', _('Format Bibliography'), 'win.format-bibtex-entries')
