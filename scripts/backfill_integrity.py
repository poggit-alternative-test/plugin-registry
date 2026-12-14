#!/usr/bin/env python3
"""Backfill what entries approved before Phase 9 and Phase 12 are missing (ARCHITECTURE sections 5.4 and 5.7).

Two steps, so the job that talks to the network never needs write access:

  compute   read data/index.json, check each entry that lacks something, write a patch file
            (and a human-readable report). Changes nothing in the index.
  apply     apply that patch to the CURRENT data/index.json (which may have changed meanwhile because a
            plugin was approved), field by field.

What is recorded for an entry (the release is the one that was approved, `entry["tag"]`):
  repo_id       GitHub's numeric repository id, which survives renames and transfers (section 5.7)
  attested      valid SLSA attestation from the signer workflow on the file as it is today
  immutable     the release is a GitHub immutable release (API flag AND `gh release verify-asset`)
  asset_digest  sha256 of the .phar as it is today

Rules that must never be bent:
  * A badge is never raised. `build_tier` (verified > attested > unverified) can only stay as it is or go down:
    a stored "verified" without both conditions becomes "attested", or "unverified" if the attestation no longer
    verifies. A higher badge for an entry needs a new approval.
  * For a release that is NOT immutable, the recorded digest is just the file as it is today: nothing can
    prove it is the file that was reviewed. The report says so. Immutable releases are locked from the day
    they were published, so for them the digest is exactly what was approved.
  * If the repository now at the entry's name was CREATED AFTER the entry was approved, it cannot be the
    approved repository (someone took the name, or it was deleted and re-created). Nothing at all is recorded
    for that entry: recording its id or its file would bless the wrong repository. It is reported instead.
  * A value an entry already has is never overwritten, and only the fields that are missing are written.
  * Nothing from the index is passed to a shell; every command is a list of arguments.
"""
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request

import identity as ident

SIGNER_WORKFLOW = 'axolotl-pm/pmmp-plugin-actions/.github/workflows/build-phar.yml'
PLUGIN_ID = re.compile(r'^[A-Za-z0-9][A-Za-z0-9-]*/[A-Za-z0-9_.-]+$')
DIGEST = re.compile(r'^sha256:[0-9a-f]{64}$')
PATCH_FIELDS = ('repo_id', 'attested', 'immutable', 'asset_digest', 'attestation_checked_at', 'build_tier')
INTEGRITY_FIELDS = ('attested', 'immutable', 'asset_digest')
TIER_RANK = {'unverified': 0, 'attested': 1, 'verified': 2}


def tier_for(attested, immutable):
    """The badge the two facts earn (ARCHITECTURE section 5.4)."""
    return 'verified' if attested and immutable else 'attested' if attested else 'unverified'


# ── thin wrappers (replaced in tests) ────────────────────────────────────────
def gh_api(path):
    req = urllib.request.Request(f'https://api.github.com{path}', headers={
        'Accept': 'application/vnd.github+json',
        'Authorization': f"Bearer {os.environ.get('GH_TOKEN', '')}",
        'X-GitHub-Api-Version': '2022-11-28',
    })
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read())


def download(url, path):
    urllib.request.urlretrieve(url, path)


def run(cmd):
    return subprocess.run(cmd, capture_output=True, text=True, timeout=180, env=os.environ.copy())


# ── helpers ──────────────────────────────────────────────────────────────────
def needs_integrity(entry):
    return not entry.get('asset_digest') or entry.get('immutable') is None or entry.get('attested') is None


def needs_repo_id(entry):
    return entry.get('repo_id') is None


def needs_backfill(entry):
    return needs_integrity(entry) or needs_repo_id(entry)


def find_release(owner, repo, tag):
    releases = gh_api(f'/repos/{owner}/{repo}/releases?per_page=100')
    for rel in releases:
        if rel.get('tag_name') == tag:
            return rel
    if len(releases) >= 100:  # the approved tag may be older than the newest 100 releases
        return gh_api(f'/repos/{owner}/{repo}/releases/tags/{urllib.parse.quote(tag, safe="")}')
    return None


