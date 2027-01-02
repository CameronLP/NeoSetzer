#!/usr/bin/env python3
# coding: utf-8

# Copyright (C) 2026-present Sam-Fic
# SPDX-License-Identifier: GPL-3.0-or-later

'''Selecting text in the PDF by dragging: only the text between the two points.'''

import ast
import io
import math
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

import cairo
import gi
gi.require_version('Poppler', '0.18')
from gi.repository import GLib, Poppler

from setzer.document.preview import annotation_geometry


ROOT = Path(__file__).resolve().parents[2]
PREVIEW = ROOT / 'setzer/document/preview/preview.py'
CONTROLLER = ROOT / 'setzer/document/preview/preview_controller.py'
WIDTH, HEIGHT = 400, 300
MARGIN, GAP, SCALE = 50, 20, 2.0
LINES = ('alpha beta gamma delta epsilon', 'zeta eta theta iota kappa lambda',
         'sigma tau upsilon phi chi psi')


def load_methods(path, class_name, names, namespace):
    tree = ast.parse(path.read_text(encoding='utf-8'))
    cls = next(n for n in tree.body
               if isinstance(n, ast.ClassDef) and n.name == class_name)
    body = [n for n in cls.body
            if isinstance(n, ast.FunctionDef) and n.name in names]
    assert len(body) == len(names)
    exec(compile(ast.Module(body=body, type_ignores=[]), str(path), 'exec'),
         namespace)
    return {name: namespace[name] for name in names}


def make_document(pages=1):
    output = io.BytesIO()
    surface = cairo.PDFSurface(output, WIDTH, HEIGHT)
    context = cairo.Context(surface)
    context.select_font_face('monospace')
    context.set_font_size(10)
    for page in range(pages):
        for number, line in enumerate(LINES):
            context.move_to(50, 100 + 14 * number)
            context.show_text(line)
        context.show_page()
    surface.finish()
    return Poppler.Document.new_from_bytes(GLib.Bytes.new(output.getvalue()), None)


