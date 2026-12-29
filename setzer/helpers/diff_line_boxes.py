#!/usr/bin/env python3
# coding: utf-8

# Copyright (C) 2026-present Sam-Fic
# SPDX-License-Identifier: GPL-3.0-or-later

'''Boxes that follow the changed words, line by line.

The position marks of a change only say where it starts and ends. One rectangle
around both covers text that did not change as soon as the change runs over
more than one line, and both columns of a two-column page. latexdiff colours
the changed words, so the letters of the PDF tell exactly where they are.
'''

import pathlib

import numpy as np

# Difference between the strongest and weakest colour channel (0..1) from
# which a letter counts as coloured.
_COLOURED = 0.4
_PADDING = 0.8


class PageLetters(object):
    '''Letters of one page: boxes (points, y down) and which are coloured.'''

    def __init__(self, width, height, boxes, coloured):
        self.width = width
        self.height = height
        boxes = np.asarray(boxes, dtype=float).reshape(-1, 4)
        self.boxes = boxes
        self.coloured = np.asarray(coloured, dtype=bool)
        self.x = (boxes[:, 0] + boxes[:, 2]) / 2
        self.y = (boxes[:, 1] + boxes[:, 3]) / 2
        self.any_coloured = bool(self.coloured.any())


def read_page_letters(document, page_number):
    '''PageLetters of a 1-based page of a Poppler document, or None.'''
    page = document.get_page(page_number - 1)
    if page is None:
        return None
    found, rectangles = page.get_text_layout()
    text = page.get_text() or ''
    if not found or len(rectangles) != len(text):
        return None
    coloured = [False] * len(text)
    skipped = [character.isspace() for character in text]
    for run in page.get_text_attributes():
        channels = (run.color.red, run.color.green, run.color.blue)
        if (max(channels) - min(channels)) / 65535.0 < _COLOURED:
            continue
        first, last = run.start_index, min(run.end_index + 1, len(text))
        # The wavy underline of added text is made of small dots.
        underline = not text[first:last].replace(':', '').strip()
        for index in range(first, last):
            coloured[index] = True
            skipped[index] = skipped[index] or underline
    keep = [index for index, skip in enumerate(skipped) if not skip]
    width, height = page.get_size()
    return PageLetters(
        width, height,
        [(rectangles[i].x1, rectangles[i].y1, rectangles[i].x2,
          rectangles[i].y2) for i in keep],
        [coloured[i] for i in keep])


def _has_columns(mark):
    '''Whether the text at this mark is set in one of two columns.

    A float over both columns has the usual column width, but longer lines.
    '''
    column = mark['column_width']
    return bool(column and column < mark['text_width'] - 1
                and (mark.get('line_width') or 0) <= column + 1)


def _column(mark, x):
    '''(number, left, right) of the column at x.'''
    left, width = mark['margin'], mark['text_width']
    column, gap = mark['column_width'], mark['column_gap']
    if not _has_columns(mark):
        return 0, left, left + width
    number = 1 if x > left + column + gap / 2 else 0
    start = left + number * (column + gap)
    return number, start, start + column


def _in_table_cell(start, end):
    '''Whether both marks are in one narrow box, such as a table cell.

    Such a box can lie across the gap between the columns of the page.
    '''
    line = start.get('line_width')
    return bool(line and line < 0.6 * (start['column_width']
                                       or start['text_width'])
                and start['page'] == end['page']
                and abs(end['x'] - start['x']) <= line + 2
                and end['y'] >= start['y'] - 0.5 * start['font_size'])


def change_areas(start, end):
    '''Parts of the pages between two marks.

    Each is (page, left, right, top line, start x, bottom line, end x), with
    None for "from the top" and "to the bottom" of that column.
    '''
    first, left, right = _column(start, start['x'])
    last, end_left, end_right = _column(end, end['x'])
    half = 0.5 * start['font_size']
    if _in_table_cell(start, end):
        first = last = 0
        left, right = start['margin'], start['margin'] + start['text_width']
    if start['page'] == end['page'] and first == last:
        if end['y'] < start['y'] - half:
            return []
        # Table cells and other narrow boxes: neither mark can be further
        # from the edges of its line than the line is wide.
        line = start.get('line_width')
        if line and line < right - left - 1:
            left = max(left, max(start['x'], end['x']) - line - 2)
            right = min(right, min(start['x'], end['x']) + line + 2)
        return [(start['page'], left, right, start['y'], start['x'],
                 end['y'], end['x'])]
    if (end['page'], last) < (start['page'], first):
        return []
    two = _has_columns(start)
    areas = [(start['page'], left, right, start['y'], start['x'], None, None)]
    page, number = start['page'], first
    while True:
        page, number = (page, 1) if two and number == 0 else (page + 1, 0)
        if (page, number) == (end['page'], last):
            break
        if (page, number) > (end['page'], last):
            return []
        near = start['margin'] + number * (
            start['column_width'] + start['column_gap'])
        areas.append((page, near, near + (start['column_width'] if two
                                          else start['text_width']),
                      None, None, None, None))
    areas.append((end['page'], end_left, end_right, None, None,
                  end['y'], end['x']))
    return areas


