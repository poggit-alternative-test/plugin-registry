#!/usr/bin/env python3
"""Removing a plugin from the registry (ARCHITECTURE section 5.6).

A removal request is a file `removals/<anything>.yaml` in a pull request:

    repo_url: https://github.com/owner/repo   # required
    reason: No longer maintained              # optional, one line, at most 200 characters

This module is the shared logic of `validate-removal` and `approve-removal`. Everything that decides something
is a plain function, so it is unit tested without a network (see tests/test_removal.py).

What can and cannot be proven
  GitHub does not show a workflow the collaborators of somebody else's repository (HTTP 403 "Must have push
  access"), so "the requester has push access" is NOT checked. The one thing that can be proven is that the
  PR author's login equals the owner part of repo_url. That is classified "owner"; everything else is
  "needs-confirmation": not an error, but the maintainer's `approved` label is then the confirmation.

Trust: callers must run this file from the BASE branch (not from a pull request) and pass the base branch's
data/index.json. The request file is untrusted input: it is parsed with yaml.safe_load, checked against strict
patterns, and nothing from it is ever put into a shell command.

CLI
  removal.py validate --index INDEX --files PR_FILES --author LOGIN [--root DIR]
      checks the PR; prints "error:" / "notice:" lines; exit 1 if there is an error.
      PR_FILES is the PR's file list from the API (a JSON array, or one JSON object per line).
      Also appends `entry_id=` and `verification=` to $GITHUB_OUTPUT and a short summary to $GITHUB_STEP_SUMMARY.
  removal.py apply --index INDEX --files PR_FILES --author LOGIN --merged true --message-file PATH [--root DIR]
      after the merge: runs the same checks again, removes the entry from INDEX, deletes the request file and
      writes the commit message to PATH. If the entry is already gone it changes nothing and exits 0
      (`changed=false` in $GITHUB_OUTPUT), so a repeated run is harmless.
"""
import argparse
import json
import os
import re
import sys
import urllib.error
import urllib.request

REPO_URL = re.compile(r'^https://github\.com/([A-Za-z0-9][A-Za-z0-9-]*)/([A-Za-z0-9_.-]+)/?$')
LOGIN = re.compile(r'^[A-Za-z0-9][A-Za-z0-9-]*$')
REASON_MAX = 200
ALLOWED_KEYS = {'repo_url', 'reason'}
REQUEST_FILE = re.compile(r'^removals/[A-Za-z0-9_.-]+\.ya?ml$')


# ── parsing ──────────────────────────────────────────────────────────────────
def parse_request(text):
    """Returns (request, errors). request is None when there are errors."""
    import yaml
    errors = []
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        return None, [f'the request file is not valid YAML: {str(exc).splitlines()[0] if str(exc) else exc}']
    if not isinstance(data, dict):
        return None, ['the request file must contain "repo_url:" (and optionally "reason:")']

    unknown = sorted(str(k) for k in data if k not in ALLOWED_KEYS)
    if unknown:
        errors.append(f'unknown field(s): {", ".join(unknown)}. Only repo_url and reason are allowed')

    url = data.get('repo_url')
    owner = repo = None
    if not isinstance(url, str) or not url.strip():
        errors.append('repo_url is required, for example https://github.com/owner/repo')
    else:
        m = REPO_URL.match(url.strip())
        if not m or m.group(2) in ('.', '..'):
            errors.append('repo_url must look like https://github.com/owner/repo')
        else:
            owner, repo = m.group(1), m.group(2)

    reason = data.get('reason')
    if reason is not None:
        if not isinstance(reason, str):
            errors.append('reason must be plain text')
            reason = None
        else:
            reason = reason.strip()
            if '\n' in reason or '\r' in reason:
                errors.append('reason must be a single line')
            if len(reason) > REASON_MAX:
                errors.append(f'reason can have at most {REASON_MAX} characters (found {len(reason)})')
            if any(ord(c) < 32 for c in reason if c not in '\r\n'):
                errors.append('reason cannot contain control characters')
            reason = reason or None

    if errors:
        return None, errors
    return {'repo_url': url.strip(), 'owner': owner, 'repo': repo, 'id': f'{owner}/{repo}', 'reason': reason}, []


