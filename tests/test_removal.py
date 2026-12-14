import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'scripts'))  # the code under test lives in scripts/

import removal as rm  # noqa: E402


def parse(text):
    return rm.parse_request(text)


class ParseRequest(unittest.TestCase):
    def test_minimal_and_with_reason(self):
        req, errs = parse('repo_url: https://github.com/Owner/My-Repo\n')
        self.assertEqual(errs, [])
        self.assertEqual((req['owner'], req['repo'], req['id'], req['reason']), ('Owner', 'My-Repo', 'Owner/My-Repo', None))
        req, errs = parse('repo_url: https://github.com/o/r/\nreason: No longer maintained\n')
        self.assertEqual((errs, req['reason'], req['repo']), ([], 'No longer maintained', 'r'))

    def test_repo_url_must_be_a_plain_github_repo(self):
        for bad in ['', 'github.com/o/r', 'https://gitlab.com/o/r', 'https://github.com/o', 'https://github.com/o/r/tree/main',
                    'https://github.com/-o/r', 'https://github.com/o/..', 'https://github.com/o/r?x=1', 'http://github.com/o/r',
                    'https://github.com/o/r; rm -rf /']:
            req, errs = parse(f'repo_url: "{bad}"\n')
            self.assertIsNone(req, bad)
            self.assertTrue(errs, bad)

    def test_missing_or_wrong_types(self):
        self.assertTrue(parse('reason: x\n')[1])
        self.assertTrue(parse('repo_url: [a, b]\n')[1])
        self.assertTrue(parse('- just\n- a list\n')[1])
        self.assertTrue(parse('')[1])
        self.assertTrue(parse('repo_url: [unclosed\n')[1])

    def test_unknown_fields_are_rejected(self):
        req, errs = parse('repo_url: https://github.com/o/r\nforce: true\n')
        self.assertIsNone(req)
        self.assertTrue(any('force' in e for e in errs))

    def test_reason_rules(self):
        base = 'repo_url: https://github.com/o/r\n'
        self.assertTrue(any('at most 200' in e for e in parse(base + 'reason: ' + 'x' * 201 + '\n')[1]))
        self.assertEqual(parse(base + 'reason: ' + 'x' * 200 + '\n')[1], [])
        self.assertTrue(any('single line' in e for e in parse(base + 'reason: |\n  one\n  two\n')[1]))
        self.assertTrue(any('plain text' in e for e in parse(base + 'reason: [a]\n')[1]))
        self.assertTrue(any('control' in e for e in parse(base + 'reason: "bell\\u0007"\n')[1]))
        self.assertIsNone(parse(base + 'reason: "   "\n')[0]['reason'])


class PrFiles(unittest.TestCase):
    def test_exactly_one_new_request_file(self):
        self.assertEqual(rm.check_pr_files([{'filename': 'removals/o-r.yaml', 'status': 'added'}]), ('removals/o-r.yaml', []))
        self.assertEqual(rm.check_pr_files([{'filename': 'removals/o-r.yml', 'status': 'added'}])[1], [])

    def test_anything_else_is_rejected(self):
        added = lambda n: {'filename': n, 'status': 'added'}
        for files in ([], [added('removals/a.yaml'), added('removals/b.yaml')],
                      [added('removals/a.yaml'), added('data/index.json')],
                      [added('removals/a.yaml'), added('data/taxonomy.json')],
                      [added('submissions/a.yaml')], [added('removals/sub/a.yaml')], [added('removals/a.txt')],
                      [added('removals/README.md')], [{'filename': 'removals/a.yaml', 'status': 'modified'}],
                      [added('removals/../data/index.json')]):
            path, errs = rm.check_pr_files(files)
            self.assertIsNone(path, files)
            self.assertTrue(errs, files)


class Index(unittest.TestCase):
    def test_find_entry_ignores_case(self):
        idx = [{'id': 'Owner/Repo'}, {'id': 'a/b'}]
        self.assertIs(rm.find_entry(idx, 'owner/repo'), idx[0])
        self.assertIsNone(rm.find_entry(idx, 'a/c'))

    def test_a_renamed_repository_is_found_by_its_new_name_and_its_old_id(self):
        idx = [{'id': 'alice/Old', 'repo_url': 'https://github.com/alice/New', 'repo_id': 1}, {'id': 'a/b'}]
        self.assertIs(rm.find_entry(idx, 'alice/new'), idx[0])
        self.assertIs(rm.find_entry(idx, 'alice/old'), idx[0])
        self.assertIsNone(rm.find_entry(idx, 'alice/other'))

    def test_the_id_wins_over_somebody_elses_current_name(self):
        idx = [{'id': 'x/y', 'repo_url': 'https://github.com/other/name'}, {'id': 'other/name', 'repo_url': 'https://github.com/other/name'}]
        self.assertIs(rm.find_entry(idx, 'other/name'), idx[1])


