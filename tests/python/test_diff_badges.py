#!/usr/bin/env python3
# coding: utf-8

# Copyright (C) 2026-present Sam-Fic
# SPDX-License-Identifier: GPL-3.0-or-later

'''PDF diff 改动编号角标：编号、当前项压暗与点击跳转。'''

import ast
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
SOURCE_PATH = ROOT / 'setzer/document/preview/preview_diff_badges.py'
SOURCE = SOURCE_PATH.read_text(encoding='utf-8')

METHODS = ['_update_current_states', '_current_index', '_clear_buttons',
           'hit_test']


def load():
    tree = ast.parse(SOURCE)
    namespace = {'_DIMMED_CLASS': 'diff-badge-dimmed'}
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name == 'badge_entry':
            exec(compile(ast.Module(body=[node], type_ignores=[]),
                         str(SOURCE_PATH), 'exec'), namespace)
    cls = next(node for node in tree.body
               if isinstance(node, ast.ClassDef)
               and node.name == 'PreviewDiffBadges')
    for node in cls.body:
        if isinstance(node, ast.FunctionDef) and node.name in METHODS:
            exec(compile(ast.Module(body=[node], type_ignores=[]),
                         str(SOURCE_PATH), 'exec'), namespace)
    return namespace


NS = load()


class FakeButton:

    def __init__(self, label=''):
        self.label = label
        self.css_classes = set()
        self.parent = None

    def add_css_class(self, name):
        self.css_classes.add(name)

    def remove_css_class(self, name):
        self.css_classes.discard(name)

    def get_parent(self):
        return self.parent

    def unparent(self):
        self.parent = None


class FakePreview:

    def __init__(self):
        self.diff_change_index = None
        self.jump_calls = []

    def jump_to_diff_change(self, index):
        self.jump_calls.append(index)
        return True


class FakeLayer:

    def __init__(self):
        self.preview = FakePreview()
        self._buttons = dict()
        self._spare_buttons = list()
        self._index_by_button = dict()
        self._hit_markers = list()
        self._shutdown = False


for _name, _fn in NS.items():
    if _name in METHODS:
        setattr(FakeLayer, _name, _fn)


class BadgeEntryTest(unittest.TestCase):

    def test_uses_compare_change_number_and_top_left_anchor(self):
        rectangle = {'page': 2, 'h': 10, 'v': 40, 'width': 30,
                     'height': 8, 'kind': 'add', 'n': 7,
                     'block_id': 'block-7'}
        entry = NS['badge_entry'](rectangle, 0)
        self.assertEqual(entry['text'], '7')
        self.assertEqual(entry['key'], 'block-7')
        self.assertEqual(entry['index'], 0)
        self.assertEqual(entry['page'], 1)
        # 左上角 = (h, v - height)，top-down points（与 AI 批注同一锚点）
        self.assertEqual(entry['rect'], (10, 32))

    def test_falls_back_to_visible_index_without_change_number(self):
        rectangle = {'page': 1, 'h': 0, 'v': 20, 'width': 10,
                     'height': 5, 'n': None}
        entry = NS['badge_entry'](rectangle, 2)
        self.assertEqual(entry['text'], '3')
        self.assertEqual(entry['key'], ('idx', 2))
        self.assertEqual(entry['page'], 0)


def make_layer():
    layer = FakeLayer()
    first, second, third = FakeButton(), FakeButton(), FakeButton()
    layer._index_by_button = {
        first: 0, second: 1, third: 2,
    }
    return layer, (first, second, third)


class CurrentStateTest(unittest.TestCase):

    def _layer(self):
        return make_layer()

    def test_only_current_badge_keeps_normal_colour(self):
        layer, (first, second, third) = self._layer()
        layer.preview.diff_change_index = 1
        layer._update_current_states()
        self.assertIn('diff-badge-dimmed', first.css_classes)
        self.assertNotIn('diff-badge-dimmed', second.css_classes)
        self.assertIn('diff-badge-dimmed', third.css_classes)

    def test_invalid_index_treats_first_as_current(self):
        layer, (first, second, third) = self._layer()
        layer.preview.diff_change_index = None
        layer._update_current_states()
        self.assertNotIn('diff-badge-dimmed', first.css_classes)
        self.assertIn('diff-badge-dimmed', second.css_classes)


class HitTest(unittest.TestCase):

    def _layer(self):
        layer, _buttons = make_layer()
        layer._hit_markers = [
            {'index': 1, 'text': '7', 'canvas_rect': (10, 20, 20, 20)},
            {'index': 2, 'text': '9', 'canvas_rect': (14, 24, 20, 20)},
        ]
        layer.preview.showing_diff_pdf = True
        return layer

    def test_hit_returns_topmost_marker_and_index(self):
        layer = self._layer()
        marker = layer.hit_test(15, 25)
        self.assertIsNotNone(marker)
        self.assertEqual(marker['index'], 2)

    def test_hit_outside_returns_none(self):
        layer = self._layer()
        self.assertIsNone(layer.hit_test(5, 5))

    def test_outside_diff_view_ignores_markers(self):
        layer = self._layer()
        layer.preview.showing_diff_pdf = False
        self.assertIsNone(layer.hit_test(15, 25))


