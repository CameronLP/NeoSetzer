"""Search in the Commits view of the Git page."""

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from types import SimpleNamespace

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..'))

import builtins
builtins._ = getattr(builtins, '_', lambda text: text)

import gi
gi.require_version('Gtk', '4.0')
gi.require_version('Gdk', '4.0')
from gi.repository import Gdk, GLib, Gtk

from setzer.vcs.git_repository import GitRepository, filter_commits

gtk_ready = Gtk.init_check() and Gdk.Display.get_default() is not None

if gtk_ready:
    from setzer.workspace.sidebar.git import git_section
    from setzer.workspace.sidebar.git.git_page_viewgtk import GitPageView
    from setzer.workspace.sidebar.git.git_section_viewgtk import GitSectionView


@unittest.skipUnless(shutil.which('git'), 'needs git')
class SearchHistoryTest(unittest.TestCase):

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = folder.name
        self.git('init', '-q')
        self.git('config', 'user.name', 'Test Author')
        self.git('config', 'user.email', 'test@example.com')
        self.commit('main.tex', 'Start the paper')
        self.commit('sections/blåbær.tex', 'Add Results', 'Closes the last gap.')
        for number in range(15):
            self.commit('main.tex', 'Edit %d' % number)
        self.repo = GitRepository(self.root)
        self.repo.state = {'commit_hash': self.head()}

    def git(self, *args):
        return subprocess.run(
            ('git',) + args, cwd=self.root, check=True, capture_output=True,
            text=True).stdout.strip()

    def head(self):
        return self.git('rev-parse', '--short', 'HEAD')

    def commit(self, path, *messages):
        filename = os.path.join(self.root, path)
        os.makedirs(os.path.dirname(filename), exist_ok=True)
        with open(filename, 'a', encoding='utf-8') as file:
            file.write('text\n')
        self.git('add', '-A')
        self.git('commit', '-q', *(part for text in messages for part in ('-m', text)))

    def search(self, query):
        found = []
        loop = GLib.MainLoop()
        self.repo.search_history(query, lambda commits: (found.extend(commits), loop.quit())[1])
        guard = GLib.timeout_add_seconds(10, loop.quit)
        loop.run()
        GLib.source_remove(guard)
        return [commit['subject'] for commit in found]

    def test_finds_old_commits(self):
        self.assertEqual(self.search('START paper'), ['Start the paper'])

    def test_body_file_name_author_and_hash(self):
        self.assertEqual(self.search('last gap'), ['Add Results'])
        self.assertEqual(self.search('blåbær'), ['Add Results'])
        self.assertEqual(len(self.search('test author')), 17)
        self.assertEqual(self.search(self.head()), ['Edit 14'])
        self.assertEqual(self.search('nothing like this'), [])

    def test_new_commit_is_found(self):
        self.search('edit')
        self.commit('main.tex', 'Brand new')
        self.repo.state = {'commit_hash': self.head()}
        self.assertEqual(self.search('brand new'), ['Brand new'])


class FilterCommitsTest(unittest.TestCase):

    def test_short_words_do_not_match_the_hash(self):
        commits = [{'full_hash': 'abcdef12', 'search': 'message'}]
        self.assertEqual(filter_commits(commits, 'abc'), [])
        self.assertEqual(filter_commits(commits, 'abcd'), commits)


@unittest.skipUnless(gtk_ready, 'needs a display')
class SearchViewTest(unittest.TestCase):

    def setUp(self):
        self.commit = {'hash': 'abc1234', 'subject': 'Latest', 'author': 'A', 'timestamp': 0}
        self.requests = []
        section = git_section.GitSection.__new__(git_section.GitSection)
        section.view = GitSectionView()
        section.repo = SimpleNamespace(
            state={'history': [self.commit]},
            search_history=lambda query, callback: self.requests.append((query, callback)))
        self.section = section

    def titles(self):
        titles, row = [], self.section.view.history_list.get_first_child()
        while row is not None:
            titles.append(row.get_title())
            row = row.get_next_sibling()
        return titles

    def type(self, text):
        self.section.on_history_search_changed(SimpleNamespace(get_text=lambda: text))

    def test_only_the_last_search_is_shown(self):
        view = self.section.view
        self.type('a')
        self.type('ab')
        self.requests[1][1]([dict(self.commit, subject='Found')])
        self.requests[0][1]([])
        self.assertEqual(self.titles(), ['Found'])
        self.type('')
        self.assertEqual(self.titles(), ['Latest'])
        self.assertFalse(view.history_no_results.get_visible())

    def test_no_results(self):
        view = self.section.view
        self.type('zzz')
        self.requests[0][1]([])
        self.assertTrue(view.history_no_results.get_visible())
        self.assertFalse(view.history_empty.get_visible())

    def test_search_button_is_in_the_corner_and_opens_commits(self):
        view = self.section.view
        page = GitPageView(view)
        self.assertIs(page.toolbar.get_first_child(), page.search_button)
        page.search_button.set_active(True)
        self.assertTrue(page.search_revealer.get_reveal_child())
        self.assertEqual(view.repo_view_stack.get_visible_child_name(), 'commits')
        view.history_search.set_text('old')
        page.view_toggle.set_active_name('changes')
        self.assertFalse(page.search_revealer.get_reveal_child())
        self.assertEqual(view.history_search.get_text(), '')

    def test_search_closes_with_escape_and_without_repository(self):
        page = GitPageView(self.section.view)
        page.search_button.set_active(True)
        self.section.view.history_search.emit('stop-search')
        self.assertFalse(page.search_button.get_active())
        page.search_button.set_active(True)
        self.section.view.show_init()
        self.assertFalse(page.search_button.get_visible())
        self.assertFalse(page.search_revealer.get_reveal_child())


if __name__ == '__main__':
    unittest.main()
