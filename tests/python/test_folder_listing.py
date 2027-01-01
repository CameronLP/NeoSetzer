#!/usr/bin/env python3
# coding: utf-8

# Copyright (C) 2026-present Sam-Fic
# SPDX-License-Identifier: GPL-3.0-or-later

from pathlib import Path
import tempfile
import unittest

from setzer.project import folder_listing


class FolderListingTest(unittest.TestCase):

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        for name in ('main.tex', 'main.aux', 'main.synctex.gz', 'main.pdf',
                     'fig10.png', 'Fig2.png', '.hidden', 'chapters/one.tex',
                     '.git/config', 'figures/raw/plot.csv'):
            path = self.folder / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text('x', encoding='utf-8')

    def names(self, **options):
        return [entry.name for entry in
                folder_listing.list_folder(str(self.folder), **options)]

    def test_folders_first_and_numbers_in_order(self):
        self.assertEqual(self.names(), [
            'chapters', 'figures', 'Fig2.png', 'fig10.png', 'main.pdf', 'main.tex'])

    def test_build_files_on_request(self):
        self.assertEqual(self.names(build_files=True)[-4:], [
            'main.aux', 'main.pdf', 'main.synctex.gz', 'main.tex'])

    def test_missing_folder(self):
        self.assertEqual(folder_listing.list_folder(str(self.folder / 'no')), [])

    def test_search_covers_subfolders_names_first(self):
        (self.folder / 'figures/one.pdf').write_text('x', encoding='utf-8')
        files = folder_listing.list_all_files(str(self.folder))
        found = folder_listing.search_files(files, str(self.folder), 'FIG')
        self.assertEqual([entry.name for entry in found],
                         ['Fig2.png', 'fig10.png', 'one.pdf', 'plot.csv'])

    def test_linked_folder_is_not_followed(self):
        (self.folder / 'loop').symlink_to(self.folder)
        names = [entry.name for entry in
                 folder_listing.list_all_files(str(self.folder))]
        self.assertEqual(names.count('main.tex'), 1)

    def test_only_text_opens_in_the_editor(self):
        image = self.folder / 'image.dat'
        image.write_bytes(b'\x89PNG\0\0')
        self.assertFalse(folder_listing.is_text_file(str(image)))
        self.assertFalse(folder_listing.is_text_file(str(self.folder / 'main.pdf')))
        self.assertTrue(folder_listing.is_text_file(str(self.folder / 'main.tex')))


if __name__ == '__main__':
    unittest.main()
