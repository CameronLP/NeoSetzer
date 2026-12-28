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

import setzer.document.overview_map.overview_map_viewgtk as overview_map_view


# Font size of the map in points. Its width follows from the font size.
DEFAULT_FONT_SIZE = 1.0
MINIMUM_FONT_SIZE = 0.75
MAXIMUM_FONT_SIZE = 4.0


def font_size_for_width(width, current_width, current_font_size):
    '''Font size that makes the map width pixels wide.'''
    if current_width <= 0:
        return current_font_size
    font_size = current_font_size * width / current_width
    return max(MINIMUM_FONT_SIZE, min(MAXIMUM_FONT_SIZE, font_size))


class OverviewMap(object):
    '''Small version of the whole file beside the text, to move around in it.

    The map is only created while the setting is on, so it costs nothing
    otherwise.
    '''

    def __init__(self, document):
        self.document = document
        self.document_view = document.view
        self.settings = document.settings
        self.view = None
        self.font_size = DEFAULT_FONT_SIZE

        self.settings.connect('settings_changed', self.on_settings_changed)
        self._update()

    def on_settings_changed(self, settings, parameter):
        section, item, value = parameter
        if item in ('show_overview_map', 'overview_map_font_size',
                    'enable_line_wrapping'):
            self._update()

    def _update(self):
        if not self.settings.get_value('preferences', 'show_overview_map'):
            self._remove()
            return
        if self.view is None:
            self.view = overview_map_view.OverviewMapView(
                self.document_view.source_view)
            self.view.on_resize = self.on_resize
            self.view.on_resize_done = self.on_resize_done
            self.view.on_reset = self.on_reset
            self.document_view.set_side_widget(self.view)
        self.view.set_wrap(
            self.settings.get_value('preferences', 'enable_line_wrapping'))
        self._set_font_size(
            self.settings.get_value('preferences', 'overview_map_font_size'))

    def _set_font_size(self, font_size):
        self.font_size = font_size
        self.view.set_font_size(font_size)

    def on_resize(self, width, start_width, start_font_size):
        self._set_font_size(
            font_size_for_width(width, start_width, start_font_size))

    def on_resize_done(self):
        # Saved once at the end. The maps of all other documents follow.
        self.settings.set_value(
            'preferences', 'overview_map_font_size', round(self.font_size, 3))

    def on_reset(self):
        self._set_font_size(DEFAULT_FONT_SIZE)
        self.on_resize_done()

    def _remove(self):
        if self.view is not None:
            self.document_view.set_side_widget(None)
            self.view = None

    def shutdown(self):
        self.settings.disconnect('settings_changed', self.on_settings_changed)
        self._remove()
