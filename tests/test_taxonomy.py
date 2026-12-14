import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, '..')
sys.path.insert(0, os.path.join(ROOT, 'scripts'))  # the code under test lives in scripts/

import taxonomy as tx  # noqa: E402

REAL = os.path.join(ROOT, 'data', 'taxonomy.json')

SAMPLE = {
    'version': 1,
    'categories': [
        {'id': 'economy', 'label': 'Economy', 'subcategories': [
            {'id': 'shops', 'label': 'Shops'}, {'id': 'jobs', 'label': 'Jobs'}, {'id': 'old-thing', 'label': 'Old', 'deprecated': True}]},
        {'id': 'gameplay', 'label': 'Gameplay', 'subcategories': [{'id': 'crates', 'label': 'Crates'}, {'id': 'pvp', 'label': 'PvP'}]},
        {'id': 'world', 'label': 'World', 'subcategories': [{'id': 'teleport', 'label': 'Teleport'}]},
        {'id': 'misc', 'label': 'Misc', 'subcategories': []},
        {'id': 'retired', 'label': 'Retired', 'deprecated': True, 'subcategories': [{'id': 'ghost', 'label': 'Ghost'}]},
    ],
}


def errs(category='economy', extra=None, subs=None):
    return tx.classification_errors(SAMPLE, category, extra, subs)


class RealTaxonomy(unittest.TestCase):
    def test_file_in_repo_is_well_formed(self):
        with open(REAL, encoding='utf-8') as f:
            self.assertEqual(tx.check_taxonomy(json.load(f)), [])


class CheckTaxonomy(unittest.TestCase):
    def test_sample_is_fine(self):
        self.assertEqual(tx.check_taxonomy(SAMPLE), [])

    def test_duplicate_id_across_categories_and_subcategories(self):
        bad = json.loads(json.dumps(SAMPLE))
        bad['categories'][1]['subcategories'].append({'id': 'shops', 'label': 'Shops again'})
        self.assertTrue(any('already used' in e for e in tx.check_taxonomy(bad)))

    def test_bad_id_missing_label_missing_list(self):
        bad = {'version': 1, 'categories': [
            {'id': 'Bad_Id', 'label': 'x', 'subcategories': []},
            {'id': 'ok', 'label': ' ', 'subcategories': []},
            {'id': 'nolist', 'label': 'x'}]}
        found = ' | '.join(tx.check_taxonomy(bad))
        self.assertIn('kebab-case', found)
        self.assertIn('non-empty label', found)
        self.assertIn('"subcategories" list', found)

    def test_shape_errors(self):
        self.assertTrue(tx.check_taxonomy([]))
        self.assertTrue(tx.check_taxonomy({'version': 'x', 'categories': []}))


class Classification(unittest.TestCase):
    def test_valid_cases(self):
        self.assertEqual(errs(), [])
        self.assertEqual(errs('economy', None, ['shops', 'jobs']), [])
        self.assertEqual(errs('gameplay', ['economy'], ['crates', 'shops']), [])
        self.assertEqual(errs('misc'), [])

    def test_category_required_and_known(self):
        self.assertTrue(any('required' in e for e in errs(None)))
        self.assertTrue(any('not a known category' in e and 'economy' in e for e in errs('nope')))
        self.assertTrue(any('deprecated' in e for e in errs('retired')))

    def test_extra_categories_rules(self):
        self.assertTrue(any('at most 2' in e for e in errs('economy', ['gameplay', 'world', 'misc'])))
        self.assertTrue(any('more than once' in e for e in errs('economy', ['world', 'world'])))
        self.assertTrue(any('repeats the main category' in e for e in errs('economy', ['economy'])))
        self.assertTrue(any('not a known category' in e for e in errs('economy', ['nope'])))
        self.assertTrue(any('must be a list' in e for e in errs('economy', 'world')))

    def test_subcategory_must_belong_to_a_chosen_category(self):
        found = errs('economy', None, ['crates'])
        self.assertTrue(any('belongs to "gameplay"' in e and 'extra_categories' in e for e in found), found)
        self.assertEqual(errs('economy', ['gameplay'], ['crates']), [])

    def test_subcategory_limits_and_unknowns(self):
        six = ['shops', 'jobs', 'crates', 'pvp', 'teleport', 'old-thing']
        self.assertTrue(any('at most 5' in e for e in errs('economy', ['gameplay', 'world'], six)))
        self.assertTrue(any('more than once' in e for e in errs('economy', None, ['shops', 'shops'])))
        found = errs('economy', None, ['nope'])
        self.assertTrue(any('is not known' in e for e in found))
        self.assertTrue(any('deprecated' in e for e in errs('economy', None, ['old-thing'])))

    def test_wrong_types(self):
        self.assertTrue(any('must be a list' in e for e in errs('economy', None, 'shops')))
        self.assertTrue(any('plain text' in e for e in errs('economy', None, [1, 2])))
        self.assertTrue(any('plain text' in e for e in errs(['economy'])))

    def test_invalid_main_category_does_not_hide_other_problems(self):
        found = errs('nope', ['world'], ['teleport', 'nope2'])
        self.assertTrue(any('not a known category' in e for e in found))
        self.assertTrue(any('nope2' in e for e in found))


if __name__ == '__main__':
    unittest.main()
