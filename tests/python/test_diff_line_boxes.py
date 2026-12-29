#!/usr/bin/env python3
# coding: utf-8

# Copyright (C) 2026-present Sam-Fic
# SPDX-License-Identifier: GPL-3.0-or-later

'''The boxes of a change follow its words, line by line.'''

import os
import sys
import unittest
from types import SimpleNamespace

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from setzer.helpers import latexdiff_compare, phitex_compare
from setzer.helpers.diff_line_boxes import PageLetters, change_line_boxes

# Two columns of 200 pt with a gap of 20 pt, letters of 5 x 10 pt.
LEFT, RIGHT, LINE = 50, 270, 12


def mark(x, line, page=1, **changes):
    position = {'page': page, 'x': x, 'y': 100 + line * LINE,
                'font_size': 10, 'margin': 50, 'text_width': 420,
                'line_width': 200, 'column_width': 200, 'column_gap': 20}
    return dict(position, **changes)


def letters(rows, coloured=lambda x, line: True):
    '''Letters for (first x, last x, line) rows; the baseline is the mark's y.'''
    boxes, colours = [], []
    for first, last, line in rows:
        for x in range(first, last, 5):
            bottom = 100 + line * LINE + 2
            boxes.append((x, bottom - 10, x + 5, bottom))
            colours.append(coloured(x, line))
    return PageLetters(520, 700, boxes, colours)


def full_page(coloured=lambda x, line: True):
    return letters([(column, column + 200, line) for line in range(10)
                    for column in (LEFT, RIGHT)], coloured)


class LineBoxesTest(unittest.TestCase):

    def lines(self, start, end, page=None, **pages):
        found = change_line_boxes(
            {'a': (start, end)}, pages.get('pages') or {1: page or full_page()})
        return [(p, round(x0), round(x1), round((y1 - 102) / LINE))
                for p, x0, _y0, x1, y1 in found.get('a', [])]

    def test_one_line(self):
        self.assertEqual(self.lines(mark(100, 2), mark(150, 2)),
                         [(1, 99, 151, 2)])

    def test_several_lines_stay_in_their_column(self):
        self.assertEqual(
            self.lines(mark(200, 2), mark(80, 4)),
            [(1, 199, 251, 2), (1, 49, 251, 3), (1, 49, 81, 4)])

    def test_from_one_column_into_the_next(self):
        self.assertEqual(
            self.lines(mark(200, 9), mark(300, 0)),
            [(1, 199, 251, 9), (1, 269, 301, 0)])

    def test_over_a_page_break(self):
        self.assertEqual(
            self.lines(mark(400, 9), mark(80, 0, page=2),
                       pages={1: full_page(), 2: full_page()}),
            [(1, 399, 471, 9), (2, 49, 81, 0)])

    def test_only_coloured_letters_count(self):
        page = full_page(lambda x, line: line == 3 and x < 100)
        self.assertEqual(self.lines(mark(200, 2), mark(80, 4), page),
                         [(1, 49, 101, 3)])

    def test_text_over_both_columns(self):
        wide = dict(line_width=420)
        page = letters([(50, 470, 0), (50, 470, 1)])
        self.assertEqual(
            self.lines(mark(400, 0, **wide), mark(100, 1, **wide), page),
            [(1, 399, 471, 0), (1, 49, 101, 1)])

    def test_table_cell_does_not_reach_its_neighbours(self):
        page = letters([(50, 90, 0), (50, 90, 1), (120, 160, 0),
                        (120, 160, 1)])
        cell = dict(line_width=42)
        self.assertEqual(
            self.lines(mark(50, 0, **cell), mark(90, 1, **cell), page),
            [(1, 49, 91, 0), (1, 49, 91, 1)])

    def test_table_cell_across_the_gap_between_the_columns(self):
        # The cell goes from 240 to 290, the gap from 250 to 270.
        page = letters([(240, 290, 0), (240, 290, 1), (300, 340, 0),
                        (50, 90, 5), (300, 340, 5)])
        cell = dict(line_width=50)
        self.assertEqual(
            self.lines(mark(240, 0, **cell), mark(285, 1, **cell), page),
            [(1, 239, 291, 0), (1, 239, 286, 1)])

    def test_change_inside_another_keeps_its_letters(self):
        found = change_line_boxes(
            {'long': (mark(50, 0), mark(250, 4)),
             'short': (mark(100, 2), mark(150, 2))}, {1: full_page()})
        self.assertEqual(len(found['short']), 1)
        middle = [box for box in found['long']
                  if abs(box[2] - found['short'][0][2]) < 1]
        self.assertTrue(all(box[3] <= 101 or box[1] >= 149
                            for box in middle))

    def test_no_letters_and_reversed_marks(self):
        self.assertEqual(self.lines(mark(100, 40), mark(150, 40)), [])
        self.assertEqual(self.lines(mark(100, 4), mark(150, 2)), [])


