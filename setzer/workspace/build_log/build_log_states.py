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

'''构建日志底部面板的纯逻辑（gi-free，可单测）。

包含三态状态机、宿主选择与高度预算。GTK 相关装配全部在
build_log_placement.py / build_log_panel*.py 中，本模块不导入 gi。
'''

VALID_STATES = ('hidden', 'peek', 'expanded')

def threshold_met(counts, mode):
    '''自动弹出门槛是否满足。counts 需含 errors / warnings / badboxes。'''
    if mode == 'never':
        return False
    errors = counts.get('errors', 0)
    warnings = counts.get('warnings', 0)
    badboxes = counts.get('badboxes', 0)
    if mode == 'errors':
        return errors > 0
    if mode == 'errors_warnings':
        return errors + warnings > 0
    if mode == 'all':
        return errors + warnings + badboxes > 0
    return False


def decide_state_after_build(state, auto_shown, is_auto, counts, mode,
                             close_when_clean=False):
    '''一次构建结束后决定面板的新状态；返回 None 表示保持现状。

    state       当前 visible 状态（hidden / peek / expanded）
    auto_shown  当前可见是否由构建自动打开
    is_auto     本次是否自动构建（打字停顿触发，含 PhiTeX 常驻增量）
    counts      {'errors': n, 'warnings': n, 'badboxes': n}
    mode        autoshow_build_log / auto_build_autoshow_log 的四档值
    close_when_clean  also close a log the user opened
    '''
    # 自动打开的面板，在后续构建不再命中自动弹出阈值时完全消失。收起判据
    # 必须与弹出判据同用 threshold_met，不能只看硬错误数：warnings/badboxes
    # 命中的面板若按 "errors==0" 收，下一次同样命中门槛的构建反而把它关掉，
    # 表现为「每点一次编译弹一次、再点一次关一次」的状态翻转。用户手动打开
    # 的面板不受影响（auto_shown=False）。
    if auto_shown and not threshold_met(counts, mode):
        return 'hidden'

    # A log never closes on errors, not even when it never opens by itself.
    if (close_when_clean and state != 'hidden'
            and not counts.get('errors', 0)
            and not threshold_met(counts, mode)):
        return 'hidden'

    if is_auto:
        if state == 'hidden' and threshold_met(counts, mode):
            return 'peek'
        return None

    # 手动构建：达到门槛就完整展开。已展开时无需动作；用户已收成
    # peek 时再次手动构建命中门槛会重新展开，符合「手动构建看日志」预期。
    if threshold_met(counts, mode) and state != 'expanded':
        return 'expanded'
    return None


def should_flash(errors, is_auto, opened, visible):
    '''Whether to draw attention to the panel after a build.

    Only for errors. An automatic build runs again after every pause in
    typing, so there it only flashes when the panel appears.
    '''
    if errors == 0:
        return False
    return opened or (visible and not is_auto)


def can_show_build_log(is_documents_mode, is_presentation,
                       has_buildable_document):
    '''欢迎页、全窗演示、没有 buildable 文档时不显示（挂起隐藏）。'''
    return is_documents_mode and not is_presentation and has_buildable_document


def shows_on_preview_side(position, sidebar_visible, preview_popped_out):
    '''Whether the log opens over the PDF instead of under the editor.'''
    return (position == 'automatic' and sidebar_visible
            and not preview_popped_out)


def compute_sheet_budget(host_height):
    '''展开态日志滚动区的最大内容高度（约宿主高度的 70%）。'''
    if host_height <= 0:
        return 160
    return max(160, min(int(host_height * 0.70), 800))


# Share of the host height the user can give the log. 0 means automatic:
# as tall as the content, up to compute_sheet_budget().
MIN_HEIGHT_FRACTION = 0.10
MAX_HEIGHT_FRACTION = 0.85
MIN_CONTENT_HEIGHT = 80


def height_fraction(height, host_height):
    '''Turn a dragged pixel height into the saved share of the host.'''
    if host_height <= 0:
        return None
    return min(MAX_HEIGHT_FRACTION,
               max(MIN_HEIGHT_FRACTION, height / host_height))


def fixed_content_height(fraction, host_height):
    '''Content height for a saved share, or None for automatic height.'''
    if (isinstance(fraction, bool) or not isinstance(fraction, (int, float))
            or not 0 < fraction <= 1 or host_height <= 0):
        return None
    fraction = min(MAX_HEIGHT_FRACTION, max(MIN_HEIGHT_FRACTION, fraction))
    return max(MIN_CONTENT_HEIGHT, round(host_height * fraction))
