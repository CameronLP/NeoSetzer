#!/usr/bin/env python3
# coding: utf-8

# Copyright (C) 2026-present Sam-Fic
# SPDX-License-Identifier: GPL-3.0-or-later

'''GPU 预览路径（NEOSETZER_GPU_PREVIEW）与 cairo draw() 的像素一致性。

渲染节点用 Gsk.RenderNode.draw 栅格化，不需要显示环境，也不创建窗口。
'''

import os
import sys
import unittest
from types import SimpleNamespace
from unittest import mock

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, REPO)

import cairo
import gi
gi.require_version('Gtk', '4.0')
from gi.repository import Gdk, Gtk

from setzer.document.preview import preview_presenter
from setzer.document.preview.preview_page_renderer import surface_to_texture
from setzer.document.preview.preview_presenter import PreviewPresenter

PAGE_W, PAGE_H, GAP, TOP = 120, 160, 10, 8
WIDTH, HEIGHT, HIDPI = 200, 700, 2
COLORS = {
    'borders': Gdk.RGBA(red=0.8, green=0.2, blue=0.2, alpha=1),
    'view_bg_color': Gdk.RGBA(red=0.2, green=0.2, blue=0.4, alpha=1),
    'success_color': Gdk.RGBA(red=0, green=0.6, blue=0.2, alpha=1),
    'destructive_color': Gdk.RGBA(red=0.8, green=0, blue=0.1, alpha=1),
    'accent_color': Gdk.RGBA(red=0.1, green=0.3, blue=0.9, alpha=1),
    'warning_color': Gdk.RGBA(red=0.8, green=0.5, blue=0, alpha=1),
    'highlight_tag_preview': Gdk.RGBA(red=0, green=0, blue=1, alpha=1),
}


def _page_surface(shade):
    surface = cairo.ImageSurface(
        cairo.FORMAT_ARGB32, PAGE_W * HIDPI, PAGE_H * HIDPI)
    ctx = cairo.Context(surface)
    ctx.set_source_rgba(1, shade, 0, 1)
    ctx.rectangle(20, 40, 100, 60)
    ctx.fill()
    ctx.set_source_rgba(0, 0, 0, 0.5)
    ctx.rectangle(60, 160, 100, 60)
    ctx.fill()
    return surface