class PayloadTest(unittest.TestCase):

    def test_rectangles_carry_the_lines(self):
        change = {'n': 1, 'page': 1, 'bbox': [1, 2, 3, 4], 'kind': 'add',
                  'lines': [[1, 1, 2, 3, 4]]}
        with_lines, = phitex_compare.changes_to_rectangles([change])
        self.assertEqual(with_lines['lines'], [[1, 1, 2, 3, 4]])
        del change['lines']
        without, = phitex_compare.changes_to_rectangles([change])
        self.assertNotIn('lines', without)

    def test_mark_position_reads_the_aux_properties(self):
        labels = latexdiff_compare.parse_aux_labels(
            '\\zref@newlabel{nsd:3:a}{\\posx{4736286}\\posy{4736286}'
            '\\nsdph{722.7pt}\\nsdpw{614pt}\\nsdlm{0.0pt}\\nsdtw{400.0pt}'
            '\\nsdfs{10}\\nsdlw{190.0pt}\\nsdcw{190.0pt}\\nsdcs{20.0pt}'
            '\\abspage{2}}')
        position = latexdiff_compare.mark_position(labels[(3, 'a')])
        self.assertEqual(position['page'], 2)
        self.assertAlmostEqual(position['x'], 72, places=2)
        self.assertAlmostEqual(position['y'], 720 - 72, places=2)
        self.assertAlmostEqual(position['column_width'], 189.3, places=1)

    def test_unreadable_pdf_is_no_error(self):
        from setzer.helpers import diff_line_boxes
        self.assertEqual(diff_line_boxes.line_boxes_for_pdf(
            '/nonexistent.pdf', {0: (mark(1, 1), mark(2, 1))}), {})


class AddedTextColorTest(unittest.TestCase):

    SOURCE = ('\\documentclass{article}\n'
              '\\definecolor{BLUE}{rgb}{0,0,1} %DIF PREAMBLE\n'
              '\\providecommand{\\DIFaddtex}[1]{{\\protect\\color{blue}#1}}'
              ' %DIF PREAMBLE\n'
              '\\newcommand{\\mine}{\\color{blue}}\n'
              '\\begin{document}\n\\color{blue}x\n\\end{document}\n')

    def test_only_the_definition_of_latexdiff_changes(self):
        result = latexdiff_compare.color_changed_text(self.SOURCE)
        self.assertEqual(result.count('\n'), self.SOURCE.count('\n'))
        lines = result.split('\n')
        self.assertIn('\\definecolor{DIFnew}', lines[1])
        self.assertIn('\\color{DIFnew}#1', lines[2])
        self.assertEqual(lines[3:], self.SOURCE.split('\n')[3:])

    def test_color_blind_friendly_colors(self):
        source = self.SOURCE.replace(
            '\\newcommand', '\\providecommand{\\DIFdeltex}[1]{{\\protect'
            '\\color{red}#1}} %DIF PREAMBLE\n\\newcommand')
        normal = latexdiff_compare.color_changed_text(source)
        friendly = latexdiff_compare.color_changed_text(source, True)
        self.assertIn('{DIFnew}{rgb}{0,0.52,0.18}', normal)
        self.assertIn('{DIFold}{rgb}{1,0,0}', normal)
        self.assertIn('{DIFnew}{rgb}{0,0.35,0.75}', friendly)
        self.assertIn('{DIFold}{rgb}{0.78,0.34,0}', friendly)
        self.assertIn('\\color{DIFold}#1', friendly)

    def test_unknown_definitions_stay_as_they_are(self):
        source = self.SOURCE.replace('\\definecolor{BLUE}{rgb}{0,0,1}', '')
        self.assertEqual(latexdiff_compare.color_changed_text(source), source)


