#!/usr/bin/env python3
# coding: utf-8

# Copyright (C) 2026-present Sam-Fic
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.

'''预览目标解析单测（bug④：多子文件工程跳子文件后预览侧栏被收起）。

Workspace 导入完整 GTK 应用图，这里沿用 test_workspace_realtime_persistence
的 AST 提取模式：只编译目标方法，装配轻量 harness，不依赖显示器。

契约：
  - get_preview_target_document 无副作用：只认已打开的 magic root /
    项目配置 root，绝不自动开文件；root 未打开退回活跃文档。
  - 显式 root_document 优先，不解析 magic。
  - 解析结果按（文件名, 头部 50 行文本）缓存：滚动/选区高频调用零开销，
    编辑头部或切文档自然失效。
  - update_preview_visibility：渲染器激活跟随预览目标（跳子文件时
    子文件渲染器停用、root 渲染器保持激活）。
'''

import ast
import os
from pathlib import Path
import re
import sys
import tempfile
import unittest
from unittest import mock

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, REPO)

import builtins
builtins._ = lambda s: s

_IMPORT_ERROR = None
try:
    import gi
    gi.require_version('Gtk', '4.0')
    from gi.repository import Gtk
except (ImportError, ValueError) as error:  # 缺 PyGObject / GTK typelib
    Gtk = None
    _IMPORT_ERROR = error

from setzer.helpers import path as path_helpers
from setzer.helpers.folder_project import find_main_documents
from setzer.project.files import ProjectFileResolver
from setzer.workspace import document_capabilities
from setzer.document.magic_comments import (
    MAX_MAGIC_COMMENT_LINES,
    parse_magic_comments,
    resolve_root_filename,
)

WORKSPACE_SOURCE = Path(REPO) / 'setzer' / 'workspace' / 'workspace.py'


def setUpModule():
    if Gtk is None:
        raise unittest.SkipTest('PyGObject/GTK unavailable: %s' % _IMPORT_ERROR)


def _workspace_methods(*names):
    tree = ast.parse(WORKSPACE_SOURCE.read_text(encoding='utf-8'))
    workspace = next(
        node for node in tree.body
        if isinstance(node, ast.ClassDef) and node.name == 'Workspace')
    selected = [
        node for node in workspace.body
        if isinstance(node, ast.FunctionDef) and node.name in names]
    missing = set(names) - {node.name for node in selected}
    if missing:
        raise AssertionError('Workspace methods missing: ' + repr(missing))
    module = ast.Module(body=selected, type_ignores=[])
    namespace = {
        'MAX_MAGIC_COMMENT_LINES': MAX_MAGIC_COMMENT_LINES,
        'parse_magic_comments': parse_magic_comments,
        'resolve_root_filename': resolve_root_filename,
        'os': os,
        're': re,
        'path_helpers': path_helpers,
        'document_capabilities': document_capabilities,
        'find_main_documents': find_main_documents,
        'ProjectFileResolver': ProjectFileResolver,
    }
    exec(compile(ast.fix_missing_locations(module), str(WORKSPACE_SOURCE), 'exec'),
         namespace)
    return {name: namespace[name] for name in names}


_METHODS = _workspace_methods(
    'get_active_document',
    'get_root_or_active_latex_document',
    '_get_companion_latex_document',
    '_get_including_main_document',
    '_has_documentclass',
    'get_magic_root_or_active_latex_document',
    'get_sidebar_document',
    'get_closed_main_filename',
    'get_fragment_main_filename',
    '_find_project_main_filename',
    '_choose_main_document',
    'update_recently_opened_document',
    '_update_recently_opened',
    '_canonical_filename',
    'get_preview_target_document',
    '_resolve_preview_root_filename',
    'update_preview_visibility',
    '_get_open_project_main',
    '_get_build_main_filename',
    '_open_build_root_if_needed',
    'get_project_main_file',
)


class FakeRenderer:
    def __init__(self):
        self.active = False

    def activate(self):
        self.active = True

    def deactivate(self):
        self.active = False


class FakePreview:
    def __init__(self):
        self.page_renderer = FakeRenderer()


