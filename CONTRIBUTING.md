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
   extra_categories: [gameplay]        # optional
   subcategories: [shops, crates]      # optional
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
| `category` | string | Your plugin's **main** category (one id from [`data/taxonomy.json`](data/taxonomy.json)) |

### Optional Fields

| Field | Type | Description |
|-------|------|-------------|
| `extra_categories` | array | Up to 2 other categories, if your plugin spans several areas |
| `subcategories` | array | Up to 5 subcategories that describe what it does more precisely |
| `icon_path` | string | Path to icon in your repo (e.g., `assets/icon.png`) |
| `keywords` | array | Search keywords (max 10) |

### Categories and subcategories

The accepted values live in one file: [`data/taxonomy.json`](data/taxonomy.json). Each category has an `id`, a description and its own list of subcategories (for example `economy` has `currency`, `shops`, `jobs`, ...). Use the `id`, not the label.

- **`category`** is the one place your plugin mainly belongs. It is the category shown on your plugin's card and page.
- **`extra_categories`** (optional, at most 2) is for a plugin that really covers more than one area, for example crates with a shop. It will also show up when people filter by those categories. Don't repeat the main category.
- **`subcategories`** (optional, at most 5) narrow things down so people can find exactly what they need, such as `furniture` or `jobs`. Each one must belong to your main category or to one of your extra categories. If you want `crates` (a Gameplay subcategory) on an Economy plugin, add `gameplay` to `extra_categories`.

Pick what is true, not everything that might fit: people filter by these, and a maintainer reviews them with the rest of your submission. `keywords` are different: free search words that are not checked against the list.

```yaml
# a furniture plugin that also adds custom items
category: content
extra_categories: [gameplay]
subcategories: [furniture, custom-items, crates]
```

If a value is wrong, validation fails and says why, for example: *subcategory "crates" belongs to "gameplay", which is not one of this plugin's categories (economy). Add "gameplay" to extra_categories or remove "crates"*. A category or subcategory you need is missing? Open an issue or a PR that changes `data/taxonomy.json` **on its own**; it can't be combined with a plugin submission.

---

## What happens after you submit

1. **Automated validation** — The workflow validates your submission:
   - Checks YAML format
   - Verifies you have permission to the repository
   - Fetches `plugin.yml` from your repo
   - Confirms a Release with `.phar` exists
   - Security scan (Semgrep PHP analysis)

2. **Security report** — A report is posted as a PR comment with:
   - Build check: signed build provenance and immutable release, each yes or no, and the badge you would get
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
4. `category`, `extra_categories` and `subcategories` are **replaced** by what your new submission says, so repeat the ones you want to keep
5. The submission file is deleted

---

## Featured Plugins

Maintainers can mark plugins as "featured" by adding the `featured` label to the submission PR **after it has been merged**.

