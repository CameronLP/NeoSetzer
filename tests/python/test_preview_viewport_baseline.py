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

'''PDF 预览「视口宽基准」一致性单测。

卡片外边距由预览内容区的外框承担，PreviewView 不再额外内缩；但页面
margin 的绘制端、点击反算、fit-to-width 缩放级别必须
统一用 content.width，而不是 allocated_width，避免滚动条或未来布局调整
引入水平偏移：
- fit-to-width 用 allocated 可能与 page_size 不一致。

方法体经 AST 提取 exec，注入轻量桩，不依赖 GTK 显示。
'''

import ast
import os
import sys
import unittest
from types import SimpleNamespace

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, REPO)

ZOOM_SRC = os.path.join(REPO, 'setzer', 'document', 'preview', 'preview_zoom_manager.py')

VIEWPORT = 1240      # 真实可视视口宽（content.width）
HIDPI = 2


def _load_method(path, class_name, method_name, namespace):
    tree = ast.parse(open(path, encoding='utf-8').read())
    cls = next(n for n in tree.body
               if isinstance(n, ast.ClassDef) and n.name == class_name)
    fn = next(n for n in cls.body
              if isinstance(n, ast.FunctionDef) and n.name == method_name)
    ns = dict(namespace)
    exec(compile(ast.Module(body=[fn], type_ignores=[]), path, 'exec'), ns)
    return ns[method_name]


class FitToWidthBaselineTest(unittest.TestCase):

    def test_fit_to_width_uses_viewport_not_allocated_width(self):
        method = _load_method(ZOOM_SRC, 'PreviewZoomManager', 'update_fit_to_width',
                              {'Gtk': None})
        fake = SimpleNamespace(
            view=SimpleNamespace(get_viewport_width=lambda: VIEWPORT,
                                 get_allocated_width=lambda: VIEWPORT + 12),
            preview=SimpleNamespace(page_width=612.0,
                                    layout=SimpleNamespace(hidpi_factor=HIDPI)))
        method(fake)
        # 页面 css 宽 = zoom × hidpi × pt 应恰好等于视口宽，而不是多 12px。
        page_css = fake.zoom_level_fit_to_width * HIDPI * 612.0
        self.assertAlmostEqual(page_css, VIEWPORT, places=6)


if __name__ == '__main__':
    unittest.main()