class FakeDocument:
    last_activated = 0

    def __init__(self, filename, text=''):
        self.filename = filename
        self.source_buffer = Gtk.TextBuffer()
        self.source_buffer.set_text(text, -1)
        self.preview = FakePreview()

    def get_filename(self):
        return self.filename

    def is_latex_document(self):
        return True

    def is_buildable_document(self):
        return self.is_latex_document()

    def is_typst_document(self):
        return False

    def get_all_text(self):
        buffer = self.source_buffer
        return buffer.get_text(*buffer.get_bounds(), True)

    def _load_content_if_pending(self):
        pass


class FakeBibDocument(FakeDocument):
    def __init__(self, filename):
        super().__init__(filename)
        self.preview = None

    def is_latex_document(self):
        return False


class Harness:
    def __init__(self):
        self.active_document = None
        self.root_document = None
        self.open_latex_documents = []
        self.typst_root_document = None
        self.project_root_filename = None  # _get_project_root_filename 桩
        self.project_folder = None  # _project_configuration_folder stub
        self.recently_opened_documents = {}
        self.pinned_recent_documents = set()

    def _get_project_root_filename(self, document):
        return self.project_root_filename

    def _project_configuration_folder(self, document):
        return self.project_folder

    def get_root_or_active_buildable_document(self):
        return self.get_root_or_active_latex_document()


for _name, _method in _METHODS.items():
    setattr(Harness, _name, _method)


class _ProjectFixture(unittest.TestCase):
    '''resolve_root_filename 会校验磁盘存在性：用真实临时文件装配工程。'''

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.project = Path(tmp.name)
        (self.project / 'chapters').mkdir()
        (self.project / 'main.tex').write_text('\\documentclass{article}\n',
                                               encoding='utf-8')
        (self.project / 'chapters' / 'one.tex').write_text(
            '% !TEX root = ../main.tex\n\\section{One}\n', encoding='utf-8')
        self.ws = Harness()
        self.root = FakeDocument(str(self.project / 'main.tex'),
                                 '\\documentclass{article}\n')
        self.child = FakeDocument(
            str(self.project / 'chapters' / 'one.tex'),
            '% !TEX root = ../main.tex\n\\section{One}\n')
        self.ws.open_latex_documents = [self.root, self.child]
        self.ws.active_document = self.child


class PreviewTargetTest(_ProjectFixture):

    def test_magic_root_open_returns_root(self):
        self.assertIs(self.ws.get_preview_target_document(), self.root)

    def test_magic_root_not_open_falls_back_to_active(self):
        self.ws.open_latex_documents = [self.child]
        self.assertIs(self.ws.get_preview_target_document(), self.child)

    def test_no_magic_root_returns_active(self):
        self.child.source_buffer.set_text('\\section{One}\n', -1)
        self.assertIs(self.ws.get_preview_target_document(), self.child)

    def test_explicit_root_wins_without_magic_parse(self):
        other = FakeDocument(str(self.project / 'other.tex'))
        self.ws.root_document = other
        # 提取出的方法经 __globals__ 解引用 parse_magic_comments，
        # 直接 patch 模块属性对其无效，须 patch 方法自己的 globals。
        parse = mock.Mock()
        method = Harness.get_preview_target_document
        with mock.patch.dict(method.__globals__, {'parse_magic_comments': parse}):
            self.assertIs(self.ws.get_preview_target_document(), other)
        parse.assert_not_called()

    def test_no_active_document_returns_none(self):
        self.ws.active_document = None
        self.assertIsNone(self.ws.get_preview_target_document())

    def test_project_config_root_wins_over_magic(self):
        self.ws.project_root_filename = str(self.project / 'main.tex')
        self.child.source_buffer.set_text('% !TEX root = ../elsewhere.tex\n', -1)
        self.assertIs(self.ws.get_preview_target_document(), self.root)

    def test_invalid_magic_root_falls_back(self):
        self.child.source_buffer.set_text('% !TEX root = ../missing.tex\n', -1)
        self.assertIs(self.ws.get_preview_target_document(), self.child)

    def test_absolute_magic_root_rejected(self):
        self.child.source_buffer.set_text(
            '% !TEX root = ' + str(self.project / 'main.tex') + '\n', -1)
        self.assertIs(self.ws.get_preview_target_document(), self.child)


