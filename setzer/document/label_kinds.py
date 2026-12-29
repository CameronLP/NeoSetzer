#!/usr/bin/env python3
# coding: utf-8

# Copyright (C) 2026-present Sam-Fic
# SPDX-License-Identifier: GPL-3.0-or-later

r'''What a \label is for, going by the usual prefixes such as "fig:".'''

import re

_KINDS = {
    'figure': ('fig', 'figs', 'figure', 'subfig', 'sfig', 'img', 'image', 'plot'),
    'table': ('tab', 'tabs', 'table', 'tbl', 'subtab'),
    'equation': ('eq', 'eqs', 'eqn', 'equ', 'equation'),
    'section': ('sec', 'sect', 'section', 'subsec', 'ssec', 'subsection',
                'subsubsec', 'sssec', 'subsubsection', 'ch', 'chap', 'chapter',
                'part', 'par', 'app', 'apx', 'appendix'),
}
_KIND_BY_PREFIX = {
    prefix: kind for kind, prefixes in _KINDS.items() for prefix in prefixes}
_PREFIX_REGEX = re.compile(r'([a-z]+)[:_.\-]', re.IGNORECASE)


def get_label_kind(name):
    '''One of figure, table, equation, section and other.'''
    match = _PREFIX_REGEX.match(name)
    if match is None:
        return 'other'
    return _KIND_BY_PREFIX.get(match.group(1).lower(), 'other')
