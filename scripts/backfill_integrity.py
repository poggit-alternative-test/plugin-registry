#!/usr/bin/env python3
"""Backfill release-integrity fields for entries approved before Phase 9 (ARCHITECTURE section 5.4).

Two steps, so the job that talks to the network never needs write access:

  compute   read data/index.json, check each entry that lacks the new fields, write a patch file
            (and a human-readable report). Changes nothing in the index.
  apply     apply that patch to the CURRENT data/index.json (which may have changed meanwhile because a
            plugin was approved), entry by entry.

What is recorded for an entry (the release is the one that was approved, `entry["tag"]`):
  attested      valid SLSA attestation from the signer workflow on the file as it is today
  immutable     the release is a GitHub immutable release (API flag AND `gh release verify-asset`)
  asset_digest  sha256 of the .phar as it is today

Rules that must never be bent:
  * A badge is never raised. `build_tier` can only stay as it is or drop from "verified" to "unverified".
    Getting "verified" for an entry that is not already verified needs a new approval.
  * For a release that is NOT immutable, the recorded digest is just the file as it is today: nothing can
    prove it is the file that was reviewed. The report says so. Immutable releases are locked from the day
    they were published, so for them the digest is exactly what was approved.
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

SIGNER_WORKFLOW = 'axolotl-pm/pmmp-plugin-actions/.github/workflows/build-phar.yml'
PLUGIN_ID = re.compile(r'^[A-Za-z0-9][A-Za-z0-9-]*/[A-Za-z0-9_.-]+$')
DIGEST = re.compile(r'^sha256:[0-9a-f]{64}$')
PATCH_FIELDS = ('attested', 'immutable', 'asset_digest', 'attestation_checked_at', 'build_tier')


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
def needs_backfill(entry):
    return not entry.get('asset_digest') or entry.get('immutable') is None or entry.get('attested') is None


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


def check_entry(entry, now):
    """Returns (patch_dict_or_None, status_text)."""
    plugin_id = entry.get('id', '')
    if not PLUGIN_ID.match(plugin_id):
        return None, 'skipped: id is not a plain owner/repo'
    if entry.get('unavailable'):
        return None, 'skipped: currently unavailable (nothing to check)'
    if not entry.get('tag') or not entry.get('download_url'):
        return None, 'skipped: entry has no tag / download_url'
    owner, repo = plugin_id.split('/', 1)

    release = find_release(owner, repo, entry['tag'])
    if release is None:
        return None, f"skipped: approved release {entry['tag']} not found"
    asset = next((a for a in release.get('assets', [])
                  if a.get('browser_download_url') == entry['download_url']), None)
    if asset is None:
        return None, 'skipped: approved .phar asset not found in that release'

    with tempfile.TemporaryDirectory() as tmp:
        phar = os.path.join(tmp, 'plugin.phar')
        download(entry['download_url'], phar)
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

    patch = {'attested': attested, 'immutable': immutable, 'asset_digest': digest, 'attestation_checked_at': now}
    # Downgrade only: an entry that was "verified" but does not meet both conditions becomes "unverified".
    if entry.get('build_tier') == 'verified' and not (attested and immutable):
        patch['build_tier'] = 'unverified'
    note = '' if immutable else ' (release is mutable: digest is the file as it is today, not provably the reviewed one)'
    tier = patch.get('build_tier', entry.get('build_tier'))
    return patch, f'attested={attested} immutable={immutable} tier={tier}{note}'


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
            rows.append((pid, 'already has integrity data'))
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
        # The entry must still be the one that was checked, and must still lack the data.
        if entry.get('tag') != item['tag'] or entry.get('download_url') != item['download_url'] or entry.get('asset_digest'):
            print(f"{entry['id']}: skipped, entry changed since it was checked")
            continue
        for key, value in item['fields'].items():
            if key not in PATCH_FIELDS:
                continue
            if key == 'build_tier' and not (entry.get('build_tier') == 'verified' and value == 'unverified'):
                continue  # never raise a badge, never touch a tier that is not being downgraded
            entry[key] = value
        applied += 1
        print(f"{entry['id']}: updated")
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