class BibliographyActiveTest(_ProjectFixture):
    '''切到 .bib 时沿用最近使用的 .tex，侧栏与预览不收起。'''

    def setUp(self):
        super().setUp()
        self.plain = FakeDocument(str(self.project / 'plain.tex'))
        self.ws.open_latex_documents = [self.root, self.plain]
        self.root.last_activated = 1
        self.plain.last_activated = 2
        self.bib = FakeBibDocument(str(self.project / 'refs.bib'))
        self.ws.active_document = self.bib

    def test_last_used_tex_stays_the_target(self):
        self.assertIs(self.ws.get_preview_target_document(), self.plain)
        self.assertIs(self.ws.get_sidebar_document(), self.plain)
        self.root.last_activated = 3
        self.assertIs(self.ws.get_preview_target_document(), self.root)

    def test_magic_root_of_last_used_chapter_is_followed(self):
        self.child.last_activated = 4
        self.ws.open_latex_documents.append(self.child)
        self.assertIs(self.ws.get_preview_target_document(), self.root)

    def test_document_without_toolchain_is_skipped(self):
        self.plain.preview = None
        self.assertIs(self.ws.get_preview_target_document(), self.root)
        self.assertIs(self.ws._get_companion_latex_document(
            self.bib, attached_only=False), self.plain)

    def test_bib_after_fragment_keeps_main_document(self):
        self.root.preview.pdf_filename = str(self.project / 'main.pdf')
        fragment = FakeDocument(str(self.project / 'acronyms.tex'), 'x')
        fragment.last_activated = 5
        self.ws.open_latex_documents = [self.root, fragment]
        self.assertIs(self.ws.get_preview_target_document(), self.root)

    def test_no_tex_open_has_no_target(self):
        self.ws.open_latex_documents = []
        self.assertIsNone(self.ws.get_preview_target_document())
        self.assertIs(self.ws.get_sidebar_document(), self.bib)

    def test_background_bib_does_not_borrow_a_document(self):
        self.ws.active_document = self.root
        self.assertIsNone(
            self.ws.get_root_or_active_latex_document(self.bib))


class BuildFromChapterTest(_ProjectFixture):
    '''A chapter without a magic comment builds the main file of its folder.'''

    def setUp(self):
        super().setUp()
        self.ws.project_folder = str(self.project)
        self.ws._attach_latex_toolchain = mock.Mock()
        self.ws.set_active_document = mock.Mock()
        self.ws.open_document_by_filename = mock.Mock(return_value=self.root)
        self.chapter = FakeDocument(
            str(self.project / 'chapters' / 'two.tex'), '\\section{Two}\n')
        self.ws.open_latex_documents = [self.chapter]
        self.ws.active_document = self.chapter

    def test_closed_main_file_is_opened_and_the_chapter_stays_active(self):
        self.assertIs(self.ws.get_magic_root_or_active_latex_document(), self.root)
        self.ws.open_document_by_filename.assert_called_once_with(
            str(self.project / 'main.tex'))
        self.ws.set_active_document.assert_called_once_with(self.chapter)

    def test_open_main_file_is_the_target_before_its_first_build(self):
        self.ws.open_latex_documents.append(self.root)
        self.assertIs(self.ws.get_magic_root_or_active_latex_document(), self.root)
        self.assertIs(self.ws.get_preview_target_document(), self.root)
        self.ws.open_document_by_filename.assert_not_called()

    def test_without_a_project_folder_the_file_is_built_alone(self):
        self.ws.project_folder = None
        self.assertIs(self.ws.get_magic_root_or_active_latex_document(), self.chapter)

    def test_document_with_its_own_class_is_built_alone(self):
        self.chapter.source_buffer.set_text('\\documentclass{letter}\n', -1)
        self.assertIs(self.ws.get_magic_root_or_active_latex_document(), self.chapter)

    def test_magic_comment_goes_first(self):
        other = self.project / 'other.tex'
        other.write_text('\\documentclass{article}\n', encoding='utf-8')
        self.chapter.source_buffer.set_text('% !TEX root = ../other.tex\n', -1)
        self.ws.get_magic_root_or_active_latex_document()
        self.ws.open_document_by_filename.assert_called_once_with(str(other))

    def test_chosen_main_file_is_used_if_none_includes_the_chapter(self):
        thesis = self.project / 'thesis.tex'
        thesis.write_text('\\documentclass{book}\n', encoding='utf-8')
        folder = self.ws._canonical_filename(str(self.project))
        self.ws.project_main_files = {folder: self.ws._canonical_filename(str(thesis))}
        self.assertEqual(
            self.ws.get_fragment_main_filename(self.chapter), str(thesis))
        # But a file that includes the chapter is right also when not chosen.
        (self.project / 'main.tex').write_text(
            '\\documentclass{article}\n\\input{chapters/two}\n', encoding='utf-8')
        (self.project / 'chapters' / 'two.tex').write_text('x', encoding='utf-8')
        self.ws._project_main_cache = None
        self.assertEqual(self.ws.get_fragment_main_filename(self.chapter),
                         str(self.project / 'main.tex'))