class Requester(unittest.TestCase):
    def test_only_the_owner_of_the_registered_repository_is_verified(self):
        self.assertEqual(rm.classify_requester('Alice', 'current', 'alice')[0], 'owner')
        self.assertEqual(rm.classify_requester('alice', 'current', 'Alice')[0], 'owner')

    def test_everyone_else_needs_confirmation_never_an_error(self):
        for author, state, owner in [('bob', 'current', 'alice'), ('', 'current', 'alice'), ('alice', 'gone', None),
                                     ('alice', 'different', None), ('alice', 'unknown', None)]:
            v, msg = rm.classify_requester(author, state, owner)
            self.assertEqual(v, 'needs-confirmation', (author, state))
            self.assertIn('approved', msg)

    def test_a_repository_that_is_gone_or_replaced_is_never_proof_of_ownership(self):
        # the owner name in the URL means nothing once the repository is gone or the name belongs to another repository
        self.assertIn('no longer exists', rm.classify_requester('alice', 'gone', 'alice')[1])
        self.assertIn('NOT the registered one', rm.classify_requester('alice', 'different', 'alice')[1])


class ResolveRepository(unittest.TestCase):
    def setUp(self):
        self.asked = []
        self.world = {}
        def fake(path):
            self.asked.append(path)
            return self.world.get(path, (404, None))
        rm.gh_get = fake

    def test_an_entry_with_a_repo_id_is_resolved_by_id_never_by_name(self):
        entry = {'id': 'alice/Old', 'repo_url': 'https://github.com/alice/Old', 'repo_id': 111}
        self.world['/repositories/111'] = (200, {'full_name': 'alice2/Old'})   # alice was renamed to alice2
        self.world['/repos/alice/Old'] = (200, {'created_at': '2020-01-01T00:00:00Z'})  # a newcomer's repository
        self.assertEqual(rm.resolve_repository(entry), ('current', 'alice2'))
        self.assertEqual(self.asked, ['/repositories/111'])

    def test_the_account_reuse_attack_is_not_verified(self):
        """alice renamed to alice2; a newcomer took the login 'alice' and made a repo called Old."""
        entry = {'id': 'alice/Old', 'repo_url': 'https://github.com/alice/Old', 'repo_id': 111}
        self.world['/repositories/111'] = (200, {'full_name': 'alice2/Old'})
        state, owner = rm.resolve_repository(entry)
        self.assertEqual(rm.classify_requester('alice', state, owner)[0], 'needs-confirmation')
        self.assertEqual(rm.classify_requester('alice2', state, owner)[0], 'owner')

    def test_repo_id_states(self):
        entry = {'id': 'a/b', 'repo_url': 'https://github.com/a/b', 'repo_id': 5}
        self.assertEqual(rm.resolve_repository(entry), ('gone', None))
        self.world['/repositories/5'] = (500, None)
        self.assertEqual(rm.resolve_repository(entry), ('unknown', None))
        self.world['/repositories/5'] = (0, None)
        self.assertEqual(rm.resolve_repository(entry), ('unknown', None))

    def test_a_legacy_entry_is_resolved_by_name_and_a_newer_repository_is_a_stranger(self):
        entry = {'id': 'bob/Legacy', 'repo_url': 'https://github.com/bob/Legacy', 'approved_at': '2026-08-17T00:00:00Z'}
        self.world['/repos/bob/Legacy'] = (200, {'created_at': '2026-08-01T00:00:00Z'})
        self.assertEqual(rm.resolve_repository(entry), ('current', 'bob'))
        self.world['/repos/bob/Legacy'] = (200, {'created_at': '2026-09-30T00:00:00Z'})
        self.assertEqual(rm.resolve_repository(entry), ('different', None))
        del self.world['/repos/bob/Legacy']
        self.assertEqual(rm.resolve_repository(entry), ('gone', None))


class CommitMessage(unittest.TestCase):
    def test_reason_is_flattened_and_limited(self):
        self.assertEqual(rm.flatten_reason('a\n\nb\t c\x07d'), 'a b c d')
        self.assertEqual(len(rm.flatten_reason('x' * 500)), 200)
        self.assertEqual(rm.flatten_reason(None), '')

    def test_message_has_who_how_and_why(self):
        msg = rm.commit_message('o/r', 'gone\nfor good', 'bob', 'needs-confirmation')
        self.assertEqual(msg.splitlines()[0], 'chore: remove o/r from the registry')
        self.assertIn('Requested by @bob (needs-confirmation).', msg)
        self.assertIn('Reason: gone for good', msg)
        self.assertIn('Reason: none given', rm.commit_message('o/r', None, 'bob', 'owner'))

    def test_hostile_requester_or_verification_cannot_inject_lines(self):
        msg = rm.commit_message('o/r', 'x', 'bob\nSigned-off-by: evil', 'owner\ninjected')
        self.assertNotIn('Signed-off-by', msg)
        self.assertNotIn('injected', msg)
        self.assertIn('@? (unknown)', msg)


