#!/usr/bin/env python3
# coding: utf-8
'''The text keeps its width during a resize drag (ResizeWidthHold).'''

import builtins
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..'))
builtins._ = lambda text: text

import gi
gi.require_version('Gtk', '4.0')
gi.require_version('Adw', '1')
gi.require_version('GtkSource', '5')

from setzer.document.document_viewgtk import ResizeWidthHold


class ResizeWidthHoldTest(unittest.TestCase):

    def setUp(self):
        self.hold = ResizeWidthHold()
        self.assertEqual(self.hold.width_for(1000, 0.0), 1000)

    def test_single_change_applies_immediately(self):
        self.assertEqual(self.hold.width_for(700, 5.0), 700)
        self.assertFalse(self.hold.held)

    def test_slow_separate_changes_all_apply(self):
        for index, width in enumerate((900, 800, 700)):
            self.assertEqual(self.hold.width_for(width, 1.0 + index), width)
        self.assertFalse(self.hold.held)

    def test_drag_keeps_width_then_applies_final_width(self):
        self.assertEqual(self.hold.width_for(990, 1.00), 990)
        self.assertEqual(self.hold.width_for(980, 1.02), 990)
        self.assertEqual(self.hold.width_for(900, 1.04), 990)
        self.assertFalse(self.hold.release_if_settled(1.10))
        self.assertTrue(self.hold.release_if_settled(1.20))
        self.assertEqual(self.hold.width_for(900, 1.20), 900)

    def test_same_width_reallocation_does_not_extend_drag(self):
        self.hold.width_for(990, 1.00)
        self.hold.width_for(980, 1.02)
        self.assertEqual(self.hold.width_for(980, 1.12), 990)
        self.assertTrue(self.hold.release_if_settled(1.15))

    def test_not_allowed_always_follows_real_width(self):
        self.hold.width_for(990, 1.00)
        self.assertEqual(self.hold.width_for(980, 1.02), 990)
        self.assertEqual(self.hold.width_for(970, 1.04, allowed=False), 970)
        self.assertFalse(self.hold.held)


if __name__ == '__main__':
    unittest.main()