class OnlyBibliographyOpenTest(_ProjectFixture):
    '''The last .tex was closed: the sidebar still lists the project files.'''

    def setUp(self):
        super().setUp()
        self.ws.open_latex_documents = []
        self.ws.active_document = FakeBibDocument(
            str(self.project / 'refs.bib'))
        self.ws.project_folder = str(self.project)
        self.main = str(self.project / 'main.tex')

    def test_sidebar_uses_the_main_file_on_disk(self):
        self.assertEqual(self.ws.get_closed_main_filename(), self.main)
        document = self.ws.get_sidebar_document()
        self.assertTrue(
            document_capabilities.can_toggle_left_sidebar(document))
        self.assertFalse(document_capabilities.can_show_symbols(document))
        # There is still nothing to preview or build.
        self.assertIsNone(self.ws.get_preview_target_document())

    def test_last_used_of_several_main_documents_is_taken(self):
        thesis = self.project / 'thesis.tex'
        thesis.write_text('\\documentclass{book}\n', encoding='utf-8')
        self.assertEqual(self.ws.get_closed_main_filename(), self.main)
        self.ws._project_main_cache = None
        # Written by the real method, so the entries have the real format.
        self.ws.update_recently_opened_document(self.main, 1, notify=False)
        self.ws.update_recently_opened_document(str(thesis), 2, notify=False)
        self.assertEqual(self.ws.get_closed_main_filename(), str(thesis))

    def test_build_configuration_wins(self):
        self.ws.project_root_filename = str(
            self.project / 'chapters' / 'one.tex')
        self.assertEqual(self.ws.get_closed_main_filename(),
                         self.ws.project_root_filename)

    def test_outside_a_project_folder_nothing_is_searched(self):
        self.ws.project_folder = None
        self.assertIsNone(self.ws.get_closed_main_filename())
        self.assertIs(self.ws.get_sidebar_document(), self.ws.active_document)

    def test_deleted_main_file_is_not_offered(self):
        self.assertIsNotNone(self.ws.get_closed_main_filename())
        os.remove(self.main)
        self.assertIsNone(self.ws.get_closed_main_filename())

    def test_folder_is_searched_only_once(self):
        search = mock.Mock(return_value=[self.main])
        method = Harness._find_project_main_filename
        with mock.patch.dict(method.__globals__,
                             {'find_main_documents': search}):
            for number in range(3):
                self.assertEqual(self.ws.get_closed_main_filename(), self.main)
        search.assert_called_once_with(str(self.project))

    def test_main_document_that_uses_the_bibliography_is_preferred(self):
        (self.project / 'main.tex').write_text(
            '\\documentclass{article}\n\\bibliography{refs}\n', encoding='utf-8')
        (self.project / 'refs.bib').write_text('', encoding='utf-8')
        other = self.project / 'supplement.tex'
        other.write_text('\\documentclass{article}\n', encoding='utf-8')
        self.ws.update_recently_opened_document(str(other), 9, notify=False)
        self.assertEqual(self.ws.get_closed_main_filename(), self.main)

    def test_open_tex_wins(self):
        self.ws.open_latex_documents = [self.root]
        self.assertIsNone(self.ws.get_closed_main_filename())
        self.assertIs(self.ws.get_sidebar_document(), self.root)