class ColorSwitchTest(unittest.TestCase):
    '''The diff is typeset again when its text has the other colours.'''

    def presenter(self, setting=True, result=False, running=False,
                  modified=False, mode='diff', **more):
        from setzer.workspace.preview_panel.preview_panel_presenter import (
            PreviewPanelPresenter)
        calls = []
        presenter = PreviewPanelPresenter.__new__(PreviewPanelPresenter)
        presenter.mode = mode
        presenter._diff_colors_timer = None
        presenter.workspace = SimpleNamespace(
            settings=SimpleNamespace(get_value=lambda *_key: setting),
            actions=SimpleNamespace(actions={}))
        preview = SimpleNamespace(
            diff_result=dict({'color_blind': result}, **more))
        review = SimpleNamespace(
            is_query_running=lambda: running,
            forget_comparison=lambda: calls.append('forget'))
        document = SimpleNamespace(source_buffer=SimpleNamespace(
            get_modified=lambda: modified))
        presenter._target_preview = lambda: preview
        presenter._target_diff_review = lambda: review
        presenter._target_document = lambda: document
        presenter._request_diff_refresh = (
            lambda notify=True: calls.append('refresh'))
        return presenter, calls

    def calls(self, **state):
        from unittest import mock
        from setzer.workspace.preview_panel import preview_panel_presenter
        presenter, calls = self.presenter(**state)
        with mock.patch.object(preview_panel_presenter, 'toast') as toast, \
                mock.patch.object(preview_panel_presenter.GLib, 'timeout_add',
                                  return_value=7), \
                mock.patch('builtins._', lambda text: text, create=True):
            presenter._sync_diff_colors()
            if toast.show.called:
                calls.append('toast')
        if presenter._diff_colors_timer == 7:
            calls.append('later')
        return calls

    def test_other_colors(self):
        self.assertEqual(self.calls(), ['forget', 'refresh'])

    def test_nothing_to_do(self):
        self.assertEqual(self.calls(result=True), [])
        self.assertEqual(self.calls(result=None), [])
        self.assertEqual(self.calls(mode='pdf'), [])
        self.assertEqual(self.calls(source='git'), [])

    def test_running_comparison_is_waited_for(self):
        self.assertEqual(self.calls(running=True), ['later'])
        # Its result may have the other colours, whatever is shown now.
        self.assertEqual(self.calls(running=True, result=True), ['later'])

    def test_unsaved_text_is_not_saved(self):
        self.assertEqual(self.calls(modified=True), ['forget', 'toast'])


class DrawnBoxesTest(unittest.TestCase):
    '''Which changes get a box in the PDF.'''

    def drawn(self, visible=None, **state):
        from setzer.document.preview.preview_layouter import PreviewLayouter
        rectangles = [
            {'page': 1, 'h': 0, 'v': 10, 'width': 5, 'height': 5,
             'kind': kind, 'lines': [(1, number * 10, 0, 5, 5)]}
            for number, kind in enumerate(('change', 'moved', 'add', 'del'))]
        # Without lines (PhiTeX, or nothing to see): always a box.
        rectangles.append({'page': 1, 'h': 40, 'v': 10, 'width': 5,
                           'height': 5, 'kind': 'add'})
        preview = SimpleNamespace(
            diff_rectangles=rectangles,
            visible_diff_rectangles=lambda: [
                rectangles[index] for index in visible or range(5)],
            **state)
        layout = SimpleNamespace(scale_factor=1.0)
        PreviewLayouter.update_diff_rectangles(
            SimpleNamespace(preview=preview), layout)
        return [(int(box.x // 10), box.kind, box.current)
                for box in layout.diff_rectangles[0]]

    def test_only_moved_text_has_a_box_by_itself(self):
        self.assertEqual(self.drawn(),
                         [(1, 'moved', False), (4, 'add', False)])

    def test_current_and_hovered_change_have_a_box(self):
        self.assertEqual(
            self.drawn(diff_change_index=0, diff_hover_index=3),
            [(0, 'change', True), (1, 'moved', False), (3, 'del', False),
             (4, 'add', False)])

    def test_accepted_changes_are_faded(self):
        self.assertEqual(
            self.drawn(visible=[1, 2, 4]),
            [(0, 'faded', False), (3, 'faded', False), (1, 'moved', False),
             (4, 'add', False)])


if __name__ == '__main__':
    unittest.main()
