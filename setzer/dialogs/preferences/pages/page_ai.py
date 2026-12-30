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


class PageAi(object):
    '''The AI agent. The rows belong to PageGeneral, which also resets them.'''

    def __init__(self, preferences):
        self.view = PageAiView(preferences.page_appearance.view)

    def init(self):
        pass


class PageAiView(Adw.PreferencesPage):

    def __init__(self, general):
        Adw.PreferencesPage.__init__(self)
        scale_adw_clamps(self)
        self.set_title(_('AI'))
        self.set_icon_name('ai-slop-symbolic')

        # Trusted projects are about the AI prompts first, and about Git too.
        for group in (general.group_ai, general.group_security, general.group_ai_reset):
            self.add(group)
