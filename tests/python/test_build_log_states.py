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

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..'))

from setzer.workspace.build_log import build_log_states as S


def counts(errors=0, warnings=0, badboxes=0):
    return {'errors': errors, 'warnings': warnings, 'badboxes': badboxes}


class ThresholdTest(unittest.TestCase):

    def test_modes(self):
        c = counts(errors=0, warnings=1, badboxes=1)
        self.assertFalse(S.threshold_met(c, 'errors'))
        self.assertTrue(S.threshold_met(c, 'errors_warnings'))
        self.assertTrue(S.threshold_met(c, 'all'))
        self.assertFalse(S.threshold_met(c, 'never'))
        self.assertFalse(S.threshold_met(counts(), 'all'))


class DecideStateTest(unittest.TestCase):

    def decide(self, **kw):
        defaults = dict(state='hidden', auto_shown=False, is_auto=False,
                        counts=counts(errors=1), mode='errors')
        defaults.update(kw)
        return S.decide_state_after_build(**defaults)

    def test_user_opened_log_stays_open_by_default(self):
        for state in ('peek', 'expanded'):
            for is_auto in (False, True):
                self.assertIsNone(self.decide(
                    state=state, is_auto=is_auto, counts=counts()))

    def test_user_opened_log_closes_when_clean(self):
        for state in ('peek', 'expanded'):
            for is_auto in (False, True):
                for mode in ('errors', 'errors_warnings', 'all', 'never'):
                    self.assertEqual(self.decide(
                        state=state, is_auto=is_auto, mode=mode,
                        counts=counts(), close_when_clean=True), 'hidden')

    def test_close_when_clean_follows_the_threshold(self):
        warning = dict(state='expanded', counts=counts(warnings=1),
                       close_when_clean=True)
        self.assertEqual(self.decide(mode='errors', **warning), 'hidden')
        self.assertIsNone(self.decide(mode='errors_warnings', **warning))

    def test_close_when_clean_never_closes_on_errors(self):
        for mode in ('errors', 'errors_warnings', 'all', 'never'):
            self.assertIsNone(self.decide(
                state='expanded', mode=mode, close_when_clean=True))

    def test_close_when_clean_leaves_a_hidden_log_alone(self):
        self.assertIsNone(self.decide(
            counts=counts(), close_when_clean=True))

    def test_auto_build_peeks_on_threshold(self):
        self.assertEqual(self.decide(is_auto=True), 'peek')

    def test_auto_build_does_not_expand_an_already_peeking_panel(self):
        self.assertIsNone(self.decide(is_auto=True, state='peek'))

    def test_auto_build_respects_never(self):
        self.assertIsNone(self.decide(is_auto=True, mode='never'))

    def test_manual_build_expands(self):
        self.assertEqual(self.decide(), 'expanded')

    def test_manual_build_keeps_expanded(self):
        self.assertIsNone(self.decide(state='expanded'))

    def test_auto_shown_panel_hides_after_success(self):
        self.assertEqual(self.decide(
            auto_shown=True, state='expanded',
            counts=counts(errors=0)), 'hidden')

    def test_auto_shown_warnings_only_panel_stays_under_its_mode(self):
        # issue: 弹出按 threshold_met、收起却按 errors==0，导致
        # errors_warnings/all 档下 warnings/badboxes 命中的面板，下一次
        # 同样命中门槛的构建反而被关掉——表现为逐次构建状态翻转。
        self.assertIsNone(self.decide(
            auto_shown=True, state='expanded',
            counts=counts(warnings=2), mode='errors_warnings'))
        self.assertIsNone(self.decide(
            auto_shown=True, state='expanded',
            counts=counts(badboxes=1), mode='all'))

    def test_auto_shown_peek_stays_for_warnings_only_auto_build(self):
        self.assertIsNone(self.decide(
            auto_shown=True, is_auto=True, state='peek',
            counts=counts(warnings=1), mode='errors_warnings'))

    def test_auto_shown_panel_hides_when_next_build_below_threshold(self):
        self.assertEqual(self.decide(
            auto_shown=True, state='expanded',
            counts=counts(warnings=1), mode='errors'), 'hidden')
        self.assertEqual(self.decide(
            auto_shown=True, state='expanded',
            counts=counts(), mode='all'), 'hidden')

    def test_user_panel_stays_after_success(self):
        self.assertIsNone(self.decide(
            auto_shown=False, state='expanded',
            counts=counts(errors=0)))

    def test_auto_shown_panel_with_errors_does_not_hide(self):
        self.assertIsNone(self.decide(
            auto_shown=True, is_auto=True, state='peek',
            counts=counts(errors=2)))


class CanShowTest(unittest.TestCase):

    def can_show(self, **kw):
        defaults = dict(is_documents_mode=True, is_presentation=False,
                        has_buildable_document=True)
        defaults.update(kw)
        return S.can_show_build_log(**defaults)

    def test_shown_with_a_document(self):
        self.assertTrue(self.can_show())

    def test_welcome_and_presentation_suspend(self):
        self.assertFalse(self.can_show(is_documents_mode=False))
        self.assertFalse(self.can_show(is_presentation=True))

    def test_no_buildable_document_suspends(self):
        self.assertFalse(self.can_show(has_buildable_document=False))


class BudgetTest(unittest.TestCase):

    def test_clamps(self):
        self.assertEqual(S.compute_sheet_budget(0), 160)
        self.assertEqual(S.compute_sheet_budget(200), 160)
        self.assertEqual(S.compute_sheet_budget(2000), 800)
        self.assertEqual(S.compute_sheet_budget(800), 560)

    def test_dragged_height_survives_the_round_trip(self):
        fraction = S.height_fraction(300, 1000)
        self.assertEqual(S.fixed_content_height(fraction, 1000), 300)
        # Same share after the window was made smaller.
        self.assertEqual(S.fixed_content_height(fraction, 500), 150)

    def test_dragged_height_is_limited(self):
        self.assertEqual(S.height_fraction(-50, 1000), S.MIN_HEIGHT_FRACTION)
        self.assertEqual(S.height_fraction(5000, 1000), S.MAX_HEIGHT_FRACTION)
        self.assertEqual(S.fixed_content_height(0.1, 200), S.MIN_CONTENT_HEIGHT)
        self.assertIsNone(S.height_fraction(300, 0))

    def test_unset_or_invalid_share_means_automatic(self):
        for value in (0, None, 'x', True, -1, 2, float('nan')):
            self.assertIsNone(S.fixed_content_height(value, 1000), value)


if __name__ == '__main__':
    unittest.main()