- Featured plugins appear at the top of the list
- Maximum **10** featured plugins at a time
- The oldest featured plugin is automatically unfeatured when a new one is added
- The `featured` label only takes effect after the PR is merged (not while it's still under review)

---

## Renaming or moving your repository

You can rename your repository, rename your GitHub account, or transfer the repository to another owner. **You don't have to do anything.**

The registry identifies a plugin by GitHub's own numeric repository id, which never changes, not by its name. About every 6 hours it checks the repository by that id, and if the name changed it follows: the download link, the GitHub link, the README and the icon switch to the new name. Your plugin page keeps its address (`/plugins/owner/repo` with the name it was approved under) and also opens under the new name, and search finds the new name.

- **Submitting a new version after a rename:** use the new repository URL in your submission as usual. It updates your existing entry instead of creating a second one.
- **Your releases** are not affected by a rename. The file the registry approved must still be there under the same tag, unchanged; if it changed, the plugin is marked "Unavailable" until a maintainer checks it (see [Immutable releases](#immutable-releases)).
- **If somebody else takes your old name:** the registry never looks at the old name, so their repository cannot replace your plugin. A submission under that old name is refused with a message saying the name now belongs to a different repository; a maintainer decides what to do.
- **If you delete the repository and create a new one with the same name,** it is a different repository to GitHub (a new id), so the registry does not treat it as yours. The plugin is marked "Unavailable"; open a [removal request](#removing-your-plugin) and submit the new repository.
- **Plugins approved before this tracking existed** are still found by name until a maintainer records their repository id. If one shows as "Unavailable" after a rename, ask a maintainer.

---

## Removing your plugin

You can take your plugin out of the registry at any time, and so can a maintainer (for example for a security problem).

1. **Fork** this repository and add a file in the `removals/` folder:
   ```yaml
   # removals/owner-repo.yaml
   repo_url: https://github.com/owner/repo
   reason: No longer maintained      # optional, one line
   ```
2. **Open a Pull Request** that contains **only that file**. A PR that also changes anything else is rejected.
3. Validation checks that the plugin is in the registry and tells the maintainer who is asking.
4. A maintainer adds the `approved` label. The plugin is then removed from the index automatically, and the request file is deleted again.

**Who can ask.** If the repository is under your own GitHub account (your login is the owner of the registered repository), the check recognizes you, even if you renamed the repository since. If it belongs to an organization, you are a collaborator, or the repository no longer exists, the registry cannot check who you are, so the maintainer will ask you to confirm in the pull request before approving. This is normal, not an error.

**What removal does and does not do**
- Your repository and your releases are not touched, only the registry's entry is removed.
- You can submit the plugin again later, as a new submission. There is no waiting period.
- The `reason` is kept only in the git history, not shown on the site, so don't write anything private in it.
- If the plugin is featured, it also leaves the featured list.

**Is your plugin marked "Unavailable"?** That means its repository or release can't be reached, or its file changed after review. It stays listed with that status in case the problem is temporary. If it is gone for good, ask for removal the same way.

Common messages: *a removal PR must contain exactly one file* (remove everything else from the PR), *"owner/repo" is not in the registry* (check the `repo_url`), *repo_url must look like https://github.com/owner/repo*.

---

## Plugin requirements

To be listed in the registry, a plugin must:

- Be for **Axolotl-PM**
- Be in a **public** GitHub repository
- Have a valid **`plugin.yml`** in the repository root
- Have at least one **GitHub Release** with a **`.phar`** file

There is no requirement that the `.phar` be built in any particular way or that your releases are immutable. Your plugin is listed whatever its badge; the badge only says how much can be proven about the file people download (see below).

---

## Build tiers (automatically determined)

| Badge | Requirement | What it tells people |
|-------|-------------|----------------------|
| **Verified build** | **Both:** built with `pmmp-plugin-actions` + `attest: true` (valid SLSA attestation) **and** published as an [immutable release](#immutable-releases) | The file was built from the repository's code, and GitHub guarantees it cannot be replaced afterwards |
| **Attested build** | A valid SLSA attestation, but the release is **not** immutable | The file was built from the repository's code, but you could still replace it. The registry checks the file every 6 hours and takes the plugin offline if it changed; that detects a change, it does not prevent it, so someone who downloads in between could get a changed file. The plugin page shows how long ago the file was last checked |
| **Unverified** | No valid SLSA attestation (an immutable release alone is not enough: nothing would show the file matches the source) | No proof of where the file came from. People are told to review the source |

The **easiest first step** is `attest: true` in `pmmp-plugin-actions`: it already gets you from Unverified to **Attested build**. Enabling immutable releases then takes you to **Verified build**.

Note: `github-actions[bot]` is not treated as a trust signal because it can be impersonated by anyone. Only SLSA attestation provides cryptographic proof of build origin.

---

## Immutable releases

An attestation proves where a `.phar` was built, but not that it stays the same. Without immutability, the owner of a repository could delete the asset after a maintainer reviewed it and upload a different file under the same tag. Immutable releases close that gap: once a release is published, GitHub locks its tag and assets so they cannot be changed or deleted. That is why "Verified build" requires one, and why a plugin without it gets "Attested build" at most.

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

Your plugin is still accepted. With a valid attestation it is listed as **Attested build**; without one, as **Unverified**. The plugin page tells visitors what is missing and, for Attested build, how recently the registry checked that the file is unchanged.

---

## Need help with CI?

For the fastest path to getting your `.phar` built and attested, see:
https://github.com/axolotl-pm/pmmp-plugin-actions
