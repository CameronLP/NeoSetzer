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
# along with this program. If not, see <http://www.gnu.org/licenses/>

'''document_stats 的文案格式化。刻意不 import gi，便于单元测试。

国际化方案：定义模块级 ``_`` 函数，运行时委托 ``builtins._``
（由 setzer.in 入口注入 ``trans.gettext``）。用 ``_`` 而非自定义
``_tr`` 包装器：xgettext 默认识别 ``_`` 关键字，可自动提取字符串到
.pot 文件；同时提供 ``builtins._`` 未注入时的 identity 回退（开发/测试）。

测试时通过 ``builtins._`` 注入 identity 或 mock 函数即可：
    import builtins
    builtins._ = lambda s: s
'''

import builtins


def _(s):
    '''翻译函数。运行时委托 ``builtins._``，未注入时回退到原字符串。

    设为模块级函数（而非直接引用 ``builtins._``）的原因：
    1. xgettext 默认识别 ``_`` 关键字 → 字符串自动提取到 .pot
    2. ``builtins._`` 未注入时提供 identity 回退 → 测试环境无依赖
    3. ``builtins._`` 被删除后仍可调用 → 比 ``_()`` 直接查找更健壮
    '''
    fn = getattr(builtins, '_', None)
    return s if fn is None else fn(s)


def format_number(number):
    '''12345 -> "12 345" (narrow no-break space), None -> a dash.'''
    if number is None:
        return '–'
    return f'{number:,}'.replace(',', '\u202f')


def share_widths(counts, width, gap, minimum):
    '''Split width into one part per count, with a gap between the parts.

    A count of 0 gets no part. Every other part is at least minimum wide, so
    that a few headers stay visible next to thousands of words.
    '''
    used = [count for count in counts if count > 0]
    if not used:
        return [0] * len(counts)
    space = width - gap * (len(used) - 1) - minimum * len(used)
    if space < 0:
        return [0] * len(counts)
    widths = [minimum + int(space * count / sum(used)) if count > 0 else 0
              for count in counts]
    # Rounding leftovers go to the largest part.
    rest = space + minimum * len(used) - sum(widths)
    widths[counts.index(max(counts))] += rest
    return widths


def format_texcount_missing_markup():
    '''texcount 未安装时的提示文案（Pango markup，含安装指引链接）。

    替代原「静默隐藏整个统计面板」的行为：用户能看到为什么 word count
    缺失，以及如何安装。char/line 计数仍可用（纯 Python 实现）。
    '''
    return _('Word counts require <tt>texcount</tt> (part of TeX Live), '
             'which was not found. Character and line counts remain available '
             'above. See <a href="https://en.wikibooks.org/wiki/LaTeX/Installation">'
             'installation guide</a>.')