def check_pr_files(files):
    """The PR must contain exactly one new file, removals/<name>.yaml, and nothing else.

    files: list of {"filename": ..., "status": ...} as returned by the pull request files API.
    Returns (path_or_None, errors).
    """
    names = [str(f.get('filename', '')) for f in files]
    if len(files) != 1:
        shown = ', '.join(names[:5]) + (' ...' if len(names) > 5 else '')
        return None, [f'a removal PR must contain exactly one file, removals/<name>.yaml, and nothing else (found {len(files)}: {shown or "none"})']
    path, status = names[0], files[0].get('status')
    if not REQUEST_FILE.match(path):
        return None, [f'"{path}" is not a removal request. The file must be removals/<name>.yaml (or .yml), directly in removals/']
    if path.lower() in ('removals/readme.md',) or status != 'added':
        return None, [f'the request file must be added by this PR (status is "{status}")']
    return path, []


# ── the index ────────────────────────────────────────────────────────────────
def find_entry(index, plugin_id):
    """GitHub names are case-insensitive, so the id is matched ignoring case."""
    wanted = plugin_id.lower()
    for entry in index:
        if str(entry.get('id', '')).lower() == wanted:
            return entry
    return None


# ── who is asking ────────────────────────────────────────────────────────────
def classify_requester(author, owner, repo_state):
    """Returns (verification, message). verification is 'owner' or 'needs-confirmation'.

    repo_state: 'exists', 'missing' or 'unknown' (what a lookup of the plugin repository returned).
    """
    if author and author.lower() == owner.lower():
        if repo_state == 'missing':
            return 'owner', f'@{author} is the owner of {owner}, and the repository no longer exists'
        return 'owner', f'@{author} owns this repository'
    return 'needs-confirmation', (
        f'@{author or "?"} is not the owner "{owner}". GitHub does not let this workflow check collaborators or '
        'organization membership, so a maintainer must confirm the requester controls the plugin (or is acting as '
        'a maintainer) before adding the "approved" label'
    )


def flatten_reason(reason, limit=REASON_MAX):
    """One safe line for a commit message."""
    text = ' '.join(''.join(c if ord(c) >= 32 else ' ' for c in (reason or '')).split())
    return text[:limit]


def commit_message(entry_id, reason, requester, verification):
    who = requester if LOGIN.match(requester or '') else '?'
    how = verification if verification in ('owner', 'needs-confirmation') else 'unknown'
    return (
        f'chore: remove {entry_id} from the registry\n\n'
        f'Requested by @{who} ({how}).\n'
        f'Reason: {flatten_reason(reason) or "none given"}\n'
    )


# ── GitHub (replaced in tests) ───────────────────────────────────────────────
def gh_status(path):
    """HTTP status of GET https://api.github.com{path} (404 = missing, anything unexpected = 0)."""
    req = urllib.request.Request(f'https://api.github.com{path}', headers={
        'Accept': 'application/vnd.github+json',
        'Authorization': f"Bearer {os.environ.get('GH_TOKEN', '')}",
        'X-GitHub-Api-Version': '2022-11-28',
    })
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return resp.status
    except urllib.error.HTTPError as exc:
        return exc.code
    except Exception:
        return 0


def repo_state(owner, repo):
    status = gh_status(f'/repos/{owner}/{repo}')
    return 'exists' if status == 200 else 'missing' if status == 404 else 'unknown'


# ── the validate command ─────────────────────────────────────────────────────
def load_files(path):
    with open(path, encoding='utf-8') as f:
        raw = f.read().strip()
    if not raw:
        return []
    if raw.startswith('['):
        return json.loads(raw)
    return [json.loads(line) for line in raw.splitlines() if line.strip()]


def load_request(files_path, root):
    """The PR's single request file, read and parsed. Returns (path, request, errors)."""
    path, errs = check_pr_files(load_files(files_path))
    if errs:
        return None, None, errs
    full = os.path.join(root, path)
    # A PR can contain a symlink under this name. Never follow it: its target (a file on the runner) would be
    # read and parts of it could end up in an error message in the log.
    if os.path.islink(full) or not os.path.isfile(full):
        return path, None, [f'{path} must be a regular file, not a link']
    try:
        with open(full, encoding='utf-8') as f:
            request, errs = parse_request(f.read())
    except OSError as exc:
        return path, None, [f'cannot read {path}: {exc}']
    if errs:
        return path, None, [f'{path}: {e}' for e in errs]
    return path, request, []


