#!/usr/bin/env python3
# coding: utf-8

# Copyright (C) 2017-present Robert Griesel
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

import gi
gi.require_version('Gtk', '4.0')
from gi.repository import GObject, GLib

import os.path
import subprocess
import sys
import threading

import setzer.workspace.sidebar.document_stats.document_stats_viewgtk as document_stats_section_view
import setzer.helpers.path as path_helpers
from setzer.helpers import sandbox


def count_chars_lines(text):
    '''纯 Python 字符/行数计数。无外部依赖，对 CJK 友好。

    返回 (chars_with_spaces, chars_no_spaces, lines)：
    - chars_with_spaces: 全部字符数（含空格/制表/换行）
    - chars_no_spaces: 排除所有 unicode 空白后的字符数
    - lines: 逻辑行数（splitlines，正确处理 \\r\\n / \\r / \\n）
    '''
    if not text:
        return 0, 0, 0
    chars = len(text)
    # str.isspace() 覆盖空格/制表/换行/不间断空格等所有 unicode 空白
    chars_no_spaces = sum(1 for c in text if not c.isspace())
    lines = len(text.splitlines())
    return chars, chars_no_spaces, lines


def count_words_simple(text):
    '''简单词数计数：按空白分割。对 CJK 不完美（整段无空格的中文算 1 词），
    但与多数编辑器的选区词数行为一致。CJK 用户主要看字符数。
    '''
    if not text:
        return 0
    return len(text.split())


