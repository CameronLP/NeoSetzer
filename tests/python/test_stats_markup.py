#!/usr/bin/env python3
# Copyright (C) 2026-present Sam-Fic

# coding: utf-8

# 单元测试：setzer.workspace.sidebar.document_stats.stats_text
#
# 覆盖数字格式化、texcount 缺失提示、_() 注入，以及字符/词数计数。
#
# 注意：stats_text.py 现在直接用 _()（标准 gettext 关键字，xgettext 可提取），
# 不再用自定义 _tr() 包装器。测试 setUp 注入 builtins._ = lambda s: s（identity）
# 作为默认回退；需要测试翻译时注入 mock。

import builtins
import unittest

from setzer.workspace.sidebar.document_stats.stats_text import (
    format_number, format_texcount_missing_markup, share_widths,
)
from setzer.workspace.sidebar.document_stats.document_stats import (
    count_chars_lines, count_words_simple,
)


class _IdentityTranslation:
    '''上下文管理器：临时设置 builtins._ 为 identity，退出时恢复。'''

    def __enter__(self):
        self._original = getattr(builtins, '_', None)
        builtins._ = lambda s: s
        return self

    def __exit__(self, *exc):
        if self._original is not None:
            builtins._ = self._original
        elif hasattr(builtins, '_'):
            del builtins._
        return False


class TestFormatNumber(unittest.TestCase):

    def test_small_number(self):
        self.assertEqual(format_number(0), '0')
        self.assertEqual(format_number(999), '999')

    def test_thousands_are_grouped(self):
        self.assertEqual(format_number(8412), '8\u202f412')
        self.assertEqual(format_number(1234567), '1\u202f234\u202f567')

    def test_unknown_number_is_a_dash(self):
        self.assertEqual(format_number(None), '–')


class TestShareWidths(unittest.TestCase):

    def test_parts_and_gaps_fill_the_width(self):
        widths = share_widths([4957, 142, 828], 240, 2, 3)
        self.assertEqual(sum(widths) + 4, 240)
        self.assertGreater(widths[0], widths[2])
        self.assertGreater(widths[2], widths[1])

    def test_small_part_stays_visible(self):
        self.assertEqual(share_widths([100000, 1, 0], 240, 2, 3)[1:], [3, 0])

    def test_nothing_to_show(self):
        self.assertEqual(share_widths([0, 0, 0], 240, 2, 3), [0, 0, 0])

    def test_no_space(self):
        self.assertEqual(share_widths([1, 1, 1], 5, 2, 3), [0, 0, 0])


class TestFormatTexcountMissingMarkup(unittest.TestCase):
    '''texcount 缺失提示文案。'''

    def setUp(self):
        self._ctx = _IdentityTranslation()
        self._ctx.__enter__()

    def tearDown(self):
        self._ctx.__exit__()

    def test_contains_install_hint_and_link(self):
        markup = format_texcount_missing_markup()
        # 应包含 texcount 关键词、安装指引链接
        self.assertIn('texcount', markup)
        self.assertIn('<a href=', markup)
        # 应说明 char/line 仍可用
        self.assertIn('Character', markup)

    def test_uses_translation(self):
        builtins._ = lambda s: '[ZH]' + s
        self.assertTrue(format_texcount_missing_markup().startswith('[ZH]'))

    def test_stable_across_calls(self):
        # 无参数，每次调用应返回相同字符串（签名缓存依赖）
        self.assertEqual(format_texcount_missing_markup(), format_texcount_missing_markup())


class TestCountCharsLines(unittest.TestCase):
    '''纯 Python 字符/行数计数。'''

    def test_empty(self):
        self.assertEqual(count_chars_lines(''), (0, 0, 0))
        self.assertEqual(count_chars_lines(None), (0, 0, 0))

    def test_simple_ascii(self):
        text = 'hello world\nfoo bar'
        chars, no_spaces, lines = count_chars_lines(text)
        # len('hello world\nfoo bar') = 19
        self.assertEqual(chars, 19)
        # 非空白字符: helloworldfoobar = 16
        self.assertEqual(no_spaces, 16)
        # 两行
        self.assertEqual(lines, 2)

    def test_cjk_text(self):
        # CJK 字符不应被 isspace() 当作空白
        text = '你好世界\n第二行'
        chars, no_spaces, lines = count_chars_lines(text)
        self.assertEqual(chars, len(text))
        # 所有 CJK 字符都不是空白，no_spaces 应等于去掉 \n 后的长度
        self.assertEqual(no_spaces, len(text.replace('\n', '')))
        self.assertEqual(lines, 2)

    def test_mixed_whitespace(self):
        # 制表符、\r\n 都应算空白
        text = 'a\tb\r\nc'
        chars, no_spaces, lines = count_chars_lines(text)
        self.assertEqual(chars, len(text))
        # 非空白: a, b, c = 3
        self.assertEqual(no_spaces, 3)
        # splitlines 把 \r\n 算一行边界 → 2 行
        self.assertEqual(lines, 2)

    def test_trailing_newline(self):
        # 末尾换行：splitlines 不产生空尾行
        text = 'line1\nline2\n'
        self.assertEqual(count_chars_lines(text)[2], 2)

    def test_cjk_no_spaces_counts_each_char(self):
        # 对纯中文（无空格），no_spaces = 字符数 = 字数概念
        text = '中文文本无空格'
        chars, no_spaces, lines = count_chars_lines(text)
        self.assertEqual(chars, len(text))
        self.assertEqual(no_spaces, len(text))
        self.assertEqual(lines, 1)


class TestCountWordsSimple(unittest.TestCase):
    '''简单词数计数（按空白分割）。'''

    def test_empty(self):
        self.assertEqual(count_words_simple(''), 0)
        self.assertEqual(count_words_simple(None), 0)

    def test_english(self):
        self.assertEqual(count_words_simple('hello world foo'), 3)

    def test_multiple_whitespace(self):
        # 多个连续空白应正确处理（split() 默认行为）
        self.assertEqual(count_words_simple('a   b\tc\n\nd'), 4)

    def test_cjk_treated_as_single_word(self):
        # 无空格的整段中文算 1 词——这是已知限制，CJK 用户应看字符数
        self.assertEqual(count_words_simple('你好世界'), 1)

    def test_mixed_cjk_english(self):
        # 中英混合按空格分割
        self.assertEqual(count_words_simple('hello 世界 foo'), 3)


if __name__ == '__main__':
    unittest.main()