class WiringGuardTest(unittest.TestCase):

    def test_badges_follow_visible_diff_rectangles_and_layout(self):
        self.assertIn('visible_diff_rectangles()', SOURCE)
        self.assertIn("if not getattr(preview, 'showing_diff_pdf', False):",
                      SOURCE)
        self.assertIn('annotation_geometry.layout_badges(', SOURCE)
        self.assertIn("add_css_class('preview-diff-badge')", SOURCE)
        self.assertIn('set_can_target(False)', SOURCE)

    def test_controller_handles_badge_click_before_selection(self):
        controller = (ROOT / 'setzer/document/preview/preview_controller.py'
                      ).read_text(encoding='utf-8')
        self.assertIn('def _diff_badge_at', controller)
        press = controller.index('def on_primary_button_press')
        release = controller.index('def on_primary_button_release')
        block = controller[press:release]
        badge = block.index('_diff_badge_at')
        selection = block.index('begin_text_selection')
        self.assertLess(badge, selection)
        self.assertIn('jump_to_diff_change', block)

    def test_preview_owns_and_shuts_down_badge_layer(self):
        source = (ROOT / 'setzer/document/preview/preview.py').read_text(
            encoding='utf-8')
        self.assertIn('preview_diff_badges.PreviewDiffBadges(self)', source)
        self.assertIn('self.diff_badges.shutdown()', source)

    def test_dimmed_badge_uses_dim_token(self):
        css = (ROOT / 'data/resources/style_gtk.css').read_text(
            encoding='utf-8')
        self.assertIn('.preview-diff-badge.diff-badge-dimmed', css)
        self.assertIn('var(--setzer-opacity-dim)', css)


class SyncButton(FakeButton):

    created = 0

    def __init__(self, label=''):
        super().__init__(label)
        SyncButton.created += 1
        self.visible = True
        self.position = None

    def get_label(self):
        return self.label

    def set_label(self, label):
        self.label = label

    def set_visible(self, visible):
        self.visible = visible

    def measure(self, _orientation, _size):
        size = (6 + 8 * len(self.label)) if self.visible else 0
        return size, size, -1, 18

    def set_can_focus(self, _value):
        pass

    set_can_target = set_tooltip_text = set_can_focus

    def update_property(self, _properties, _values):
        pass


