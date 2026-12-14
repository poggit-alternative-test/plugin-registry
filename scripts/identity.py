"""Repository identity (ARCHITECTURE section 5.7): renames, transfers and name reuse.

An entry's `id` is the key it was approved under (`owner/repo`) and never changes. What identifies the
repository itself is `repo_id`, GitHub's numeric id, which survives renames and transfers. These helpers decide
which existing entry a submission belongs to, and refuse a submission whose name has been taken by a different
repository. They are plain functions so they can be unit tested without a network (tests/test_identity.py).

Callers load the index from the BASE branch (never from a pull request) and read `repo_id` / `created_at` from
the GitHub API (`GET /repos/{owner}/{repo}`).
"""


def same_name(a, b):
    """GitHub owner and repository names are case-insensitive."""
    return str(a or '').lower() == str(b or '').lower()


def current_name(entry):
    """The repository's current `owner/repo` according to the entry (repo_url follows renames; id does not)."""
    url = str(entry.get('repo_url') or '')
    prefix = 'https://github.com/'
    if url.startswith(prefix):
        return url[len(prefix):].strip('/')
    return str(entry.get('id') or '')


def find_existing(index, plugin_id, repo_id):
    """Returns (entry, matched_by) with matched_by 'repo_id', 'id' or None.

    The repository id wins: a re-submission of a renamed repository finds its existing entry even though the
    name in the submission is the new one.
    """
    if repo_id is not None:
        for entry in index:
            if entry.get('repo_id') == repo_id:
                return entry, 'repo_id'
    for entry in index:
        if same_name(entry.get('id'), plugin_id):
            return entry, 'id'
    return None, None


def is_rename(entry, plugin_id):
    """True when the submission's name is not the name the entry currently points at."""
    return not same_name(current_name(entry), plugin_id)


def identity_errors(entry, matched_by, plugin_id, repo_id, repo_created_at=''):
    """Problems that stop a submission from being added to / updating `entry`. Empty list = fine.

    entry, matched_by: the result of find_existing.
    repo_created_at: `created_at` of the repository from the GitHub API (ISO 8601, e.g. 2026-08-08T02:54:10Z).
    """
    if entry is None or matched_by == 'repo_id':
        return []  # a new plugin, or the same repository (possibly renamed)

    stored = entry.get('repo_id')
    if stored is not None and stored != repo_id:
        return [
            f'an entry with the id "{entry.get("id")}" already exists for a different repository '
            f'(GitHub repository id {stored}, currently {current_name(entry)}), while "{plugin_id}" is repository id '
            f'{repo_id}. The name now belongs to another repository, so a maintainer has to deal with the old entry '
            f'first (a removal request, see removals/README.md)'
        ]

    created = str(repo_created_at or '')
    approved = str(entry.get('approved_at') or '')
    if stored is None and created and approved and created > approved:
        return [
            f'"{plugin_id}" was created on GitHub ({created}) after the registry entry "{entry.get("id")}" was approved '
            f'({approved}), so it cannot be the repository that was approved. A maintainer has to deal with the old '
            f'entry first (a removal request, see removals/README.md)'
        ]
    return []
