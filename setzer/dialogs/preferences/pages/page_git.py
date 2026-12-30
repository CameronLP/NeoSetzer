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
gi.require_version('Adw', '1')
from gi.repository import Adw, Gtk

from setzer.helpers.clamp import scale_adw_clamps


class PageGit(object):
    '''Git. The rows belong to PageEditor.'''

    def __init__(self, preferences):
        self.preferences = preferences
        self.view = PageGitView(preferences.page_editor.view)

    def init(self):
        self.view.reset_button.connect('clicked', self.on_reset_clicked)

    def on_reset_clicked(self, button):
        dialog = Adw.AlertDialog(
            heading=_('Reset Git Settings?'),
            body=_('This restores the Git settings on this page. Trusted '
                   'projects are not affected.'))
        dialog.add_response('cancel', _('Cancel'))
        dialog.add_response('reset', _('Reset'))
        dialog.set_response_appearance('reset', Adw.ResponseAppearance.DESTRUCTIVE)
        dialog.set_default_response('cancel')
        dialog.set_close_response('cancel')
        dialog.choose(self.preferences.view, None, self.on_reset_confirmed)

    def on_reset_confirmed(self, dialog, result):
        if dialog.choose_finish(result) != 'reset':
            return
        self.preferences.page_editor.reset_git_settings()


class PageGitView(Adw.PreferencesPage):

    def __init__(self, editor):
        Adw.PreferencesPage.__init__(self)
        scale_adw_clamps(self)
        self.set_title(_('Git'))
        self.set_icon_name('xsi-git-symbolic')

        self.reset_button = Gtk.Button(label=_('Reset Git Settings'))
        self.reset_button.set_halign(Gtk.Align.END)
        group_reset = Adw.PreferencesGroup()
        group_reset.add(self.reset_button)

        for group in (editor.group_git, group_reset):
            self.add(group)