class NearbyPagesTest(unittest.TestCase):
    '''Badges exist only for the pages around the viewport.'''

    PAGE, PER_PAGE, PAGES = 1000, 10, 20

    def setUp(self):
        from types import SimpleNamespace as NS_
        import sys
        sys.path.insert(0, str(ROOT))
        from setzer.document.preview import annotation_geometry
        SyncButton.created = 0
        self.idle = []
        tree = ast.parse(SOURCE)
        cls = next(node for node in tree.body
                   if isinstance(node, ast.ClassDef)
                   and node.name == 'PreviewDiffBadges')
        cls.body = [node for node in cls.body
                    if not (isinstance(node, ast.FunctionDef)
                            and node.name == '__init__')]
        glib = NS_(PRIORITY_HIGH_IDLE=100, PRIORITY_DEFAULT_IDLE=200,
                   idle_add=lambda function, priority: (
                       self.idle.append(function) or len(self.idle)))
        gtk = NS_(Button=SyncButton,
                  Orientation=NS_(HORIZONTAL=0, VERTICAL=1),
                  AccessibleProperty=NS_(LABEL=0))
        namespace = {'GLib': glib, 'Gtk': gtk, 'BADGE_HEIGHT': 18,
                     '_': lambda text: text,
                     '_DIMMED_CLASS': 'dim', '_HOVERED_CLASS': 'hover',
                     '_CROWDED_PAGE': 12,
                     'badge_entry': NS['badge_entry'],
                     'annotation_geometry': annotation_geometry}
        exec(compile(ast.Module(body=[cls], type_ignores=[]),
                     str(SOURCE_PATH), 'exec'), namespace)
        self.rectangles = [
            {'page': page + 1, 'h': 50, 'v': 20 + 30 * row, 'width': 30,
             'height': 10, 'n': page * self.PER_PAGE + row + 1,
             'block_id': 'b{}-{}'.format(page, row)}
            for page in range(self.PAGES) for row in range(self.PER_PAGE)]
        self.content = NS_(
            scrolling_offset_y=0, height=800,
            add_overlay_widget=lambda button: setattr(button, 'parent', self),
            move_overlay_widget=lambda button, x, y: setattr(
                button, 'position', (x, y)))
        layout = NS_(
            scale_factor=1.0, get_horizontal_margin=lambda width: 0,
            get_page_top=lambda page: page * self.PAGE,
            get_page_by_offset=lambda y: min(
                int(y // self.PAGE) + 1, self.PAGES))
        self.layer = namespace['PreviewDiffBadges'].__new__(
            namespace['PreviewDiffBadges'])
        self.layer.__dict__.update(
            _buttons={}, _spare_buttons=[], _page_range=None,
            _index_by_button={}, _hit_markers=[], _hover_index=None,
            _sync_idle_id=None, _shutdown=False, _crowded=False,
            preview=NS_(showing_diff_pdf=True, diff_change_index=0,
                        layout=layout, page_sizes=[(600, 980)] * self.PAGES,
                        visible_diff_rectangles=lambda: self.rectangles,
                        view=NS_(content=self.content,
                                 get_viewport_width=lambda: 600)))
        self.layer._sync()

    def _scroll(self, offset):
        self.content.scrolling_offset_y = offset
        self.layer.on_scrolling_offset_changed()
        while self.idle:
            self.idle.pop(0)()

    def _shown(self):
        return {button.label: button for button in self.layer._buttons.values()
                if button.visible}

    def test_far_pages_have_no_badges(self):
        self.assertEqual(set(self._shown()),
                         {str(n) for n in range(1, 2 * self.PER_PAGE + 1)})

    def test_scrolling_shows_every_page_and_reuses_buttons(self):
        for offset in list(range(0, 19200, 300)) + [0, 19200, 7000]:
            self._scroll(offset)
            shown = self._shown()
            for page in {offset // self.PAGE,
                         min((offset + 800) // self.PAGE, self.PAGES - 1)}:
                for row in range(self.PER_PAGE):
                    button = shown[str(page * self.PER_PAGE + row + 1)]
                    self.assertEqual(
                        int(button.position[1] // self.PAGE), page)
        self.assertLessEqual(SyncButton.created, 5 * self.PER_PAGE)

    def test_click_after_scrolling_gives_the_right_change(self):
        self._scroll(7000)
        x, y = self._shown()['75'].position
        marker = self.layer.hit_test(x + 2, y + 2)
        self.assertEqual((marker['text'], marker['index']), ('75', 74))

    def test_current_and_hovered_badge_after_scrolling(self):
        self.layer.set_hovered(5)
        self.layer.preview.diff_change_index = 74
        self._scroll(7000)
        shown = self._shown()
        self.assertEqual([label for label, button in shown.items()
                          if 'dim' not in button.css_classes], ['75'])
        self.assertFalse(any('hover' in button.css_classes
                             for button in shown.values()))

    def _crowd_page_1(self):
        self.rectangles[:0] = [
            {'page': 1, 'h': 200, 'v': 20 + 10 * row, 'width': 30,
             'height': 10, 'n': 1000 + row, 'block_id': 'crowd%d' % row}
            for row in range(20)]
        self.layer._sync()

    def _run_idle(self):
        while self.idle:
            self.idle.pop(0)()

    def test_crowded_page_shows_only_the_current_number(self):
        self._crowd_page_1()
        page_2 = {str(n) for n in range(11, 21)}
        self.assertEqual(set(self._shown()), page_2 | {'1000'})
        self.layer.preview.diff_change_index = 5
        self.layer.on_diff_position_changed()
        self._run_idle()
        self.assertEqual(set(self._shown()), page_2 | {'1005'})

    def test_crowded_page_shows_the_number_under_the_pointer(self):
        self._crowd_page_1()
        self.layer.set_hovered(7)
        self._run_idle()
        shown = self._shown()
        self.assertIn('1007', shown)
        self.assertIn('hover', shown['1007'].css_classes)
        self.layer.set_hovered(None)
        self._run_idle()
        self.assertNotIn('1007', self._shown())

    def test_crowded_page_keeps_undecided_numbers(self):
        self.layer.preview.diff_undecided_blocks = {'crowd9'}
        self._crowd_page_1()
        self.assertIn('1009', self._shown())

    def test_small_scroll_does_no_work(self):
        self.content.scrolling_offset_y = 100
        self.layer.on_scrolling_offset_changed()
        self.assertEqual(self.idle, [])

    def test_leaving_the_diff_view_removes_all_buttons(self):
        self._scroll(7000)
        buttons = [*self.layer._buttons.values(), *self.layer._spare_buttons]
        self.layer.preview.showing_diff_pdf = False
        self.layer._sync()
        self.assertTrue(all(button.parent is None for button in buttons))
        self.assertEqual(self.layer._spare_buttons, [])


if __name__ == '__main__':
    unittest.main()