class TextDragTest(unittest.TestCase):

    def make_preview(self, pages=1, rotation=0):
        document = make_document(pages)
        turned = rotation in (90, 270)
        page_w = (HEIGHT if turned else WIDTH) * SCALE
        page_h = (WIDTH if turned else HEIGHT) * SCALE
        layout = SimpleNamespace(
            scale_factor=SCALE, rotation=rotation,
            get_horizontal_margin=lambda width: MARGIN,
            get_page_by_offset=lambda y: min(
                pages, max(1, int((y - GAP) // (page_h + GAP)) + 1)),
            get_page_top=lambda page: GAP + page * (page_h + GAP),
            get_page_height=lambda page: page_h,
            get_page_width=lambda page: page_w)
        names = ('_recompute_text_selection_regions', '_displayed_to_unrotated',
                 '_refine_selection_region', '_extract_selected_text',
                 'begin_text_selection', 'update_text_selection',
                 'clear_text_selection', '_on_block_resolved')
        methods = load_methods(PREVIEW, 'Preview', names, {
            'Poppler': Poppler, 'math': math,
            'annotation_geometry': annotation_geometry,
            '_BLOCK_CACHE_MAX_ENTRIES': 8})
        # The rectangles are drawn as poppler gives them: no glyph layout.
        preview = type('Preview', (), dict(
            methods, _get_text_layout_glyphs=lambda self, page: None,
            clear_area_selection=lambda self: None,
            _block_snap_allowed=lambda self: True))()
        preview.__dict__.update(
            layout=layout, poppler_document=document,
            page_sizes=[(WIDTH, HEIGHT)] * pages,
            view=SimpleNamespace(content=SimpleNamespace(width=900),
                                 drawing_area=Mock()),
            text_selection=None, text_selection_dragging=False,
            text_selection_regions={}, text_selection_rects={},
            text_selection_text=None, block_selection=None,
            _block_request_id=0, _block_cache={})
        return preview

    def point(self, preview, line, text, page=0, dy=0.0, end=False):
        '''Canvas position of the first (last) letter of text.'''
        poppler_page = preview.poppler_document.get_page(page)
        content = poppler_page.get_text()
        found, glyphs = poppler_page.get_text_layout()
        index = content.index(LINES[line]) + LINES[line].index(text)
        if end:
            index += len(text) - 1
        glyph = glyphs[index]
        x = glyph.x2 - 0.5 if end else glyph.x1 + 0.5
        y = (glyph.y1 + glyph.y2) / 2 + dy
        layout = preview.layout
        x, y = annotation_geometry.original_point_to_page_local(
            (x, y), (WIDTH, HEIGHT), layout.rotation, SCALE)
        return MARGIN + x, layout.get_page_top(page) + y

    def drag(self, preview, start, end):
        preview.begin_text_selection(*start)
        preview.update_text_selection(*end)
        return preview._extract_selected_text().split()

    def test_end_of_line_to_start_of_next(self):
        for rotation in (0, 90, 180, 270):
            preview = self.make_preview(rotation=rotation)
            points = (self.point(preview, 0, 'epsilon'),
                      self.point(preview, 1, 'zeta', end=True))
            for start, end in (points, points[::-1]):
                with self.subTest(rotation=rotation, start=start):
                    self.assertEqual(self.drag(preview, start, end),
                                     ['epsilon', 'zeta'])

    def test_level_drag(self):
        preview = self.make_preview()
        start = self.point(preview, 1, 'theta')
        end = self.point(preview, 1, 'theta', end=True)
        self.assertEqual(start[1], end[1])
        self.assertEqual(self.drag(preview, start, end), ['theta'])
        self.assertEqual(self.drag(preview, end, start), ['theta'])

    def test_sloping_drag_stays_in_line(self):
        preview = self.make_preview()
        for dy in (-3, 3):
            start = self.point(preview, 1, 'theta', dy=dy)
            end = self.point(preview, 1, 'theta', dy=-dy, end=True)
            self.assertEqual(self.drag(preview, start, end), ['theta'])

    def test_upright_drag(self):
        preview = self.make_preview()
        start = self.point(preview, 0, 'gamma')
        end = start[0], self.point(preview, 1, 'zeta')[1]
        words = self.drag(preview, start, end)
        self.assertEqual(words[:3], ['gamma', 'delta', 'epsilon'])
        self.assertNotIn('lambda', words)

    def test_across_pages(self):
        preview = self.make_preview(pages=3)
        words = self.drag(preview, self.point(preview, 2, 'chi'),
                          self.point(preview, 0, 'alpha', page=2, end=True))
        self.assertEqual(words, ['chi', 'psi'] + ' '.join(LINES).split() + ['alpha'])

    def test_beside_the_page_selects_nothing(self):
        preview = self.make_preview()
        self.assertEqual(self.drag(preview, (5, 200), (20, 300)), [])

    def test_late_paragraph_does_not_replace_a_new_drag(self):
        preview = self.make_preview()
        preview._block_request_id = request = 3
        preview.begin_text_selection(*self.point(preview, 0, 'beta'))
        preview._on_block_resolved(request, 'key', 0, {'rect': (0, 0, 9, 9)})
        self.assertIsNone(preview.block_selection)

    def test_late_paragraph_does_not_appear_after_escape(self):
        preview = self.make_preview()
        preview._block_request_id = request = 3
        preview.clear_text_selection()
        preview._on_block_resolved(request, 'key', 0, {'rect': (0, 0, 9, 9)})
        self.assertIsNone(preview.block_selection)


class ClickTest(unittest.TestCase):

    def click(self, selected):
        methods = load_methods(
            CONTROLLER, 'PreviewController',
            ('on_primary_button_press', 'on_primary_button_release'),
            {'Gdk': SimpleNamespace(ModifierType=SimpleNamespace(CONTROL_MASK=4)),
             'sync_debug': lambda text: None})
        controller = type('Controller', (), methods)()
        preview = SimpleNamespace(
            layout=object(), area_select_mode=False, area_drag=None,
            showing_diff_pdf=False, use_magnifier=False,
            text_selection_rects={0: object()} if selected else {},
            begin_text_selection=Mock(), clear_text_selection=Mock(),
            snap_block_at=Mock(), text_selection_dragging=True,
            text_selection={'anchor': (10, 20), 'head': (10, 20)})
        controller.__dict__.update(
            preview=preview, view=Mock(), _magnifier_active=False,
            _annotation_at=lambda x, y: None, _diff_badge_at=lambda x, y: None,
            _get_link_at=lambda x, y: None, update_cursor=Mock(),
            _update_active_text_selection=Mock())
        controller.on_primary_button_press(None, (10, 20, 0))
        controller.on_primary_button_release(None, (10, 20, 0))
        preview.clear_text_selection.assert_called_once_with()
        return preview.snap_block_at

    def test_click_selects_element(self):
        self.click(False).assert_called_once_with(10, 20)

    def test_click_with_selected_text_only_clears_it(self):
        self.click(True).assert_not_called()


class BoundsTest(unittest.TestCase):

    def test_points_in_reading_order(self):
        rect = SimpleNamespace(x1=300, y1=10, x2=50, y2=24)
        self.assertEqual(annotation_geometry.text_selection_bounds([rect]),
                         (50, 10, 300, 24))

    def test_level_drag_has_a_height(self):
        rect = SimpleNamespace(x1=50, y1=10, x2=90, y2=10)
        self.assertEqual(annotation_geometry.text_selection_bounds([rect]),
                         (50, 10, 90, 11))


if __name__ == '__main__':
    unittest.main()