def _presenter(recolor=False):
    tops = [TOP + i * (PAGE_H + GAP) for i in range(4)]
    layout = SimpleNamespace(
        page_gap=GAP, border_width=1, rotation=0,
        page_heights=[PAGE_H] * 4,
        get_horizontal_margin=lambda width: int((width - PAGE_W) / 2),
        get_page_by_offset=lambda y: min(
            max(int((y - TOP) // (PAGE_H + GAP)) + 1, 1), 4),
        get_page_top=lambda page: tops[page],
        get_page_width=lambda page: PAGE_W,
        get_page_original_size=lambda page: (PAGE_W, PAGE_H))
    presenter = object.__new__(PreviewPresenter)
    presenter.preview = SimpleNamespace(
        layout=layout, rotation=0, recolor_pdf=recolor,
        poppler_document=SimpleNamespace(get_n_pages=lambda: 4),
        visible_synctex_rectangles=[], text_selection_regions=None,
        block_selection=None, showing_diff_pdf=False, diff_result=None,
        controller=SimpleNamespace(), get_area_draw_data=lambda: None)
    # 第 3 页（0-based 2）尚未渲染：两条路径都只画空白页框。
    presenter.page_renderer = SimpleNamespace(rendered_pages={
        page: [_page_surface(page / 4), PAGE_W, PAGE_H, 1, None]
        for page in (0, 1, 3)})
    presenter.view = SimpleNamespace(
        content=SimpleNamespace(
            adjustment_x=SimpleNamespace(get_page_size=lambda: WIDTH),
            adjustment_y=SimpleNamespace(get_page_size=lambda: 350),
            scrolling_offset_y=0),
        drawing_area=SimpleNamespace(
            get_width=lambda: WIDTH, get_height=lambda: HEIGHT,
            get_allocated_width=lambda: WIDTH,
            get_allocated_height=lambda: HEIGHT))
    presenter._page_textures = {}
    presenter._page_box_cache = {}
    presenter._current_time_factor = 0.0
    return presenter


def _render(paint):
    surface = cairo.ImageSurface(
        cairo.FORMAT_ARGB32, WIDTH * HIDPI, HEIGHT * HIDPI)
    ctx = cairo.Context(surface)
    ctx.scale(HIDPI, HIDPI)
    paint(ctx)
    surface.flush()
    return bytes(surface.get_data())


class GpuSnapshotTest(unittest.TestCase):

    def setUp(self):
        patcher = mock.patch.object(
            preview_presenter.ColorManager, 'get_ui_color', COLORS.get)
        patcher.start()
        self.addCleanup(patcher.stop)

    def _assert_same_pixels(self, presenter):
        snapshot = Gtk.Snapshot()
        self.assertTrue(presenter.snapshot_pages(snapshot))
        gpu_range = presenter._drawn_page_range
        gpu = _render(snapshot.to_node().draw)
        old = _render(lambda ctx: presenter.draw(
            presenter.view.drawing_area, ctx, WIDTH, HEIGHT))
        self.assertEqual(gpu_range, presenter._drawn_page_range)
        self.assertGreater(len(set(old)), 4)
        worst = max(abs(a - b) for a, b in zip(gpu, old))
        self.assertLessEqual(worst, 2)

    def test_matches_cairo_drawing(self):
        self._assert_same_pixels(_presenter())

    def test_matches_cairo_drawing_when_recolored(self):
        self._assert_same_pixels(_presenter(recolor=True))

    def _diff_presenter(self):
        presenter = _presenter()
        presenter.preview.showing_diff_pdf = True
        presenter.preview.diff_result = {'changes': []}
        presenter._diff_overlay_cache = {}
        layout = presenter.preview.layout
        layout.scale_factor = 1.0
        layout.diff_rectangles_version = 1
        layout.diff_rectangles = {
            0: [SimpleNamespace(x=10, y=20, width=50, height=12, kind='add'),
                SimpleNamespace(x=40, y=26, width=60, height=30, kind='del')],
            1: [SimpleNamespace(x=5, y=5, width=20, height=10, kind='moved'),
                SimpleNamespace(x=30, y=50, width=1, height=10,
                                kind='change')],
            # Not rendered yet: the boxes still show on the empty page.
            2: [SimpleNamespace(x=5, y=5, width=20, height=10, kind='add')]}
        return presenter

    def test_diff_boxes_match_cairo_drawing(self):
        self._assert_same_pixels(self._diff_presenter())

    def test_diff_lines_and_current_change_match_cairo_drawing(self):
        for recolor in (False, True):
            with self.subTest(recolor=recolor), mock.patch.object(
                    preview_presenter.ColorManager, 'main_window', object()):
                presenter = self._diff_presenter()
                presenter.preview.recolor_pdf = recolor
                for boxes in presenter.preview.layout.diff_rectangles.values():
                    for number, box in enumerate(boxes):
                        box.line, box.current = True, number == 1
                presenter.preview.layout.diff_rectangles[1][0].kind = 'faded'
                self._assert_same_pixels(presenter)

    def test_diff_boxes_are_only_drawn_in_the_diff_view(self):
        presenter = self._diff_presenter()
        with_boxes = Gtk.Snapshot()
        presenter.snapshot_pages(with_boxes)
        presenter.preview.showing_diff_pdf = False
        without = Gtk.Snapshot()
        presenter.snapshot_pages(without)
        self.assertNotEqual(_render(with_boxes.to_node().draw),
                            _render(without.to_node().draw))
        self._assert_same_pixels(presenter)

    def test_texture_is_reused_until_surface_changes(self):
        presenter = _presenter()
        first = presenter._get_page_texture(0)
        self.assertIs(presenter._get_page_texture(0), first)
        presenter.page_renderer.rendered_pages[0][0] = _page_surface(1)
        self.assertIsNot(presenter._get_page_texture(0), first)

    def test_render_thread_texture_matches_and_skips_main_thread_copy(self):
        presenter = _presenter()
        for page in presenter.page_renderer.rendered_pages.values():
            page.extend([None, surface_to_texture(page[0])])
        prepared = presenter.page_renderer.rendered_pages[0][6]
        self.assertIs(presenter._get_page_texture(0), prepared)
        self.assertEqual(presenter._page_textures, {})
        self._assert_same_pixels(presenter)

    def test_prepared_texture_does_not_alias_the_surface(self):
        surface = _page_surface(0.5)
        texture = surface_to_texture(surface)

        def pixels():
            downloader = Gdk.TextureDownloader.new(texture)
            downloader.set_format(Gdk.MemoryFormat.B8G8R8A8_PREMULTIPLIED)
            return downloader.download_bytes()[0].get_data()
        before = pixels()
        self.assertEqual(before, bytes(surface.get_data()))
        ctx = cairo.Context(surface)
        ctx.set_source_rgb(0, 1, 0)
        ctx.paint()
        surface.flush()
        self.assertEqual(pixels(), before)

    def test_page_range_covers_scroll_animation_like_cairo(self):
        presenter = _presenter()
        content = presenter.view.content
        content.adjustment_y = SimpleNamespace(get_page_size=lambda: 100)
        self.assertTrue(presenter.snapshot_pages(Gtk.Snapshot()))
        still = presenter._drawn_page_range
        content.scroll_anim_target_y = lambda: 3 * (PAGE_H + GAP)
        self._assert_same_pixels(presenter)
        self.assertGreater(presenter._drawn_page_range[1], still[1])

    def test_evicted_page_releases_texture(self):
        presenter = _presenter()
        presenter.snapshot_pages(Gtk.Snapshot())
        self.assertIn(0, presenter._page_textures)
        del presenter.page_renderer.rendered_pages[0]
        presenter.snapshot_pages(Gtk.Snapshot())
        self.assertNotIn(0, presenter._page_textures)

    def test_highlights_and_rotation_fall_back_to_cairo(self):
        for name, value in (
                ('rotation', 90), ('text_selection_regions', {0: [1]}),
                ('block_selection', object()), ('search_rectangles', {0: [1]}),
                ('get_area_draw_data', lambda: object())):
            with self.subTest(name):
                presenter = _presenter()
                setattr(presenter.preview, name, value)
                self.assertFalse(presenter.snapshot_pages(Gtk.Snapshot()))

    def test_synctex_falls_back_only_while_visible(self):
        presenter = _presenter()
        presenter.preview.visible_synctex_rectangles = [object()]
        self.assertTrue(presenter.snapshot_pages(Gtk.Snapshot()))
        presenter._current_time_factor = 0.5
        self.assertFalse(presenter.snapshot_pages(Gtk.Snapshot()))


if __name__ == '__main__':
    unittest.main()