def source_digest(owner, repo, release):
    """The commit the release was built from (the attestation is checked against it when known)."""
    target = release.get('target_commitish') or ''
    if re.fullmatch(r'[0-9a-f]{40}', target):
        return target
    try:
        ref = gh_api(f'/repos/{owner}/{repo}/git/ref/tags/{urllib.parse.quote(release["tag_name"], safe="")}')
        obj = ref.get('object', {})
        if obj.get('type') == 'tag':  # annotated tag: one more hop to the commit
            obj = gh_api(f'/repos/{owner}/{repo}/git/tags/{obj["sha"]}').get('object', {})
        sha = obj.get('sha', '')
        return sha if re.fullmatch(r'[0-9a-f]{40}', sha) else ''
    except Exception:
        return ''


def check_integrity(entry, owner, repo, now):
    """The Phase 9 part. Returns (fields_or_None, status_text)."""
    release = find_release(owner, repo, entry['tag'])
    if release is None:
        return None, f"skipped: approved release {entry['tag']} not found"
    approved_file = urllib.parse.unquote(urllib.parse.urlparse(entry['download_url']).path.rsplit('/', 1)[-1])
    asset = next((a for a in release.get('assets', []) if a.get('browser_download_url') == entry['download_url']), None) \
        or next((a for a in release.get('assets', []) if a.get('name') == approved_file), None)
    if asset is None:
        return None, 'skipped: approved .phar asset not found in that release'

    with tempfile.TemporaryDirectory() as tmp:
        phar = os.path.join(tmp, 'plugin.phar')
        download(asset.get('browser_download_url') or entry['download_url'], phar)
        with open(phar, 'rb') as f:
            digest = 'sha256:' + hashlib.sha256(f.read()).hexdigest()

        api_digest = asset.get('digest')
        if isinstance(api_digest, str) and DIGEST.match(api_digest) and api_digest != digest:
            return None, f'NOT RECORDED: downloaded file ({digest[:19]}...) differs from the digest GitHub reports'

        cmd = ['gh', 'attestation', 'verify', phar, '--repo', f'{owner}/{repo}', '--signer-workflow', SIGNER_WORKFLOW]
        src = source_digest(owner, repo, release)
        if src:
            cmd += ['--source-digest', src]
        attested = run(cmd).returncode == 0

        immutable = False
        if release.get('immutable') is True:
            immutable = run(['gh', 'release', 'verify-asset', '--repo', f'{owner}/{repo}', '--', entry['tag'], phar]).returncode == 0

    fields = {'attested': attested, 'immutable': immutable, 'asset_digest': digest, 'attestation_checked_at': now}
    # Downgrade only: the stored tier drops to what the facts earn, and is never raised.
    earned = tier_for(attested, immutable)
    if TIER_RANK.get(earned, 0) < TIER_RANK.get(entry.get('build_tier'), 0):
        fields['build_tier'] = earned
    note = '' if immutable else ' (release is mutable: digest is the file as it is today, not provably the reviewed one)'
    tier = fields.get('build_tier', entry.get('build_tier'))
    return fields, f'attested={attested} immutable={immutable} tier={tier}{note}'


def check_entry(entry, now):
    """Returns (patch_dict_or_None, status_text). The patch only has the fields that are missing."""
    plugin_id = entry.get('id', '')
    if not PLUGIN_ID.match(plugin_id):
        return None, 'skipped: id is not a plain owner/repo'
    if entry.get('unavailable'):
        return None, 'skipped: currently unavailable (nothing to check)'
    if not entry.get('tag') or not entry.get('download_url'):
        return None, 'skipped: entry has no tag / download_url'
    name = ident.current_name(entry)
    if not PLUGIN_ID.match(name):
        return None, 'skipped: repo_url is not a plain owner/repo'
    owner, repo = name.split('/', 1)

    # Who is at this name today? Its id is what we would record, and its creation date is the safety check.
    info = gh_api(f'/repos/{owner}/{repo}')
    repo_id = info.get('id')
    if not isinstance(repo_id, int):
        return None, 'skipped: GitHub did not return a repository id'
    created, approved = str(info.get('created_at') or ''), str(entry.get('approved_at') or '')
    if created and approved and created > approved:
        return None, (f'NOT RECORDED: {name} was created on GitHub ({created}) after this entry was approved ({approved}), '
                      'so it is not the approved repository. A maintainer has to look at it (a removal request)')

    patch, parts = {}, []
    if needs_repo_id(entry):
        patch['repo_id'] = repo_id
        parts.append(f'repo_id={repo_id}')
    if needs_integrity(entry):
        fields, text = check_integrity(entry, owner, repo, now)
        if fields is None:
            # The integrity part failed, but the repository id is still worth recording if the guard passed.
            return (patch or None), ((', '.join(parts) + '; ') if parts else '') + text
        patch.update(fields)
        parts.append(text)
    return patch, ', '.join(parts)