class FragmentWithClosedMainTest(_ProjectFixture):
    '''A chapter is open, its main document is not.'''

    def setUp(self):
        super().setUp()
        self.ws.project_folder = str(self.project)
        self.main = self.project / 'main.tex'
        self.main.write_text(
            '\\documentclass{article}\n\\input{chapters/one}\n', encoding='utf-8')
        self.other = self.project / 'supplement.tex'
        self.other.write_text('\\documentclass{article}\n', encoding='utf-8')
        self.ws.update_recently_opened_document(
            str(self.other), 9, notify=False)
        self.child.source_buffer.set_text('\\section{One}\n', -1)
        self.ws.open_latex_documents = [self.child]

    def test_main_document_that_includes_it_is_found(self):
        self.assertEqual(self.ws.get_fragment_main_filename(self.child),
                         str(self.main))

    def test_unused_file_gets_the_last_used_main_document(self):
        notes = FakeDocument(str(self.project / 'notes.tex'), 'Notes')
        self.assertEqual(self.ws.get_fragment_main_filename(notes),
                         str(self.other))

    def test_file_with_documentclass_stands_alone(self):
        self.assertIsNone(self.ws.get_fragment_main_filename(self.root))

    def test_folder_without_documentclass_has_no_main_document(self):
        for path in self.project.glob('*.tex'):
            path.write_text('plain\n', encoding='utf-8')
        plain = FakeDocument(str(self.main), 'plain')
        self.assertIsNone(self.ws.get_fragment_main_filename(plain))


class FragmentActiveTest(_ProjectFixture):
    '''无 documentclass、未声明 Root 的 \\input 片段沿用主文档。'''

    def setUp(self):
        super().setUp()
        self.root.preview.pdf_filename = str(self.project / 'main.pdf')
        self.child.source_buffer.set_text('\\section{One}\n', -1)

    def test_preview_sidebar_and_build_stay_on_main(self):
        self.assertIs(self.ws.get_preview_target_document(), self.root)
        self.assertIs(self.ws.get_root_or_active_buildable_document(), self.root)
        self.assertIs(
            self.ws.get_magic_root_or_active_latex_document(), self.root)

    def test_document_that_compiles_alone_is_its_own_target(self):
        self.child.source_buffer.set_text(
            '% note\n\\documentclass{article}\n', -1)
        self.assertIs(self.ws.get_preview_target_document(), self.child)

    def test_commented_documentclass_does_not_count(self):
        self.child.source_buffer.set_text('% \\documentclass{article}\n', -1)
        self.assertIs(self.ws.get_preview_target_document(), self.root)

    def test_main_from_unrelated_folder_is_not_used(self):
        self.root.filename = str(self.project / 'other' / 'main.tex')
        self.assertIs(self.ws.get_preview_target_document(), self.child)

    def test_including_document_beats_recent_neighbour(self):
        self.root.parser = mock.Mock(symbols={
            'included_latex_files': [(self.child.get_filename(), 0)]})
        other = FakeDocument(str(self.project / 'supplement.tex'),
                             '\\documentclass{article}\n')
        other.preview.pdf_filename = str(self.project / 'supplement.pdf')
        other.last_activated = 9
        self.ws.open_latex_documents.append(other)
        self.assertIs(self.ws.get_preview_target_document(), self.root)

    def test_declared_root_is_not_overridden(self):
        self.ws.project_root_filename = str(self.project / 'plain.tex')
        self.assertIs(self.ws.get_preview_target_document(), self.child)

    def test_restored_main_document_gets_its_toolchain(self):
        self.root.preview = None
        self.root._pending_document_data = {'pdf_filename': 'main.pdf'}

        def attach(document):
            document.preview = FakePreview()
            document.preview.pdf_filename = 'main.pdf'
        self.ws._attach_latex_toolchain = attach
        _workspace_methods('_attach_companion_toolchain')[
            '_attach_companion_toolchain'](self.ws, self.child)
        self.assertIs(self.ws.get_preview_target_document(), self.root)