def _letters_in_area(letters, area, font_size):
    _page, left, right, top, start_x, bottom, end_x = area
    middle = 0.28 * font_size
    half = 0.55 * font_size
    inside = (letters.x >= left - 3) & (letters.x <= right + 3)
    if top is not None:
        distance = letters.y - (top - middle)
        inside &= (distance > half) | (
            (distance >= -half) & (letters.x >= start_x - 0.5))
    if bottom is not None:
        distance = letters.y - (bottom - middle)
        inside &= (distance < -half) | (
            (distance <= half) & (letters.x <= end_x + 0.5))
    return inside


def _area_size(area, page_height):
    _page, left, right, top, start_x, bottom, end_x = area
    if top is not None and bottom is not None and abs(top - bottom) < 1:
        return 10.0 * max(end_x - start_x, 1.0)
    top = 0.0 if top is None else top
    bottom = page_height if bottom is None else bottom
    return (right - left) * (bottom - top + 10.0)


def _line_boxes(boxes, font_size):
    '''Group letter boxes into one box per line (and per table column).'''
    middles = (boxes[:, 1] + boxes[:, 3]) / 2
    lines = []
    current, reference = [], None
    for index in np.argsort(middles, kind='stable'):
        if reference is not None and (
                middles[index] - reference > 0.5 * font_size):
            lines.append(current)
            current = []
        if not current:
            reference = middles[index]
        current.append(index)
    if current:
        lines.append(current)
    result = []
    for line in lines:
        letters = boxes[line]
        letters = letters[np.argsort(letters[:, 0], kind='stable')]
        begin = 0
        reach = letters[0, 2]
        for index in range(1, len(letters) + 1):
            if (index < len(letters)
                    and letters[index, 0] - reach <= 2.5 * font_size):
                reach = max(reach, letters[index, 2])
                continue
            part = letters[begin:index]
            result.append((part[:, 0].min() - _PADDING, part[:, 1].min(),
                           part[:, 2].max() + _PADDING, part[:, 3].max()))
            if index < len(letters):
                begin, reach = index, letters[index, 2]
    return result


def change_line_boxes(marks, pages):
    '''Boxes of all changes: {key: [(page, x0, y0, x1, y1), ...]}.

    ``marks`` maps a key to its (start, end) mark, ``pages`` a page number to
    its PageLetters. A change without letters of its own is left out.
    '''
    by_page = {}
    for key, (start, end) in marks.items():
        letters = pages.get(start['page'])
        height = letters.height if letters is not None else 800.0
        for order, area in enumerate(change_areas(start, end)):
            by_page.setdefault(area[0], []).append(
                (_area_size(area, height), key, order, area,
                 start['font_size']))
    found = {}
    for page, areas in by_page.items():
        letters = pages.get(page)
        if letters is None or not len(letters.boxes):
            continue
        free = np.ones(len(letters.boxes), dtype=bool)
        if letters.any_coloured:
            free &= letters.coloured
        # The smallest area first: a change inside a figure or a table cell
        # keeps its letters when a longer change runs around it.
        for _size, key, order, area, font_size in sorted(
                areas, key=lambda item: item[:1] + (str(item[1]), item[2])):
            mine = free & _letters_in_area(letters, area, font_size)
            if not mine.any():
                continue
            free &= ~mine
            found.setdefault(key, []).append(
                (page, order, _line_boxes(letters.boxes[mine], font_size)))
    return {key: [(page,) + tuple(round(float(value), 3) for value in box)
                  for page, _order, boxes in sorted(
                      parts, key=lambda part: part[:2])
                  for box in boxes]
            for key, parts in found.items()}


def line_boxes_for_pdf(pdf_path, marks):
    '''change_line_boxes() for a PDF file; {} when it cannot be read.'''
    if not pdf_path or not marks:
        return {}
    try:
        import gi
        gi.require_version('Poppler', '0.18')
        from gi.repository import Poppler
        document = Poppler.Document.new_from_file(
            pathlib.Path(pdf_path).resolve().as_uri(), None)
        count = document.get_n_pages()
        wanted = set()
        for start, end in marks.values():
            wanted.update(range(max(start['page'], 1),
                                min(end['page'], count) + 1))
        pages = {page: read_page_letters(document, page)
                 for page in sorted(wanted)}
    except Exception:
        # Without the letters the plain rectangles are still right enough.
        return {}
    return change_line_boxes(marks, pages)