class ValidateCommand(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        os.makedirs(os.path.join(self.dir, 'removals'))
        self.index = os.path.join(self.dir, 'index.json')
        with open(self.index, 'w') as f:
            json.dump([{'id': 'alice/Plug', 'featured': True, 'repo_url': 'https://github.com/alice/Plug', 'approved_at': '2026-08-17T00:00:00Z'},
                       {'id': 'org/Thing', 'repo_url': 'https://github.com/org/Thing', 'approved_at': '2026-08-17T00:00:00Z'},
                       {'id': 'alice/Old', 'repo_url': 'https://github.com/alice/New', 'repo_id': 111, 'approved_at': '2026-08-17T00:00:00Z'}], f)
        self.files = os.path.join(self.dir, 'files.json')
        self.world = {'/repos/alice/Plug': (200, {'created_at': '2026-08-01T00:00:00Z'}),
                      '/repos/org/Thing': (200, {'created_at': '2026-08-01T00:00:00Z'})}
        rm.gh_get = lambda path: self.world.get(path, (404, None))

    def request(self, text, name='removals/x.yaml', status='added', extra=()):
        with open(os.path.join(self.dir, name), 'w') as f:
            f.write(text)
        files = [{'filename': name, 'status': status}, *extra]
        with open(self.files, 'w') as f:
            json.dump(files, f)

    def run_validate(self, author):
        return rm.validate(self.index, self.files, author, self.dir)

    def test_owner_request_is_verified(self):
        self.request('repo_url: https://github.com/alice/plug\nreason: bye\n')
        errors, notices, out = self.run_validate('alice')
        self.assertEqual(errors, [])
        self.assertEqual(out, {'entry_id': 'alice/Plug', 'verification': 'owner'})
        self.assertTrue(any('featured' in n for n in notices))

    def test_someone_else_is_a_notice_not_an_error(self):
        self.request('repo_url: https://github.com/org/Thing\n')
        errors, notices, out = self.run_validate('bob')
        self.assertEqual(errors, [])
        self.assertEqual(out['verification'], 'needs-confirmation')

    def test_a_deleted_repository_needs_confirmation_even_for_a_matching_login(self):
        del self.world['/repos/alice/Plug']
        self.request('repo_url: https://github.com/alice/Plug\n')
        errors, notices, out = self.run_validate('alice')
        self.assertEqual((errors, out['verification']), ([], 'needs-confirmation'))

    def test_the_new_name_of_a_renamed_repository_finds_the_old_entry(self):
        self.world['/repositories/111'] = (200, {'full_name': 'alice/New'})
        self.request('repo_url: https://github.com/alice/New\n')
        errors, notices, out = self.run_validate('alice')
        self.assertEqual((errors, out), ([], {'entry_id': 'alice/Old', 'verification': 'owner'}))
        self.assertTrue(any('now named alice/New' in n for n in notices), notices)

    def test_a_newcomer_with_the_old_login_is_not_verified(self):
        self.world['/repositories/111'] = (200, {'full_name': 'alice2/New'})   # alice became alice2
        self.request('repo_url: https://github.com/alice/Old\n')              # asked by whoever now has the login alice
        out = self.run_validate('alice')[2]
        self.assertEqual((out['entry_id'], out['verification']), ('alice/Old', 'needs-confirmation'))

    def test_errors(self):
        self.request('repo_url: https://github.com/alice/Unknown\n')
        self.assertTrue(any('not in the registry' in e for e in self.run_validate('alice')[0]))
        self.request('repo_url: nope\n')
        self.assertTrue(self.run_validate('alice')[0])
        self.request('repo_url: https://github.com/alice/Plug\n', extra=[{'filename': 'data/index.json', 'status': 'modified'}])
        self.assertTrue(any('exactly one file' in e for e in self.run_validate('alice')[0]))

    def test_a_symlink_is_never_followed(self):
        secret = os.path.join(self.dir, 'secret.txt')
        with open(secret, 'w') as f:
            f.write('repo_url: https://github.com/alice/Plug\n')
        link = os.path.join(self.dir, 'removals', 'x.yaml')
        try:
            os.symlink(secret, link)
        except (OSError, NotImplementedError):
            self.skipTest('symlinks are not available here')
        with open(self.files, 'w') as f:
            json.dump([{'filename': 'removals/x.yaml', 'status': 'added'}], f)
        errors = self.run_validate('alice')[0]
        self.assertTrue(any('regular file' in e for e in errors), errors)

    def test_a_missing_file_is_an_error(self):
        with open(self.files, 'w') as f:
            json.dump([{'filename': 'removals/gone.yaml', 'status': 'added'}], f)
        self.assertTrue(any('regular file' in e for e in self.run_validate('alice')[0]))

    def test_json_lines_file_list_is_accepted(self):
        self.request('repo_url: https://github.com/alice/Plug\n')
        with open(self.files, 'w') as f:
            f.write(json.dumps({'filename': 'removals/x.yaml', 'status': 'added'}) + '\n')
        self.assertEqual(self.run_validate('alice')[0], [])


class ApplyCommand(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        os.makedirs(os.path.join(self.dir, 'removals'))
        self.entries = [{'id': 'a/First', 'n': 1}, {'id': 'alice/Plug', 'featured': True, 'n': 2}, {'id': 'z/Last', 'n': 3}]
        self.index = os.path.join(self.dir, 'index.json')
        with open(self.index, 'w') as f:
            json.dump(self.entries, f, indent=2)
        self.files = os.path.join(self.dir, 'files.json')
        with open(self.files, 'w') as f:
            json.dump([{'filename': 'removals/x.yaml', 'status': 'added'}], f)
        self.request_path = os.path.join(self.dir, 'removals', 'x.yaml')
        self.message = os.path.join(self.dir, 'msg.txt')
        rm.gh_get = lambda path: (200, {'created_at': '2026-08-01T00:00:00Z'})

    def write_request(self, text):
        with open(self.request_path, 'w') as f:
            f.write(text)

    def apply(self, author='alice', merged=True):
        return rm.apply(self.index, self.files, author, self.dir, self.message, merged)

    def read_index(self):
        with open(self.index) as f:
            return json.load(f)

    def test_removes_only_that_entry_and_cleans_up(self):
        self.write_request('repo_url: https://github.com/alice/plug\nreason: gone\n')
        errors, notices, out = self.apply()
        self.assertEqual(errors, [])
        self.assertEqual(out, {'entry_id': 'alice/Plug', 'verification': 'owner', 'changed': 'true'})
        self.assertEqual(self.read_index(), [self.entries[0], self.entries[2]])
        self.assertFalse(os.path.exists(self.request_path))
        with open(self.index) as f:
            text = f.read()
        self.assertTrue(text.endswith(']\n'))
        self.assertIn('  {\n    "id": "a/First"', text)  # same 2-space layout the other workflows write
        with open(self.message) as f:
            msg = f.read()
        self.assertIn('chore: remove alice/Plug from the registry', msg)
        self.assertIn('Requested by @alice (owner).', msg)
        self.assertIn('Reason: gone', msg)

    def test_someone_else_is_recorded_as_needs_confirmation(self):
        self.write_request('repo_url: https://github.com/alice/Plug\n')
        out = self.apply(author='bob')[2]
        self.assertEqual(out['verification'], 'needs-confirmation')
        with open(self.message) as f:
            self.assertIn('Requested by @bob (needs-confirmation).', f.read())

    def test_running_it_again_is_harmless(self):
        self.write_request('repo_url: https://github.com/alice/Plug\n')
        self.apply()
        self.write_request('repo_url: https://github.com/alice/Plug\n')  # the file is still in the merged checkout
        before = self.read_index()
        errors, notices, out = self.apply()
        self.assertEqual((errors, out), ([], {'changed': 'false'}))
        self.assertEqual(self.read_index(), before)
        self.assertFalse(os.path.exists(self.request_path))

    def test_not_merged_changes_nothing(self):
        self.write_request('repo_url: https://github.com/alice/Plug\n')
        errors = self.apply(merged=False)[0]
        self.assertTrue(any('not merged' in e for e in errors))
        self.assertEqual(self.read_index(), self.entries)
        self.assertTrue(os.path.exists(self.request_path))

    def test_bad_pr_shape_or_request_changes_nothing(self):
        self.write_request('repo_url: nope\n')
        self.assertTrue(self.apply()[0])
        with open(self.files, 'w') as f:
            json.dump([{'filename': 'removals/x.yaml', 'status': 'added'}, {'filename': 'scripts/removal.py', 'status': 'modified'}], f)
        self.write_request('repo_url: https://github.com/alice/Plug\n')
        self.assertTrue(self.apply()[0])
        self.assertEqual(self.read_index(), self.entries)

    def test_a_reason_cannot_inject_commit_lines(self):
        self.write_request('repo_url: https://github.com/alice/Plug\nreason: "fine \u000aSigned-off-by: evil"\n')
        self.apply()
        with open(self.message) as f:
            msg = f.read()
        self.assertIn('Reason: fine Signed-off-by: evil', msg)  # flattened into the Reason line, not a line of its own
        self.assertEqual(len([l for l in msg.splitlines() if l.startswith('Signed-off-by')]), 0)


if __name__ == '__main__':
    unittest.main()
