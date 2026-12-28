r"""The lists of labels and sources to insert as \ref and \cite."""

import os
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
from gi.repository import Gdk, Gtk

from setzer.document import insert_targets

gtk_ready = Gtk.init_check() and Gdk.Display.get_default() is not None

if gtk_ready:
    from setzer.workspace.shortcutsbar.insert_target_popover import (
        CitationPopover, ReferencePopover)

MAIN = r'''\documentclass{article}
\begin{document}
\section{Methods \& \textbf{data}}\label{sec:methods}
See \autoref{fig:map}, \autoref{tab:sites} and \ref{sec:methods}.
% \label{old}
\begin{figure}
  \begin{minipage}{1cm}\includegraphics{map}\caption[Short]{Map of the {sites}}\end{minipage}
  \label{fig:map}
\end{figure}
\begin{equation}
  a = b \label{eq:a}
\end{equation}
\input{parts/table}
\bibliography{refs}
\end{document}
'''
TABLE = r'''\begin{table*}\caption{Sites}\label{tab:sites}\end{table*} \citep{b2020}'''
BIB = '''@article{b2020, author={Brando, V. and Dekker, A.}, title={Water {Colour}}, year=2020}
@book{a2019, author={Åsen, Ola}, title={Light}, year=2019}
@misc{www, title={A Website}, year=2021}'''


class GetLabelsTest(unittest.TestCase):

    def test_kinds_and_descriptions(self):
        self.assertEqual(
            [tuple(label.values()) for label in insert_targets.get_labels(MAIN)],
            [('sec:methods', 'section', 'Methods & data'),
             ('fig:map', 'figure', 'Map of the sites'),
             ('eq:a', 'equation', 'a = b')])

    def test_unfinished_text(self):
        for text in (r'\end{figure}', r'\caption{a', r'\begin{figure}\label{x}',
                     r'\section{', r'\label{}'):
            insert_targets.get_labels(text)

    def test_sources(self):
        self.assertEqual(
            [(source['key'], source['title'], source['description'])
             for source in insert_targets.get_sources(BIB)],
            [('www', 'A Website 2021', ''),
             ('b2020', 'Brando & Dekker 2020', 'Water Colour'),
             ('a2019', 'Åsen 2019', 'Light')])


class EditTest(unittest.TestCase):

    def test_reference(self):
        edit = insert_targets.get_reference_edit
        self.assertEqual(edit('See ', '', 'a', '\\ref'), (0, '\\ref{a}'))
        self.assertEqual(edit('See \\ref{', '}', 'a', '\\cref'), (0, 'a'))
        self.assertEqual(edit('\\cref{b', '}', 'a', '\\cref'), (0, ',a'))
        self.assertEqual(edit('\\href{', '}', 'a', '\\ref'), (0, '\\ref{a}'))

    def test_citation(self):
        edit = insert_targets.get_citation_edit
        self.assertEqual(edit('See ', '', 'a', '\\citep'), (0, '\\citep{a}'))
        self.assertEqual(edit('\\citet{b}', '', 'a', '\\citep'), (-1, ', a'))


class InsertTargetsTest(unittest.TestCase):

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = folder.name
        os.mkdir(self.path('parts'))
        for name, text in (('main.tex', MAIN), ('parts/table.tex', TABLE), ('refs.bib', BIB)):
            with open(self.path(name), 'w', encoding='utf-8') as file:
                file.write(text)
        self.open = {}
        self.main = self.document('main.tex', MAIN)
        self.workspace = SimpleNamespace(
            get_root_or_active_latex_document=lambda: self.main,
            resolve_project_root_filename=lambda document: None,
            get_document_by_filename=self.open.get)
        self.targets = insert_targets.InsertTargets(self.workspace)

    def path(self, name):
        return os.path.join(self.root, name)

    def document(self, name, text):
        document = SimpleNamespace(
            text=text, get_filename=lambda: name and self.path(name))
        document.get_all_text = lambda: document.text
        if name:
            self.open[self.path(name)] = document
        return document

    def keys(self, document):
        return [label['key'] for label in self.targets.get_labels(document)]

    def test_open_and_closed_files(self):
        everything = ['sec:methods', 'fig:map', 'eq:a', 'tab:sites']
        self.assertEqual(self.keys(self.main), everything)
        table = self.document('parts/table.tex', TABLE + r'\section{N}\label{new}')
        self.assertEqual(self.keys(table), everything + ['new'])
        self.assertEqual(len(self.targets.get_sources(table)), 3)

    def test_text_that_is_not_saved(self):
        self.main.text = MAIN.replace('fig:map', 'fig:other')
        self.assertIn('fig:other', self.keys(self.main))
        self.main = self.document(None, r'\section{A}\label{a}')
        self.assertEqual(self.keys(self.main), ['a'])

    def test_most_used_command(self):
        used = self.targets.get_most_used_command
        self.assertEqual(used(self.main, ('\\ref', '\\autoref')), '\\autoref')
        self.assertEqual(used(self.main, ('\\cite', '\\citep')), '\\citep')
        self.assertEqual(used(self.main, ('\\parencite', '\\autocite')), '\\parencite')


@unittest.skipUnless(gtk_ready, 'needs a display')
class PopoverTest(unittest.TestCase):

    def make(self, cls, items, command):
        targets = SimpleNamespace(
            get_labels=lambda document: items, get_sources=lambda document: items,
            get_most_used_command=lambda document, commands: command)
        anchor = Gtk.Box()
        window = Gtk.Window(child=anchor)
        self.addCleanup(window.destroy)
        from setzer.app.service_locator import ServiceLocator
        original = ServiceLocator.get_main_window
        ServiceLocator.get_main_window = lambda: SimpleNamespace(shortcutsbar_anchor=anchor)
        self.addCleanup(setattr, ServiceLocator, 'get_main_window', original)
        popover = cls(None, None, targets)
        popover.build()
        self.addCleanup(popover.popover.unparent)
        popover.update(None)
        return popover

    def shown(self, popover):
        return [item.target['key'] for item in popover.store]

    def test_search_and_keys(self):
        popover = self.make(ReferencePopover, insert_targets.get_labels(MAIN), '\\autoref')
        self.assertEqual(popover.command_dropdown.get_selected_item().get_string(), '\\autoref')
        popover.search_entry.set_text('MAP sites')
        self.assertEqual(self.shown(popover), ['fig:map'])
        popover.search_entry.set_text('zzz')
        self.assertEqual(popover.stack.get_visible_child_name(), 'empty')
        popover.search_entry.set_text('')
        inserted = []
        popover.insert = lambda target: inserted.append(target['key'])
        popover.on_search_key(None, Gdk.KEY_Down, 0, 0)
        popover.on_search_activate(None)
        self.assertEqual(inserted, ['fig:map'])

    def test_search_in_authors(self):
        popover = self.make(CitationPopover, insert_targets.get_sources(BIB), '\\citep')
        popover.search_entry.set_text('dekker colour')
        self.assertEqual(self.shown(popover), ['b2020'])

    def test_chosen_command_stays(self):
        popover = self.make(CitationPopover, [], '\\cite')
        self.assertEqual(popover.empty_label.get_text(), 'No sources in this project yet')
        popover.command_dropdown.set_selected(2)
        popover.update(None)
        self.assertEqual(popover.command_dropdown.get_selected(), 2)


if __name__ == '__main__':
    unittest.main()
