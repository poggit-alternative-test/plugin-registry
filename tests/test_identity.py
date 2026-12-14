import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'scripts'))  # the code under test lives in scripts/

import identity as ident  # noqa: E402

INDEX = [
    {'id': 'alice/Old', 'repo_url': 'https://github.com/alice/New', 'repo_id': 111, 'approved_at': '2026-08-17T00:00:00Z'},
    {'id': 'bob/Legacy', 'repo_url': 'https://github.com/bob/Legacy', 'approved_at': '2026-08-17T00:00:00Z'},
    {'id': 'carol/Same', 'repo_url': 'https://github.com/carol/Same', 'repo_id': 333, 'approved_at': '2026-08-17T00:00:00Z'},
]


class FindExisting(unittest.TestCase):
    def test_a_renamed_repository_is_found_by_its_id_not_its_new_name(self):
        entry, how = ident.find_existing(INDEX, 'alice/New', 111)
        self.assertEqual((entry['id'], how), ('alice/Old', 'repo_id'))

    def test_found_by_id_when_the_submission_uses_the_approved_name(self):
        entry, how = ident.find_existing(INDEX, 'CAROL/same', 333)
        self.assertEqual((entry['id'], how), ('carol/Same', 'repo_id'))
        entry, how = ident.find_existing(INDEX, 'bob/legacy', 999)  # a legacy entry has no repo_id: matched by name
        self.assertEqual((entry['id'], how), ('bob/Legacy', 'id'))

    def test_new_plugin(self):
        self.assertEqual(ident.find_existing(INDEX, 'dave/Brand-New', 444), (None, None))

    def test_repo_id_wins_over_a_name_collision(self):
        index = INDEX + [{'id': 'alice/New', 'repo_url': 'https://github.com/alice/New', 'repo_id': 555}]
        entry, how = ident.find_existing(index, 'alice/New', 111)
        self.assertEqual((entry['id'], how), ('alice/Old', 'repo_id'))


class Rename(unittest.TestCase):
    def test_is_rename(self):
        self.assertTrue(ident.is_rename(INDEX[0], 'alice/Old'))   # the entry now points at alice/New
        self.assertFalse(ident.is_rename(INDEX[0], 'ALICE/new'))
        self.assertFalse(ident.is_rename(INDEX[2], 'carol/same'))

    def test_current_name_falls_back_to_the_id(self):
        self.assertEqual(ident.current_name({'id': 'x/y'}), 'x/y')
        self.assertEqual(ident.current_name({'id': 'x/y', 'repo_url': 'https://github.com/a/b/'}), 'a/b')


class IdentityErrors(unittest.TestCase):
    def errors(self, plugin_id, repo_id, created=''):
        entry, how = ident.find_existing(INDEX, plugin_id, repo_id)
        return ident.identity_errors(entry, how, plugin_id, repo_id, created)

    def test_fine_cases(self):
        self.assertEqual(self.errors('dave/New', 444), [])                       # new plugin
        self.assertEqual(self.errors('carol/Same', 333), [])                     # same repository
        self.assertEqual(self.errors('alice/New', 111), [])                      # renamed, found by id
        self.assertEqual(self.errors('bob/Legacy', 222, '2026-08-01T00:00:00Z'), [])  # legacy, created before approval

    def test_same_name_different_repository_is_refused(self):
        found = self.errors('carol/Same', 999)
        self.assertEqual(len(found), 1)
        self.assertIn('different repository', found[0])
        self.assertIn('repository id 333', found[0])
        self.assertIn('removals/README.md', found[0])

    def test_the_old_name_of_a_renamed_repository_taken_by_a_stranger(self):
        found = self.errors('alice/Old', 777)
        self.assertEqual(len(found), 1)
        self.assertIn('currently alice/New', found[0])

    def test_legacy_entry_and_a_repository_created_after_approval(self):
        found = self.errors('bob/Legacy', 222, '2026-09-30T00:00:00Z')
        self.assertEqual(len(found), 1)
        self.assertIn('after the registry entry', found[0])

    def test_missing_dates_do_not_block(self):
        self.assertEqual(self.errors('bob/Legacy', 222, ''), [])


if __name__ == '__main__':
    unittest.main()
