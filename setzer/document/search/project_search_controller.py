#!/usr/bin/env python3
# coding: utf-8

# Copyright (C) 2026-present Sam-Fic
# SPDX-License-Identifier: GPL-3.0-or-later

'''The search bar while it searches in all files of the project.

Every document has its own search bar. Going to a result in another file
opens that file, and its search bar takes over from this one.
'''

from gi.repository import GLib

from setzer.app.service_locator import ServiceLocator
from setzer.dialogs.dialog_locator import DialogLocator
from setzer.document.search.project_search import (
    NO_RESULTS, ProjectSearch, find_neighbour, find_position)
from setzer.helpers import animation_prefs, toast
from setzer.workspace.document_capabilities import ClosedMainDocument


class ProjectSearchController(object):

    # Wait for a pause in typing.
    DELAY_MS = 150

    def __init__(self, search):
        self.search = search
        self.view = search.view
        self.document = search.document
        self.is_active = False
        self.results = NO_RESULTS
        self.engine = None
        self._timeout_id = None
        self._select_first = False
        # The result to show once the document has become the active one.
        self._pending_match = None
        self._toggle_handler = self.view.project_toggle.connect(
            'toggled', self._on_toggled)
        self.view.results_view.connect('result-activated', self._on_result_activated)
        self._buffer_handler = self.document.source_buffer.connect(
            'changed', self._on_buffer_changed)

    def shutdown(self):
        self._cancel()
        self.document.source_buffer.disconnect(self._buffer_handler)

    # ---------- on and off ----------

    def _on_toggled(self, toggle):
        if toggle.get_active():
            self._start()
        else:
            self.stop()
        self.search.on_search_entry_changed(self.view.entry)

    def _start(self):
        self.is_active = True
        # Only a part of this file, or all files.
        self.view.selection_action.set_state(GLib.Variant.new_boolean(False))
        if self.engine is None:
            self.engine = ProjectSearch(ServiceLocator.get_workspace())
        self.view.set_replace_all_opens_dialog(True)

    def stop(self):
        '''Search in this document only.'''
        if not self.is_active:
            return
        self._cancel()
        self._pending_match = None
        self.is_active = False
        self.results = NO_RESULTS
        self.view.results_view.set_results(NO_RESULTS)
        self.view.set_replace_all_opens_dialog(False)
        self._set_toggle(False)

    def _set_toggle(self, value):
        self.view.project_toggle.handler_block(self._toggle_handler)
        self.view.project_toggle.set_active(value)
        self.view.project_toggle.handler_unblock(self._toggle_handler)

    # ---------- search ----------

    def on_query_changed(self):
        self.search.search_settings.set_search_text(self.view.entry.get_text())
        self._schedule(select_first=True)

    def _on_buffer_changed(self, buffer):
        if self.is_active:
            self._schedule(select_first=False)

    def _schedule(self, select_first):
        self._select_first = self._select_first or select_first
        if self._timeout_id is not None:
            GLib.source_remove(self._timeout_id)
        self._timeout_id = GLib.timeout_add(self.DELAY_MS, self._on_timeout)

    def _cancel(self):
        if self._timeout_id is not None:
            GLib.source_remove(self._timeout_id)
            self._timeout_id = None
        self._select_first = False

    def _on_timeout(self):
        self._timeout_id = None
        select_first = self._select_first
        self._update()
        if select_first and find_position(
                self.results, *self._get_selection()) is None:
            # Another file is only opened when asked for.
            for match in self.results.matches:
                if match.filename == self.document.get_filename():
                    self._show(match)
                    break
        return False

    def _update(self):
        self._cancel()
        results = self.engine.search(
            self.document, self.view.entry.get_text(),
            case_sensitive=self.view.case_toggle.get_active(),
            regex=self.view.regex_toggle.get_active(),
            whole_word=self.view.word_toggle.get_active())
        if results != self.results:
            self.results = results
        self._show_state()

    def _get_selection(self):
        buffer = self.document.source_buffer
        offsets = [buffer.get_iter_at_mark(mark).get_offset()
                   for mark in (buffer.get_insert(), buffer.get_selection_bound())]
        return self.document.get_filename(), min(offsets), max(offsets)

    def _show_state(self):
        results = self.results
        current = find_position(results, *self._get_selection())
        was_visible = self.view.results_view.get_visible()
        self.view.results_view.set_results(results, current)
        if current is not None and not was_visible:
            self._keep_in_view()
        if not self.view.entry.get_text():
            self.search._clear_match_counter()
            self.view.entry.remove_css_class('error')
            return
        if results.error is not None:
            self.search.set_match_counter(-1, -2, results.error)
        else:
            self.search.set_match_counter(
                -1 if current is None else current + 1, len(results.matches))
            if results.truncated:
                self.view.match_counter.set_text(
                    self.view.match_counter.get_text() + '+')
        # Text in folded parts is found here.
        self.search._set_folding_caveat(self.view, False)
        if results.matches:
            self.view.entry.remove_css_class('error')
        else:
            self.view.entry.add_css_class('error')
        self.search.update_replace_button()

    def _keep_in_view(self):
        '''The list makes the text area smaller, which can hide the match.'''
        frames = [0]

        def on_tick(widget, clock):
            # The new size is there after the next frame.
            frames[0] += 1
            if frames[0] < 3:
                return GLib.SOURCE_CONTINUE
            if self.is_active:
                self.document.scroll_cursor_onscreen()
            return GLib.SOURCE_REMOVE
        self.view.add_tick_callback(on_tick)

    # ---------- go to a result ----------

    def go_to_neighbour(self, forward):
        # The files can have changed since.
        self._update()
        if not self.results.matches:
            return
        index, is_around = find_neighbour(
            self.results, *self._get_selection(), forward)
        if is_around:
            toast.show(_('Reached the last result, continuing from the first')
                       if forward else
                       _('Reached the first result, continuing from the last'), timeout=2)
        self._go_to(index)

    def _on_result_activated(self, view, index):
        if index < len(self.results.matches):
            # First the focus: what it selects in the entry ends the
            # selection in the text.
            self.view.entry.grab_focus()
            self.view.entry.set_position(-1)
            self._go_to(index)

    def _go_to(self, index):
        match = self.results.matches[index]
        if match.filename == self.document.get_filename():
            self._show(match)
            return
        number = [other for other in self.results.matches
                  if other.filename == match.filename].index(match)
        document = ServiceLocator.get_workspace().open_document_by_filename(
            match.filename, notify_on_failure=True)
        if document is None or document is self.document:
            return
        document.search.project._take_over(self, number)
        self.search.hide_search_bar(grab_focus=False)

    def _take_over(self, other, number):
        '''Continue the search of another document in this one.'''
        self._cancel()
        self.engine = other.engine
        set_mode = (self.search.set_mode_replace
                    if other.search.search_bar_mode == 'replace'
                    else self.search.set_mode_search)
        # The bar was already there, only in another document.
        with animation_prefs.no_transition(always=True):
            set_mode(seed_from_selection=False, apply_auto_scope=False, grab_focus=False)
        self._set_toggle(True)
        self._start()
        text = other.view.entry.get_text()
        self.search._set_entry_text_blocked(
            self.view.entry, text, self.search._find_entry_changed_handler)
        self.search.search_settings.set_search_text(text)
        self.view.replace_entry.set_text(other.view.replace_entry.get_text())
        self._update()
        matches = [match for match in self.results.matches
                   if match.filename == self.document.get_filename()]
        if matches:
            self._pending_match = matches[min(number, len(matches) - 1)]
            self._show(self._pending_match)

    def take_focus(self):
        '''Called instead of focusing the editor when the document changes.

        Returns False if it was not this search that changed it.
        '''
        match = self._pending_match
        if match is None:
            return False
        self._pending_match = None
        self.view.entry.grab_focus()
        self.view.entry.set_position(-1)
        # The selection in the entry ended the one in the text.
        self._show(match)
        return True

    def _show(self, match):
        document = self.document
        if document.view.scrolled_window.get_allocated_height() <= 0:
            # A file that was just opened.
            document._when_view_has_size(lambda: self._show(match))
        buffer = document.source_buffer
        suppressed = self.search._suppress_scope_capture
        self.search._suppress_scope_capture = True
        try:
            document.unfold_for_reveal(match.line)
            buffer.select_range(buffer.get_iter_at_offset(match.end),
                                buffer.get_iter_at_offset(match.start))
        finally:
            self.search._suppress_scope_capture = suppressed
        document.scroll_cursor_onscreen()
        self._show_state()

    # ---------- replace ----------

    def open_replace_dialog(self):
        '''Replacing in many files is checked in a dialog first.'''
        DialogLocator.get_dialog('project_search_replace').present(
            ClosedMainDocument(self.engine.sources.get_main_filename(self.document)),
            initial_query=self.view.entry.get_text(),
            regex=self.view.regex_toggle.get_active(),
            replacement=self.view.replace_entry.get_text(),
            case_sensitive=self.view.case_toggle.get_active(),
            whole_word=self.view.word_toggle.get_active())