class DocumentStats(object):

    def __init__(self, workspace):
        self.workspace = workspace
        self.document = None
        self.group = None

        self.view = document_stats_section_view.DocumentStatsView()

        self.values = dict()
        self.values[None] = {'save_date': 0, 'counts': None, 'python_counts': None}
        self.values_lock = threading.Lock()
        self.texcount_missing = False
        # 正在跑 texcount 的文件集合：update_data 每 1s 轮询，auto_build 每 2s
        # 保存使 mtime 频繁变化，原实现不跟踪 inflight，可能在前一个 texcount
        # 尚未返回时又起一个新的（texcount 是 Perl 脚本，启动数百 ms，并发多个
        # 拖慢系统）。已在跑的文件跳过，run_query 结束时（含异常）discard。
        self._inflight = set()

        # 选区跟踪：active document 切换时断开旧 buffer 信号、连接新 buffer。
        # mark-set 每次光标移动都触发，用 idle 去抖合并为一次实际计数+刷新，
        # 避免拖选过程中每帧都跑 count + set_markup。
        self._selection_document = None
        self._selection_handlers = []
        self._selection_update_idle_id = None

        self.workspace.connect('new_active_document', self.on_new_active_document)
        self.workspace.connect('document_removed', self.on_document_removed)
        self.workspace.connect('root_state_change', self.on_root_state_change)

        # update_view 放宽到 2000ms 仅作兜底；run_query 完成后会通过
        # GLib.idle_add 立即触发一次刷新，所以显示延迟几乎为零。
        # 定时器 id 跟踪：Document Stats section 不可见时（用户切到 Symbols
        # 页）暂停，避免每秒 stat + 可能的 texcount spawn 浪费 CPU/能耗。
        # set_active 由 Sidebar 在 Stack visible-child 变化时调用。
        self._data_timeout_id = GObject.timeout_add(1000, self.update_data)
        self._view_timeout_id = GObject.timeout_add(2000, self.update_view)

    def set_active(self, active):
        '''section 可见时启用定时器，不可见时移除。幂等。'''
        if active:
            if self._data_timeout_id is None:
                self._data_timeout_id = GObject.timeout_add(1000, self.update_data)
            if self._view_timeout_id is None:
                self._view_timeout_id = GObject.timeout_add(2000, self.update_view)
        else:
            if self._data_timeout_id is not None:
                GObject.source_remove(self._data_timeout_id)
                self._data_timeout_id = None
            if self._view_timeout_id is not None:
                GObject.source_remove(self._view_timeout_id)
                self._view_timeout_id = None

    def on_new_active_document(self, workspace, document):
        self.set_document()

    def on_document_removed(self, workspace, document):
        # set_active_document(None) 不发送 new_active_document；最后一个
        # 文档关闭时必须在这里主动断开 selection buffer 并清掉 root 引用。
        if workspace.get_active_document() is None:
            self.set_document()

    def on_root_state_change(self, workspace, root_state):
        self.set_document()

    def set_document(self):
        document = self.workspace.get_root_or_active_latex_document()
        self.document = document
        self.update_data()
        self.update_view()
        # 选区跟踪跟随 active document（可能是 included 文件，与 root 不同）
        self._set_selection_document(self.workspace.get_active_document())

    def _set_selection_document(self, document):
        '''切换选区跟踪的目标 document：断开旧 buffer 信号，连接新 buffer。

        选区是 buffer 级状态，active document 切换时必须重连信号，否则
        旧 document 的选区变化仍会触发刷新、新 document 的选区变化反而无人响应。
        '''
        if document is self._selection_document:
            return

        # 断开旧 document 的信号 + 取消 pending 的去抖 idle
        for handler_id in self._selection_handlers:
            try:
                document_old = self._selection_document
                if document_old is not None:
                    document_old.source_buffer.disconnect(handler_id)
            except Exception:
                pass
        self._selection_handlers = []
        if self._selection_update_idle_id is not None:
            GObject.source_remove(self._selection_update_idle_id)
            self._selection_update_idle_id = None

        self._selection_document = document

        if document is not None:
            buf = document.source_buffer
            # mark-set: 光标移动 / 选区变化（含拖选）。notify::has-selection:
            # 选区从有到无或反之。两者都触发去抖刷新。
            self._selection_handlers.append(
                buf.connect('mark-set', self._on_selection_maybe_changed))
            self._selection_handlers.append(
                buf.connect('notify::has-selection', self._on_selection_maybe_changed))
            # 切到新文档立即刷新一次，避免残留旧文档的选区统计
            self._schedule_selection_update()

    def _on_selection_maybe_changed(self, *args):
        '''mark-set / notify::has-selection 回调：去抖调度一次选区刷新。'''
        self._schedule_selection_update()

    def _schedule_selection_update(self):
        '''idle 去抖：合并多次 mark-set（拖选过程中每帧都触发）为一次计数。'''
        if self._selection_update_idle_id is not None:
            return
        self._selection_update_idle_id = GObject.idle_add(self._update_selection_idle)

    def _update_selection_idle(self):
        self._selection_update_idle_id = None
        self.update_selection()
        return False

    def update_selection(self):
        '''计算当前选区的词数/字符数并更新选区分组。

        直接从 buffer 取选区文本（实时，含未保存修改），不读文件。
        无选区时隐藏该分组。本方法在主线程 idle 中调用，count 操作对
        典型选区（< 数万字）< 1ms，不会卡 UI。
        '''
        self.view.selection.show_counts(self._count_selection())

    def _count_selection(self):
        document = self._selection_document
        if document is None:
            return {}
        buf = document.source_buffer
        try:
            bounds = buf.get_selection_bounds()
        except Exception:
            bounds = ()
        text = buf.get_text(bounds[0], bounds[1], True) if bounds else ''
        if not text:
            return {}
        counts = count_chars_lines(text)
        return {
            'words': count_words_simple(text),
            'chars': counts[0],
            'chars_no_spaces': counts[1],
        }

    #@timer
    def update_data(self):
        if self.document == None: return True

        filenames = {self.document.get_filename()}
        active_document = self.workspace.get_active_document()
        active_filename = active_document.get_filename() if active_document is not None else None
        if active_filename is not None:
            filenames.add(active_filename)
        for filename, _ in self.document.parser.symbols['included_latex_files']:
            filenames |= {path_helpers.get_abspath(filename, self.document.get_dirname())}

        for filename in filenames:
            if filename not in self.values:
                self.values[filename] = {'save_date': 0, 'counts': None, 'python_counts': None}

            if filename == None:
                with self.values_lock:
                    self.values[filename]['counts'] = None
                    self.values[filename]['python_counts'] = None

            else:
                try:
                    save_date = os.path.getmtime(filename)
                except FileNotFoundError:
                    pass
                else:
                    values = self.values[filename]
                    if save_date != values['save_date'] and filename not in self._inflight:
                        values['save_date'] = save_date
                        self.count_words(filename)
                    if filename == active_filename and save_date != values.get('python_save_date'):
                        self.count_chars_lines(filename)
                        values['python_save_date'] = save_date
        return True

    def count_chars_lines(self, filename):
        '''读文件并计算字符/行数。结果存 self.values[filename]['python_counts']。

        纯 Python 实现，无外部依赖，texcount 缺失时仍可工作。失败（文件
        不可读等）时置 None，视图回退到隐藏该行。
        '''
        try:
            with open(filename, 'r', encoding='utf-8', errors='replace') as f:
                text = f.read()
        except OSError:
            self.values[filename]['python_counts'] = None
            return
        self.values[filename]['python_counts'] = count_chars_lines(text)
        # 立即触发一次 view 刷新，无需等 2000ms 兜底轮询。count_chars_lines
        # 在主线程 update_data 中调用，idle_add 保证在当前 update_data 返回后
        # 才执行 update_view，避免重入。
        GLib.idle_add(self._update_view_idle)

    def _update_view_idle(self):
        # update_view returns True for the periodic timeout. Propagating that
        # value from an idle source would keep it running continuously, even
        # while the statistics panel is hidden, starving UI animations.
        self.update_view()
        return False

    def count_words(self, filename):
        if filename in self._inflight:
            return
        self._inflight.add(filename)
        threading.Thread(target=self.run_query, args=(['texcount', '-brief', filename], filename), daemon=True).start()
        return False

    #@timer
    def run_query(self, arguments, filename):
        try:
            try:
                popen_kwargs = dict(stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
                if sys.platform == 'win32':
                    popen_kwargs['creationflags'] = subprocess.CREATE_NO_WINDOW
                process = subprocess.Popen(
                    sandbox.host_fallback_argv(arguments), **popen_kwargs)
            except FileNotFoundError:
                with self.values_lock:
                    self.texcount_missing = True
                    self.values[filename]['counts'] = None
                GLib.idle_add(self._update_view_idle)
                return

            # Drain stdout while waiting, without holding the lock needed by GTK.
            try:
                output = process.communicate(timeout=30)[0]
            except subprocess.TimeoutExpired:
                process.kill()
                process.communicate()
                with self.values_lock:
                    self.values[filename]['counts'] = None
                GLib.idle_add(self._update_view_idle)
                return

            try:
                raw_result = output.decode('utf-8').split('+')
                count_0 = raw_result[0].split('\n')[-1]
                count_1 = raw_result[1]
                count_2 = raw_result[2].split(' ')[0]
                with self.values_lock:
                    self.values[filename]['counts'] = [count_0, count_1, count_2]
                    self.texcount_missing = False
            except (IndexError, UnicodeDecodeError):
                with self.values_lock:
                    self.values[filename]['counts'] = None
            # 后台线程拿到新值后立即触发主线程刷新，无需等 2000ms 兜底轮询。
            GLib.idle_add(self._update_view_idle)
        finally:
            self._inflight.discard(filename)

    #@timer
    def update_view(self):
        # Without texcount there are no word counts. Say so instead of hiding
        # the page; characters and lines are counted without it.
        with self.values_lock:
            texcount_missing = self.texcount_missing
        self.view.label_texcount_missing.set_visible(texcount_missing)
        self._update_whole_document(texcount_missing)
        self._update_current_file(texcount_missing)
        return True

    def _get_word_counts(self, filename):
        '''(words, in headers, outside text), or None if not counted (yet).'''
        with self.values_lock:
            counts = self.values.get(filename, {}).get('counts')
        if counts is None or len(counts) != 3:
            return None
        return [int(count) for count in counts]

    @staticmethod
    def _is_main_document(document):
        if document.get_is_root():
            return True
        # The parser lists the class of \documentclass here.
        return any(
            filename.endswith('.cls') and filename != 'subfiles.cls'
            for filename, offset
            in document.parser.symbols.get('included_project_files', ()))

    def _update_whole_document(self, texcount_missing):
        document = self.document
        if (document is None or texcount_missing
                or not self._is_main_document(document)):
            self.view.whole_document.show_counts({})
            return

        includes = [
            path_helpers.get_abspath(filename, document.get_dirname())
            for filename, offset
            in document.parser.symbols['included_latex_files']]
        if not includes and document is self.workspace.get_active_document():
            # The document is this one file: do not show it all twice.
            self.view.whole_document.show_counts({})
            return

        total = self._get_word_counts(document.get_filename())
        if total is not None:
            for filename in includes:
                counts = self._get_word_counts(filename)
                if counts is not None:
                    total = [a + b for a, b in zip(total, counts)]
        self.view.whole_document.show_counts(self._name_word_counts(total))

    @staticmethod
    def _name_word_counts(counts):
        words, header_words, outside_words = counts or (None, None, None)
        return {
            'words': words,
            'header_words': header_words,
            'outside_words': outside_words,
        }

    def _update_current_file(self, texcount_missing):
        document = self.workspace.get_active_document()
        if document is None:
            self.view.current_file.show_counts({})
            return

        filename = document.get_filename()
        counts = {}
        if not texcount_missing:
            counts.update(self._name_word_counts(
                self._get_word_counts(filename)))
        if filename is not None:
            with self.values_lock:
                python_counts = self.values.get(filename, {}).get('python_counts')
            chars, chars_no_spaces, lines = python_counts or (None, None, None)
            counts.update({
                'chars': chars,
                'chars_no_spaces': chars_no_spaces,
                'lines': lines,
            })
        self.view.current_file.show_counts(
            counts, title=os.path.basename(document.get_displayname()),
            tooltip=filename)

    def set_group(self, group):
        self.group = group

    def hide_view(self):
        self.view.set_visible(False)
        if self.group is not None:
            self.group.set_visible(False)