def validate(index_path, files_path, author, root='.'):
    """Returns (errors, notices, outputs)."""
    errors, notices, outputs = [], [], {}
    path, request, errs = load_request(files_path, root)
    if errs:
        return errs, notices, outputs

    with open(index_path, encoding='utf-8') as f:
        index = json.load(f)
    entry = find_entry(index, request['id'])
    if entry is None:
        return [f'{path}: "{request["id"]}" is not in the registry, so there is nothing to remove'], notices, outputs

    state = repo_state(request['owner'], request['repo'])
    verification, message = classify_requester(author, request['owner'], state)
    outputs = {'entry_id': entry['id'], 'verification': verification}
    notices.append(f'Removing "{entry["id"]}"' + (f': {flatten_reason(request["reason"])}' if request['reason'] else ''))
    notices.append(f'Requester: {message}')
    if entry.get('featured'):
        notices.append('This plugin is featured; removing it frees its featured slot')
    return errors, notices, outputs


def apply(index_path, files_path, author, root, message_path, merged):
    """After the merge. Returns (errors, notices, outputs); outputs['changed'] is 'true' or 'false'."""
    if not merged:
        return ['the pull request is not merged, so nothing is removed'], [], {}
    path, request, errs = load_request(files_path, root)
    if errs:
        return errs, [], {}

    with open(index_path, encoding='utf-8') as f:
        index = json.load(f)
    entry = find_entry(index, request['id'])
    if entry is None:
        # Already removed (a repeated run). Remove the leftover request file so it does not stay in removals/.
        os.remove(os.path.join(root, path))
        return [], [f'"{request["id"]}" is not in the registry any more: nothing to remove'], {'changed': 'false'}

    verification, message = classify_requester(author, request['owner'], repo_state(request['owner'], request['repo']))
    kept = [e for e in index if e is not entry]
    commit = commit_message(entry['id'], request['reason'], author, verification)

    with open(message_path, 'w', encoding='utf-8') as f:
        f.write(commit)
    with open(index_path, 'w', encoding='utf-8') as f:
        json.dump(kept, f, indent=2)
        f.write('\n')
    os.remove(os.path.join(root, path))
    notices = [f'Removed "{entry["id"]}" ({len(index)} -> {len(kept)} entries)', f'Requester: {message}']
    return [], notices, {'entry_id': entry['id'], 'verification': verification, 'changed': 'true'}


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest='cmd', required=True)
    v = sub.add_parser('validate')
    v.add_argument('--index', required=True)
    v.add_argument('--files', required=True)
    v.add_argument('--author', required=True)
    v.add_argument('--root', default='.')
    a = sub.add_parser('apply')
    a.add_argument('--index', required=True)
    a.add_argument('--files', required=True)
    a.add_argument('--author', required=True)
    a.add_argument('--merged', required=True, choices=['true', 'false'])
    a.add_argument('--message-file', required=True)
    a.add_argument('--root', default='.')
    args = parser.parse_args(argv[1:])

    if args.cmd == 'apply':
        errors, notices, outputs = apply(args.index, args.files, args.author, args.root, args.message_file, args.merged == 'true')
    else:
        errors, notices, outputs = validate(args.index, args.files, args.author, args.root)
    for e in errors:
        print(f'error: {e}')
    for n in notices:
        print(f'notice: {n}')

    if outputs and os.environ.get('GITHUB_OUTPUT'):
        with open(os.environ['GITHUB_OUTPUT'], 'a', encoding='utf-8') as out:
            for key, value in outputs.items():
                out.write(f'{key}={value}\n')
    summary = os.environ.get('GITHUB_STEP_SUMMARY')
    if summary:
        with open(summary, 'a', encoding='utf-8') as out:
            out.write(('## Removal request' if args.cmd == 'validate' else '## Removal applied') + '\n\n')
            for e in errors:
                out.write(f'- :x: {e}\n')
            for n in notices:
                out.write(f'- {n}\n')
            if outputs.get('verification') == 'needs-confirmation':
                out.write('\n> **Maintainer:** the requester could not be verified automatically. '
                          'Adding the `approved` label confirms they control this plugin.\n')
    return 1 if errors else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
