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


class Requester(unittest.TestCase):
    def test_owner_is_verified_even_if_the_repo_is_gone(self):
        self.assertEqual(rm.classify_requester('Alice', 'alice', 'exists')[0], 'owner')
        v, msg = rm.classify_requester('alice', 'Alice', 'missing')
        self.assertEqual(v, 'owner')
        self.assertIn('no longer exists', msg)

    def test_everyone_else_needs_confirmation_never_an_error(self):
        for state in ('exists', 'missing', 'unknown'):
            v, msg = rm.classify_requester('bob', 'alice', state)
            self.assertEqual(v, 'needs-confirmation')
            self.assertIn('approved', msg)
        self.assertEqual(rm.classify_requester('', 'alice', 'exists')[0], 'needs-confirmation')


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
            json.dump([{'id': 'alice/Plug', 'featured': True}, {'id': 'org/Thing'}], f)
        self.files = os.path.join(self.dir, 'files.json')
        self.state = 'exists'
        rm.gh_status = lambda path: {'exists': 200, 'missing': 404, 'unknown': 500}[self.state]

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

    def test_deleted_repo_former_owner(self):
        self.state = 'missing'
        self.request('repo_url: https://github.com/alice/Plug\n')
        self.assertEqual(self.run_validate('alice')[2]['verification'], 'owner')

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
        rm.gh_status = lambda path: 200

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