class CloseCompanionTest(_ProjectFixture):
    '''正在看 .bib 时关掉它沿用的 .tex：目标换到下一个并通知观察者。'''

    def close(self, document):
        ws = self.ws
        methods = _workspace_methods('remove_document',
                                     '_attach_companion_toolchain')
        methods['remove_document'].__globals__.update(
            DocumentSettings=mock.Mock(), LaTeXDB=mock.Mock(), sys=sys)
        ws.events = []
        for name in ('update_recently_opened_document', '_unwatch_document_state',
                     '_remove_root_document', '_cleanup_untitled_content',
                     'set_build_log', 'schedule_persistence',
                     '_attach_latex_toolchain', 'set_active_document'):
            setattr(ws, name, mock.Mock())
        ws.add_change_code = lambda code, *args: ws.events.append(code)
        ws._document_mru = []
        ws._confirmed_closes = set()
        ws.preview_popped_out = False
        document.controller = mock.Mock()
        document.shutdown = mock.Mock()
        document.preview.page_renderer.shutdown = mock.Mock()
        ws._attach_companion_toolchain = (
            methods['_attach_companion_toolchain'].__get__(ws))
        methods['remove_document'].__get__(ws)(document)

    def test_target_moves_to_remaining_tex(self):
        plain = FakeDocument(str(self.project / 'plain.tex'))
        bib = FakeBibDocument(str(self.project / 'refs.bib'))
        plain.last_activated = 2
        self.ws.open_latex_documents = [self.root, plain]
        self.ws.open_documents = [self.root, plain, bib]
        self.ws.active_document = bib
        self.close(plain)
        self.assertIs(self.ws.get_preview_target_document(), self.root)
        self.assertIn('root_state_change', self.ws.events)
        self.ws._attach_latex_toolchain.assert_called_once_with(self.root)
        self.ws.set_active_document.assert_not_called()

    def test_closing_last_tex_clears_target(self):
        bib = FakeBibDocument(str(self.project / 'refs.bib'))
        self.ws.open_latex_documents = [self.root]
        self.ws.open_documents = [self.root, bib]
        self.ws.active_document = bib
        self.close(self.root)
        self.assertIsNone(self.ws.get_preview_target_document())
        self.assertIn('root_state_change', self.ws.events)


class PreviewRootCacheTest(_ProjectFixture):

    def test_repeat_calls_hit_cache(self):
        with mock.patch.object(self.ws, '_get_project_root_filename',
                               wraps=self.ws._get_project_root_filename) as discover:
            self.ws.get_preview_target_document()
            self.ws.get_preview_target_document()
            self.ws.get_preview_target_document()
        self.assertEqual(discover.call_count, 1)

    def test_head_edit_invalidates_cache(self):
        self.assertIs(self.ws.get_preview_target_document(), self.root)
        self.child.source_buffer.set_text('\\section{One}\n', -1)
        self.assertIs(self.ws.get_preview_target_document(), self.child)

    def test_switch_document_invalidates_cache(self):
        self.assertIs(self.ws.get_preview_target_document(), self.root)
        plain = FakeDocument(str(self.project / 'plain.tex'), 'no magic here\n')
        self.ws.open_latex_documents.append(plain)
        self.ws.active_document = plain
        self.assertIs(self.ws.get_preview_target_document(), plain)

    def test_body_edit_beyond_head_keeps_cache(self):
        # 头部 50 行之外追加内容不影响缓存键（magic 只认前 50 行）。
        self.child.source_buffer.set_text(
            '% !TEX root = ../main.tex\n' + 'body\n' * 60, -1)
        self.ws.get_preview_target_document()
        buf = self.child.source_buffer
        buf.insert(buf.get_end_iter(), 'x\n' * 100)
        with mock.patch.object(self.ws, '_get_project_root_filename',
                               wraps=self.ws._get_project_root_filename) as discover:
            self.ws.get_preview_target_document()
        discover.assert_not_called()


class PreviewVisibilityTest(_ProjectFixture):

    def test_jump_to_child_keeps_root_renderer_active(self):
        self.ws.update_preview_visibility(self.child)
        self.assertFalse(self.child.preview.page_renderer.active)
        self.assertTrue(self.root.preview.page_renderer.active)

    def test_active_root_activates_own_renderer(self):
        self.ws.active_document = self.root
        self.ws.update_preview_visibility(self.root)
        self.assertTrue(self.root.preview.page_renderer.active)

    def test_non_target_document_deactivated(self):
        self.ws.active_document = self.root
        self.ws.update_preview_visibility(self.child)
        self.assertFalse(self.child.preview.page_renderer.active)
        self.assertTrue(self.root.preview.page_renderer.active)

    def test_document_without_preview_skipped(self):
        del self.child.preview
        self.ws.update_preview_visibility(self.child)  # 不抛异常
        self.assertTrue(self.root.preview.page_renderer.active)


if __name__ == '__main__':
    unittest.main()