# ── commands ─────────────────────────────────────────────────────────────────
def cmd_compute(index_path, patch_path, report_path, only=''):
    with open(index_path, encoding='utf-8') as f:
        index = json.load(f)
    now = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())
    patches, rows = {}, []
    for entry in index:
        pid = entry.get('id', '?')
        if only and pid != only:
            continue
        if not needs_backfill(entry):
            rows.append((pid, 'already has everything'))
            continue
        try:
            patch, status = check_entry(entry, now)
        except Exception as exc:  # one broken plugin must not stop the rest
            patch, status = None, f'skipped: error {type(exc).__name__}: {exc}'
        if patch:
            patches[pid] = {'tag': entry.get('tag'), 'download_url': entry.get('download_url'), 'fields': patch}
        rows.append((pid, status))
        print(f'{pid}: {status}')
    with open(patch_path, 'w', encoding='utf-8') as f:
        json.dump(patches, f, indent=2)
    with open(report_path, 'w', encoding='utf-8') as f:
        f.write('| Plugin | Result |\n|---|---|\n')
        for pid, status in rows:
            f.write(f'| `{pid}` | {status.replace("|", "/")} |\n')
        f.write(f'\n{len(patches)} of {len(rows)} entries would be updated.\n')
    print(f'{len(patches)} entries to update')
    return patches


def cmd_apply(index_path, patch_path):
    with open(index_path, encoding='utf-8') as f:
        index = json.load(f)
    with open(patch_path, encoding='utf-8') as f:
        patches = json.load(f)
    applied = 0
    for entry in index:
        item = patches.get(entry.get('id'))
        if not item:
            continue
        # The entry must still be the one that was checked.
        if entry.get('tag') != item['tag'] or entry.get('download_url') != item['download_url']:
            print(f"{entry['id']}: skipped, entry changed since it was checked")
            continue
        fields = item['fields']
        touched = False
        had_digest = bool(entry.get('asset_digest'))  # read BEFORE the loop: the loop may write it
        for key, value in fields.items():
            if key not in PATCH_FIELDS:
                continue
            if key == 'build_tier':
                if TIER_RANK.get(value, 99) >= TIER_RANK.get(entry.get('build_tier'), 0):
                    continue  # never raise a badge, and an unknown value is never written
            elif key == 'attestation_checked_at':
                if not any(k in fields for k in INTEGRITY_FIELDS) or had_digest:
                    continue  # only together with a fresh integrity check, never over an existing one
            elif entry.get(key) is not None:
                continue  # an existing value is never overwritten
            entry[key] = value
            touched = True
        if touched:
            applied += 1
            print(f"{entry['id']}: updated")
        else:
            print(f"{entry['id']}: nothing to add")
    with open(index_path, 'w', encoding='utf-8') as f:
        json.dump(index, f, indent=2)
        f.write('\n')
    print(f'{applied} entries updated')
    return applied


if __name__ == '__main__':
    mode = sys.argv[1] if len(sys.argv) > 1 else ''
    if mode == 'compute':
        cmd_compute(sys.argv[2], sys.argv[3], sys.argv[4], os.environ.get('ONLY', '').strip())
    elif mode == 'apply':
        cmd_apply(sys.argv[2], sys.argv[3])
    else:
        sys.exit('usage: backfill_integrity.py compute INDEX PATCH REPORT | apply INDEX PATCH')
