#!/usr/bin/env python3
# coding: utf-8

# Copyright (C) 2026-present Sam-Fic
# SPDX-License-Identifier: GPL-3.0-or-later

'''Every setting is on one page, and a reset button only resets its page.'''

import ast
import collections
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
PAGES = ROOT / 'setzer/dialogs/preferences/pages'


def read(name):
    return (PAGES / name).read_text(encoding='utf-8')


def class_source(name, class_name):
    source = read(name)
    node = next(node for node in ast.parse(source).body
                if isinstance(node, ast.ClassDef) and node.name == class_name)
    return ast.get_source_segment(source, node)


def method_source(name, class_name, method):
    source = class_source(name, class_name)
    node = next(node for node in ast.parse(source).body[0].body
                if isinstance(node, ast.FunctionDef) and node.name == method)
    return ast.get_source_segment(source, node)


GENERAL = ('page_appearance.py', 'PageGeneral')
EDITOR = ('page_editor.py', 'PageEditor')
WIDGET = re.compile(r'self\.view\.(\w+)\.set_')


class PlacementTest(unittest.TestCase):

    def test_every_row_is_added_once(self):
        views = (class_source('page_appearance.py', 'PageGeneralView')
                 + class_source('page_editor.py', 'PageEditorView'))
        created = set(re.findall(
            r'self\.(\w+) = Adw\.(?:Switch|Combo|Spin|Action|Entry|Expander)Row',
            views))
        added = collections.Counter(re.findall(
            r'\.add\((?:self|editor_view)\.(\w+)\)', views))
        self.assertGreater(len(created), 60)
        self.assertEqual({name: added[name] for name in created},
                         dict.fromkeys(created, 1))

    def test_every_group_is_shown_once(self):
        general = class_source('page_appearance.py', 'PageGeneralView')
        editor = class_source('page_editor.py', 'PageEditorView')
        others = ''.join(read(name) for name in (
            'page_preview.py', 'page_ai.py', 'page_git.py',
            'page_collaboration.py'))
        for source, name in ((general, 'general'), (editor, 'editor')):
            for group in set(re.findall(r'self\.(group_\w+) = ', source)):
                own = re.findall(
                    r'(?:for \w+ in|for item in) \([^)]*self\.%s\b' % group,
                    source)
                elsewhere = re.findall(
                    r'\b%s(?:_view)?\.%s\b' % (name, group),
                    others + general)
                self.assertEqual(len(own) + len(elsewhere), 1, group)


class ResetTest(unittest.TestCase):

    def widgets(self, page, method):
        return set(WIDGET.findall(method_source(*page, method)))

    def test_pages_do_not_reset_rows_of_other_pages(self):
        general = self.widgets(GENERAL, 'on_reset_confirmed')
        editor = self.widgets(EDITOR, 'on_reset_confirmed')
        self.assertFalse(general & {
            'preview_width_scale', 'option_recolor_pdf', 'option_preview_zoom',
            'option_collab_enabled', 'option_texwerk_directory'})
        self.assertFalse(editor & {
            'option_auto_save_enabled', 'option_git_integration',
            'option_tikz_live_preview', 'option_show_tab_bar'})
        self.assertNotIn('set_style_scheme_name',
                         method_source(*GENERAL, 'on_reset_confirmed'))

    def test_moved_rows_are_still_reset(self):
        self.assertEqual(self.widgets(EDITOR, 'reset_git_settings'), {
            'option_git_integration', 'option_git_gutter_diff',
            'option_git_sidebar_panel'})
        self.assertIn('option_auto_save_enabled',
                      self.widgets(EDITOR, 'reset_general_settings'))
        self.assertIn('option_tikz_live_preview',
                      self.widgets(EDITOR, 'reset_preview_settings'))
        self.assertEqual(self.widgets(GENERAL, 'reset_collaboration_settings'), {
            'option_collab_enabled', 'option_texwerk_directory',
            'option_texwerk_user_name', 'option_texwerk_share_scope',
            'option_texwerk_share_port', 'option_texwerk_web_compile'})
        self.assertIn('option_recolor_pdf',
                      self.widgets(GENERAL, 'reset_preview_settings'))
        self.assertIn('page_editor.reset_general_settings()',
                      method_source(*GENERAL, 'on_reset_confirmed'))


if __name__ == '__main__':
    unittest.main()
