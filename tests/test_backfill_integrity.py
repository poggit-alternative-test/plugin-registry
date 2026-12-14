import hashlib
import json
import os
import sys
import tempfile
import types
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'scripts'))  # the code under test lives in scripts/

import backfill_integrity as bf  # noqa: E402

PHAR = b'phar-bytes'
SHA = 'sha256:' + hashlib.sha256(PHAR).hexdigest()
NOW = '2026-12-15T00:00:00Z'


def entry(i, **kw):
    e = {'id': f'o/{i}', 'name': i, 'tag': 'v1', 'build_tier': 'verified', 'unavailable': False,
         'repo_url': f'https://github.com/o/{i}', 'approved_at': '2026-08-17T00:00:00Z',
         'download_url': f'https://github.com/o/{i}/releases/download/v1/P.phar'}
    e.update(kw)
    return e


class Fakes:
    """GitHub, the downloader and `gh`, all recorded so tests can see what was (not) asked."""

    def __init__(self):
        self.repos = {}      # 'owner/repo' -> repository info
        self.releases = {}   # 'owner/repo' -> list of releases
        self.calls = []
        self.attested = True
        self.verify_asset = True
        self.fail_download = False

    def api(self, path):
        self.calls.append(path)
        name = path.split('/repos/')[1].split('/releases')[0].split('/git/')[0]
        if '/releases' in path:
            return self.releases[name]
        return self.repos[name]

    def download(self, url, dest):
        self.calls.append('download')
        if self.fail_download:
            raise OSError('network down')
        with open(dest, 'wb') as f:
            f.write(PHAR)

    def run(self, cmd):
        self.calls.append(' '.join(cmd[:3]))
        ok = self.attested if cmd[:3] == ['gh', 'attestation', 'verify'] else self.verify_asset
        return types.SimpleNamespace(returncode=0 if ok else 1, stderr='')


def release(i, immutable=True, digest=SHA):
    asset = {'name': 'P.phar', 'browser_download_url': f'https://github.com/o/{i}/releases/download/v1/P.phar'}
    if digest:
        asset['digest'] = digest
    return {'tag_name': 'v1', 'immutable': immutable, 'target_commitish': 'a' * 40, 'assets': [asset]}


