# Contributing to the Axolotl Plugin Registry

Thank you for your interest in adding a plugin to the Axolotl registry!

---

## Submission via Pull Request

All plugins must be submitted via Pull Request. This keeps the registry clean and allows automated validation.

### ⚠️ One Plugin Per PR

**Only ONE plugin per PR is allowed.** Each plugin must have its own separate Pull Request.

```
✅ Correct:
  PR #1: submissions/my-plugin.yaml       → 1 plugin

❌ Wrong:
  PR #1: submissions/plugin-a.yaml + plugin-b.yaml + plugin-c.yaml  → 3 plugins
```

### Prerequisites

Your plugin repository must:
- Be **public** on GitHub
- Have a valid **`plugin.yml`** in the repository root
- Have at least one **GitHub Release** with a **`.phar`** file

### Steps

1. **Fork** this repository

2. **Create a submission file** in the `submissions/` folder:
   ```yaml
   # submissions/owner-repo.yaml
   repo_url: https://github.com/owner/repo
   category: economy
   icon_path: assets/icon.png
   keywords:
     - economy
     - shop
   ```

3. **Open a Pull Request** to this repository

4. Wait for automated validation

5. A maintainer will review and add the `approved` label

6. Once approved, your plugin will be added to the site

7. Your submission file will be **automatically deleted** after approval

---

## Submission File Format

### Required Fields

| Field | Type | Description |
|-------|------|-------------|
| `repo_url` | string | Full GitHub URL to your plugin repository |
| `category` | string | One of the accepted categories |

### Optional Fields

| Field | Type | Description |
|-------|------|-------------|
| `icon_path` | string | Path to icon in your repo (e.g., `assets/icon.png`) |
| `keywords` | array | Search keywords (max 10) |

### Categories

| Category | Description |
|----------|-------------|
| `admin` | Administration and server management |
| `economy` | Economy, shops, currencies |
| `chat` | Chat formatting, channels, ranks |
| `world` | World generation, editing, protection |
| `protection` | Claim systems, anti-grief |
| `gameplay` | Game modes, minigames, RPG |
| `fun` | Entertainment, custom features |
| `api` | Libraries, frameworks, virions |
| `tools` | Utilities, developer tools |
| `misc` | Everything else |

---

## What happens after you submit

1. **Automated validation** — The workflow validates your submission:
   - Checks YAML format
   - Verifies you have permission to the repository
   - Fetches `plugin.yml` from your repo
   - Confirms a Release with `.phar` exists
   - Security scan (Semgrep PHP analysis)

2. **Security report** — A report is posted as a PR comment with:
   - Verified build check: signed build provenance and immutable release, each yes or no
   - PHP security findings (errors block approval)

3. **Maintainer review** — A maintainer reviews and adds the `approved` label

4. **Auto-merge** — The PR is automatically merged

5. **Approval** — Your plugin is added to the index and appears on the site

6. **Submission file deleted** — Your submission file is removed (you can submit again for updates)

7. **Featured** (optional) — After merge, a maintainer may add the `featured` label to highlight your plugin at the top of the list

---

## Updating your plugin

When you release a new version, create a **new PR** with your submission file.

```
1. Create a new submission file: submissions/my-plugin.yaml
2. Open a new Pull Request
3. Wait for validation and approval
4. Your entry is updated with the new version
```

Each version update requires its own PR.

---

## Re-submission for updates

You can submit the same plugin again for version updates:

1. Create a new PR with a submission file
2. The approval workflow detects the existing entry
3. Your entry is **updated** (not duplicated)
4. The submission file is deleted

---

## Featured Plugins

Maintainers can mark plugins as "featured" by adding the `featured` label to the submission PR **after it has been merged**.

- Featured plugins appear at the top of the list
- Maximum **10** featured plugins at a time
- The oldest featured plugin is automatically unfeatured when a new one is added
- The `featured` label only takes effect after the PR is merged (not while it's still under review)

---

## Plugin requirements

To be listed in the registry, a plugin must:

- Be for **Axolotl-PM**
- Be in a **public** GitHub repository
- Have a valid **`plugin.yml`** in the repository root
- Have at least one **GitHub Release** with a **`.phar`** file

There is no requirement that the `.phar` be built in any particular way or that your releases are immutable. Plugins that meet **both** conditions below receive a "Verified build" badge. All other plugins are still listed, with an "Unverified" badge.

---

## Build tiers (automatically determined)

| Badge | Requirement |
|-------|-------------|
| **Verified build** | **Both:** built with `pmmp-plugin-actions` + `attest: true` (valid SLSA attestation) **and** published as an [immutable release](#immutable-releases) |
| **Unverified** | Anything else: no valid SLSA attestation, or a release that can still be changed |

Note: `github-actions[bot]` is not treated as a trust signal because it can be impersonated by anyone. Only SLSA attestation provides cryptographic proof of build origin.

---

## Immutable releases

An attestation proves where a `.phar` was built, but not that it stays the same. Without immutability, the owner of a repository could delete the asset after a maintainer reviewed it and upload a different file under the same tag. Immutable releases close that gap: once a release is published, GitHub locks its tag and assets so they cannot be changed or deleted. That is why "Verified build" requires one.

### Turn it on

1. In your plugin repository open **Settings → General → Releases** and enable **immutable releases** (an organization owner can also enable it for the whole organization).
2. It only applies to releases published **after** you enable it. Publish a **new** release (a new tag) and submit that one. Older releases stay mutable.
3. Attach the `.phar` **before** you publish. For a release you create by hand: save it as a **draft**, upload the `.phar`, then publish. A release workflow must do the same (create a draft, upload assets, publish); it can no longer add assets to a release that is already published.

### What changes for you

- Assets and tags of an immutable release can't be edited or deleted afterward. To fix a bug, publish a new version and submit it.
- The registry stores the checksum (sha256) of the file it approved and compares it on every sync. If the file ever differs, the plugin is taken offline until a maintainer reviews it again.

### Check it yourself

```
gh release verify-asset --repo owner/repo vX.Y.Z path/to/Plugin.phar
```

This succeeds only for an immutable release whose file matches GitHub's signed record. It is the same check the registry runs.

### Not using it?

Your plugin is still accepted and listed as **Unverified**. The plugin page tells visitors which condition is missing.

---

## Need help with CI?

For the fastest path to getting your `.phar` built and attested, see:
https://github.com/axolotl-pm/pmmp-plugin-actions
