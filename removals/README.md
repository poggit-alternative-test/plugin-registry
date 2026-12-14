# Removal requests

To take a plugin out of the registry, open a pull request that adds **one file** in this folder. The
step-by-step version is in [CONTRIBUTING.md](../CONTRIBUTING.md#removing-your-plugin).

```yaml
# removals/owner-repo.yaml
repo_url: https://github.com/owner/repo   # required: the plugin to remove
reason: No longer maintained              # optional: one line, at most 200 characters
```

## Fields

| Field | Type | Description |
|-------|------|-------------|
| `repo_url` | string | The plugin's repository, exactly as it is listed in the registry (`https://github.com/owner/repo`) |
| `reason` | string | Optional. One line, at most 200 characters. Kept only in the git history, **not shown on the site** |

No other fields are accepted.

## Rules

- The pull request contains **only** the one new file `removals/<name>.yaml`: no submission, no change to
  `data/`, no change to a workflow. Anything else is rejected.
- The plugin has to be in the registry.
- Fork and open the pull request as you would for a submission. A maintainer reviews it and adds the
  `approved` label; the plugin is then removed automatically and this file is deleted again.

## Who is asking

If your GitHub login is the owner of the plugin's registered repository (a repository under your own account), the
check recognizes you and says so. The repository is identified by GitHub's own repository id, not by the name in the
request, so a repository you renamed is still found under its new name (or its old one).

For anything else the check does **not** fail, it tells the maintainer to confirm that you control the plugin before
approving. That covers a repository owned by an organization, a collaborator (GitHub does not let the registry check
your access), and a repository that no longer exists (nobody can be checked against it). Expect the maintainer to ask
you in the pull request.

This file (`README.md`) is not a request and is never removed.