class Compute(unittest.TestCase):
    def setUp(self):
        self.f = Fakes()
        bf.gh_api, bf.download, bf.run = self.f.api, self.f.download, self.f.run

    def world(self, i, repo_id=111, created='2026-08-01T00:00:00Z', **rel):
        self.f.repos[f'o/{i}'] = {'id': repo_id, 'created_at': created}
        self.f.releases[f'o/{i}'] = [release(i, **rel)]

    def test_an_old_entry_gets_everything(self):
        self.world('a')
        patch, status = bf.check_entry(entry('a'), NOW)
        self.assertEqual(patch['repo_id'], 111)
        self.assertEqual((patch['attested'], patch['immutable'], patch['asset_digest']), (True, True, SHA))
        self.assertNotIn('build_tier', patch)  # verified + both conditions: stays as it is
        self.assertIn('repo_id=111', status)

    def test_only_what_is_missing_is_fetched(self):
        self.world('b')
        patch, _ = bf.check_entry(entry('b', asset_digest=SHA, immutable=True, attested=True), NOW)  # integrity is there
        self.assertEqual(patch, {'repo_id': 111})
        self.assertNotIn('download', self.f.calls)
        self.f.calls.clear()
        patch, _ = bf.check_entry(entry('b', repo_id=111), NOW)  # the id is there
        self.assertNotIn('repo_id', patch)
        self.assertIn('download', self.f.calls)

    def test_a_repository_created_after_approval_records_nothing(self):
        self.world('c', created='2026-09-30T00:00:00Z')
        patch, status = bf.check_entry(entry('c'), NOW)
        self.assertIsNone(patch)
        self.assertIn('NOT RECORDED', status)
        self.assertIn('after this entry was approved', status)
        self.assertNotIn('download', self.f.calls)  # nothing was even downloaded

    def test_a_renamed_entry_is_looked_up_by_its_repo_url_not_its_id(self):
        self.f.repos['o/new'] = {'id': 5, 'created_at': '2026-08-01T00:00:00Z'}
        self.f.releases['o/new'] = [release('new')]
        e = entry('old', repo_url='https://github.com/o/new', download_url='https://github.com/o/new/releases/download/v1/P.phar')
        patch, _ = bf.check_entry(e, NOW)
        self.assertEqual(patch['repo_id'], 5)
        self.assertFalse(any('/repos/o/old' in c for c in self.f.calls))

    def test_tier_for_the_three_combinations(self):
        self.assertEqual(bf.tier_for(True, True), 'verified')
        self.assertEqual(bf.tier_for(True, False), 'attested')
        self.assertEqual(bf.tier_for(False, True), 'unverified')  # immutable alone proves nothing about the source
        self.assertEqual(bf.tier_for(False, False), 'unverified')

    def test_verified_but_mutable_drops_to_attested(self):
        self.world('d', immutable=False)
        patch, status = bf.check_entry(entry('d'), NOW)
        self.assertEqual((patch['attested'], patch['immutable'], patch['build_tier']), (True, False, 'attested'))
        self.assertIn('mutable', status)

    def test_verified_whose_attestation_no_longer_verifies_drops_to_unverified(self):
        self.world('e1')
        self.f.attested = False
        patch, _ = bf.check_entry(entry('e1'), NOW)
        self.assertEqual((patch['attested'], patch['build_tier']), (False, 'unverified'))

    def test_a_tier_is_never_raised(self):
        self.world('e')
        patch, _ = bf.check_entry(entry('e', build_tier='unverified'), NOW)
        self.assertNotIn('build_tier', patch)  # attested + immutable, but an unverified entry is never raised
        patch, _ = bf.check_entry(entry('e', build_tier='attested'), NOW)
        self.assertNotIn('build_tier', patch)  # both conditions hold, but attested -> verified needs a new approval
        self.world('e2', immutable=False)
        patch, _ = bf.check_entry(entry('e2', build_tier='attested'), NOW)
        self.assertNotIn('build_tier', patch)  # already as low as its facts allow

    def test_a_digest_that_differs_from_the_api_is_not_recorded_but_the_repo_id_still_is(self):
        self.world('f', digest='sha256:' + '0' * 64)
        patch, status = bf.check_entry(entry('f'), NOW)
        self.assertEqual(patch, {'repo_id': 111})
        self.assertIn('NOT RECORDED', status)

    def test_release_not_found_still_records_the_repo_id(self):
        self.f.repos['o/g'] = {'id': 7, 'created_at': '2026-08-01T00:00:00Z'}
        self.f.releases['o/g'] = []
        patch, status = bf.check_entry(entry('g'), NOW)
        self.assertEqual(patch, {'repo_id': 7})
        self.assertIn('not found', status)

    def test_skips(self):
        self.assertIsNone(bf.check_entry(entry('h', unavailable=True), NOW)[0])
        self.assertIsNone(bf.check_entry({**entry('i'), 'id': '--evil/x'}, NOW)[0])
        self.assertIsNone(bf.check_entry(entry('j', repo_url='https://github.com/only-one-segment'), NOW)[0])
        self.f.repos['o/k'] = {'created_at': '2026-08-01T00:00:00Z'}  # no id at all
        self.assertIn('repository id', bf.check_entry(entry('k'), NOW)[1])

    def test_compute_writes_a_patch_and_a_report_and_leaves_the_index_alone(self):
        self.world('l')
        d = tempfile.mkdtemp()
        index = [entry('l'), entry('m', repo_id=1, asset_digest=SHA, immutable=True, attested=True)]
        paths = [os.path.join(d, n) for n in ('index.json', 'patch.json', 'report.md')]
        with open(paths[0], 'w') as f:
            json.dump(index, f)
        before = open(paths[0], 'rb').read()
        patches = bf.cmd_compute(*paths)
        self.assertEqual(list(patches), ['o/l'])
        self.assertEqual(open(paths[0], 'rb').read(), before)
        self.assertIn('already has everything', open(paths[2], encoding='utf-8').read())


