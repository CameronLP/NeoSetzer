#!/usr/bin/env python3
# Copyright (C) 2026-present Sam-Fic
# SPDX-License-Identifier: GPL-3.0-or-later
'''Git is asked for English messages, whatever the language of the system.

_missing_head and classify_git_error look for English words in its output.
'''

import builtins
import os
import subprocess
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

if not hasattr(builtins, '_'):
    builtins._ = lambda text: text

from setzer.helpers import sandbox
from setzer.vcs import git_repository

GERMAN = {'LANGUAGE': 'de', 'LANG': 'de_DE.UTF-8', 'LC_ALL': 'de_DE.UTF-8'}


class GitMessageLanguageTest(unittest.TestCase):

    def run_and_capture(self):
        with mock.patch.dict(os.environ, GERMAN), \
                mock.patch.object(git_repository.subprocess, 'run',
                                  return_value=SimpleNamespace(
                                      returncode=0, stdout=b'')) as run:
            git_repository.run_git(['status'], ROOT)
        return run.call_args

    def test_messages_are_english_and_the_character_set_stays(self):
        with mock.patch.object(sandbox, 'is_flatpak', return_value=False):
            env = self.run_and_capture().kwargs['env']
        self.assertEqual(env['LANGUAGE'], 'en')
        self.assertEqual(env['LC_ALL'], 'de_DE.UTF-8')

    def test_flatpak_passes_the_language_to_the_host(self):
        with mock.patch.object(sandbox, 'is_flatpak', return_value=True), \
                mock.patch.object(sandbox, 'which_on_host', return_value='git'), \
                mock.patch.object(sandbox, 'spawn_argv', side_effect=lambda argv: [
                    'flatpak-spawn', '--host'] + argv):
            argv = self.run_and_capture().args[0]
        self.assertIn('--env=LANGUAGE=en', argv[:argv.index('git')])

    def test_repository_without_commits(self):
        # Shows the bug only where Git has German messages installed.
        with tempfile.TemporaryDirectory() as folder, \
                mock.patch.object(sandbox, 'is_flatpak', return_value=False), \
                mock.patch.dict(os.environ, GERMAN):
            subprocess.run(['git', 'init', '-q', folder], check=True)
            code, output = git_repository.run_git(['diff', 'HEAD'], folder)
        self.assertNotEqual(code, 0)
        self.assertTrue(git_repository._missing_head(output), output)


if __name__ == '__main__':
    unittest.main()