class Apply(unittest.TestCase):
    def apply(self, entries, patches):
        d = tempfile.mkdtemp()
        ip, pp = os.path.join(d, 'index.json'), os.path.join(d, 'patch.json')
        with open(ip, 'w') as f:
            json.dump(entries, f)
        with open(pp, 'w') as f:
            json.dump(patches, f)
        n = bf.cmd_apply(ip, pp)
        with open(ip) as f:
            return n, {e['id']: e for e in json.load(f)}

    def patch(self, e, **fields):
        return {'tag': e['tag'], 'download_url': e['download_url'], 'fields': fields}

    def test_full_patch_writes_every_field_including_the_check_time(self):
        e = entry('a')
        n, out = self.apply([e], {'o/a': self.patch(e, repo_id=3, attested=True, immutable=True, asset_digest=SHA, attestation_checked_at=NOW)})
        self.assertEqual(n, 1)
        self.assertEqual((out['o/a']['repo_id'], out['o/a']['asset_digest'], out['o/a']['attestation_checked_at']), (3, SHA, NOW))

    def test_existing_values_are_never_overwritten(self):
        e = entry('b', repo_id=1, attested=True, immutable=True, asset_digest=SHA, attestation_checked_at='2026-01-01T00:00:00Z')
        n, out = self.apply([e], {'o/b': self.patch(e, repo_id=99, attested=False, immutable=False, asset_digest='sha256:' + '9' * 64,
                                                    attestation_checked_at=NOW)})
        self.assertEqual(n, 0)
        self.assertEqual((out['o/b']['repo_id'], out['o/b']['attested'], out['o/b']['attestation_checked_at']), (1, True, '2026-01-01T00:00:00Z'))

    def test_a_partial_patch_adds_only_the_repo_id(self):
        e = entry('c', asset_digest=SHA, attested=True, immutable=True, attestation_checked_at='2026-01-01T00:00:00Z')
        n, out = self.apply([e], {'o/c': self.patch(e, repo_id=4)})
        self.assertEqual((n, out['o/c']['repo_id'], out['o/c']['attestation_checked_at']), (1, 4, '2026-01-01T00:00:00Z'))

    def test_build_tier_only_ever_drops(self):
        verified, attested, unverified = entry('d'), entry('e', build_tier='attested'), entry('u', build_tier='unverified')
        facts = dict(attested=True, immutable=True, asset_digest=SHA, attestation_checked_at=NOW)
        n, out = self.apply([verified, attested, unverified], {
            'o/d': self.patch(verified, build_tier='attested', **facts),         # verified -> attested: applied
            'o/e': self.patch(attested, build_tier='verified', **facts),         # attested -> verified: refused
            'o/u': self.patch(unverified, build_tier='attested', **facts)})      # unverified -> attested: refused
        self.assertEqual(out['o/d']['build_tier'], 'attested')
        self.assertEqual(out['o/e']['build_tier'], 'attested')
        self.assertEqual(out['o/u']['build_tier'], 'unverified')

    def test_an_unknown_tier_in_a_patch_is_never_written(self):
        e = entry('t')
        n, out = self.apply([e], {'o/t': self.patch(e, build_tier='platinum', attested=True, immutable=False, asset_digest=SHA)})
        self.assertEqual(out['o/t']['build_tier'], 'verified')

    def test_an_entry_that_changed_meanwhile_is_skipped_and_new_entries_survive(self):
        e = entry('f')
        changed = dict(e, tag='v2')
        newcomer = entry('g')
        n, out = self.apply([changed, newcomer], {'o/f': self.patch(e, repo_id=5)})
        self.assertEqual(n, 0)
        self.assertNotIn('repo_id', out['o/f'])
        self.assertIn('o/g', out)

    def test_unknown_fields_in_a_patch_are_ignored(self):
        e = entry('h')
        n, out = self.apply([e], {'o/h': self.patch(e, repo_id=6, evil='x', featured=True)})
        self.assertNotIn('evil', out['o/h'])
        self.assertNotIn('featured', out['o/h'])


if __name__ == '__main__':
    unittest.main()
