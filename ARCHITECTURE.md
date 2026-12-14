# Axolotl Plugin Repository — Architecture & Project Brief

> This document is the complete architecture reference for the **Axolotl Plugin
> Repository** project: a plugin registry for **Axolotl-PM** that runs entirely on
> free GitHub features (Actions, Releases, Pages, API) as a GitHub-native
> alternative to Poggit.

> **Note**: This is a fully GitHub-native system. No external authentication
> (GitHub App, OAuth, etc.) is required. The frontend is a read-only data
> viewer that simply renders the registry index.

---

## 1. Project goals

Build a plugin registry for **Axolotl-PM** that:

1. **Requires no paid server/backend** — entirely GitHub Pages + GitHub Actions + GitHub API.
2. **Requires no external authentication** — fully GitHub-native. Developers submit via fork+PR, no login required.
3. **Never hosts `.phar` files** — download links always resolve directly to the GitHub Release of the plugin's own repository.
4. **Never executes anyone else's plugin code** — the system only *reads* (`plugin.yml`, README) as data; it never clones and runs/builds a developer's repository.
5. **Always has a human review gate** before a plugin goes public — automated validation is never sufficient for auto-approval.

## 2. Finalized design decisions (do not change without a strong reason)

These decisions were reached after extensive discussion — treat them as
**constraints**, not suggestions:

- **Scope is Axolotl-PM plugins only.** PocketMine-MP plugins often run on Axolotl-PM, but since PocketMine-MP was archived there are many forks, and the registry deliberately narrows its focus to Axolotl-PM instead of trying to support all of them. User-facing copy, docs and (once defined) validation rules talk about Axolotl-PM, not PocketMine-MP. What exactly counts as an Axolotl-PM plugin (API version range, `plugin.yml` fields) is **not decided yet**: see the open items in ROADMAP.
- **Categories and subcategories live in one file, `data/taxonomy.json`** (see §5.5). Workflows validate submissions against it and the site reads it at runtime, instead of copying the lists into every workflow, schema and component. A plugin has one **main** category, optionally up to two **extra** categories (a plugin can span several areas), and up to five subcategories that belong to those categories.
- **Removing a plugin (unsubmit) uses the same rails as adding one**: a fork + Pull Request with a request file in `removals/`, and a maintainer adding the `approved` label. There is no automatic removal of any kind, not even for plugins whose repository disappeared (§5.6).
- **Option A is chosen**: the system does **not** provide its own build service (unlike Poggit-CI). If a developer's plugin repo has no `.phar` in GitHub Releases yet, submission is automatically rejected with a message pointing to CI setup (see §7).
- **Only public repositories** are eligible for registration. Private repos are filtered out at query level (`is:public`).
- **No external authentication required** — this is a fully GitHub-native system. Developers submit via fork+PR, which provides authentication via their GitHub account.
- **Submissions come in as a fork + Pull Request** with a YAML file in `submissions/`, not a direct PR to the registry repo.
- **Approval is always manual**, done by a maintainer adding the `approved` label to the PR — there is no auto-merge path of any kind. The auto-approve workflow merges the PR upon label addition.
- **Attestation (SLSA build provenance) and immutable releases are bonuses, not requirements, and they earn three badges.** At approval time: **"Verified build"** = the `.phar` has a valid SLSA attestation from `axolotl-pm/pmmp-plugin-actions` **and** the approved release is a GitHub *immutable release*; **"Attested build"** = a valid attestation but a mutable release; **"Unverified"** = no valid attestation. Every plugin stays eligible whatever its badge. "Verified" keeps exactly one meaning, the full guarantee: the word is never used for the middle case. Why: an attestation proves where a file came from, but only immutability stops the owner from replacing the `.phar` after a maintainer reviewed it; the registry can merely *detect* a replacement afterwards (§5.4).
- **The registry index is generated periodically by a scheduled Action**, not queried live per site visitor (this avoids the 60 req/hour GitHub API rate limit for unauthenticated client-side calls).
- **Sync workflow updates specific fields only**: `download_count`, `download_total`, `icon_path`, `icon_url`, `stargazers_count`, `unavailable`, `last_synced_at`. Fields that reflect approval-time state (`tag`, `version`, `download_url`, `build_tier`, `attestation_checked_at`, `all_tags`, `dev_build`, `attested`, `immutable`, `asset_digest`) are never updated by sync. Sync may only *downgrade* an entry (take it offline with `unavailable_reason`, see §5.4); it never upgrades a badge. **One scoped exception:** when sync finds, through the immutable `repo_id`, that the *same* repository has been renamed or transferred, it updates `repo_url` and `download_url` (and nothing else of the approval-time state) to the repository's current name; see §5.7.
- **Icon resolution is a three-tier fallback**: (1) developer-submitted `icon_path` is used if provided; (2) if `icon_path` is null/blank, check for `icon.png`; (3) if that returns 404, check for `assets/icon.png`; (4) if all fail, null (frontend uses default). `icon_url` in the index always reflects the highest-priority available tier. The raw.githubusercontent.com URL uses the literal `HEAD` segment (e.g. `/owner/repo/HEAD/assets/icon.png`); GitHub resolves this server-side to the current default branch, so no separate API call to look up the default branch is needed.

## 3. Repository structure

The project is split across repos with clearly separated responsibilities:

| Repo | Purpose |
|---|---|
| `axolotl-pm/plugin-registry` | The "database" — submissions via PR, workflow validation, auto-generated index JSON, deployed to GitHub Pages |
| `axolotl-pm/pmmp-plugin-actions` (already exists) | Reusable workflows for building/releasing Axolotl-PM plugins, used by plugin developers |
| Individual plugin repos (owned by each developer, outside the Axolotl org) | Plugin source + `plugin.yml` + GitHub Releases containing the `.phar` |

> **Current test deployment (temporary)**: until the project moves to the `axolotl-pm` org, the registry runs under `poggit-alternative-test`:
> `poggit-alternative-test/plugin-registry` (default branch `master`) and the site as its **own repo**, `poggit-alternative-test/poggit-alternative-test.github.io` (default branch `main`). The site is therefore *not* served from the registry repo, and the registry has no Pages workflow; the site fetches `data/index.json` at runtime via `raw.githubusercontent.com/.../HEAD/data/index.json`.
> `axolotl-pm/pmmp-plugin-actions` stays the attestation signer (`SIGNER_WORKFLOW` in `validate-pr.yml` / `approve-pr.yml`) because no copy exists in the test org — pointing the signer at a repo that does not exist would mark every plugin "Unverified". All site links to the registry come from `REGISTRY_REPO` in the site's `src/lib/constants.ts`.

## 4. End-to-end system flow

```
Developer                          Axolotl (registry repo + Pages)
──────────                         ────────────────────────────────
1. Fork the registry repo

2. Add a submission file:
   submissions/owner-repo.yaml
   ├── repo_url
   ├── category
   └── icon_path (optional)

3. Open a Pull Request

4. Automated validation runs:
   - Parse plugin.yml (read-only,
     via Contents API, NEVER
     clone & run the code)
   - Check Release + .phar asset
     exist
   - Check for attestation
     → set verified/attested/unverified badge
   - Verify submitter has permission
     to the repository
   - Security scan (Semgrep)

5. Security report posted as PR
   comment with findings

6. Maintainer manual review
   → reads the repo, skims the
     code
   → adds the `approved` label

7. Actions triggered by the
   `approved` label:
   - auto-approve workflow merges
     the PR
   - approve-pr workflow writes
     entry to index JSON
   - commits (minimal-scope token,
     contents: write only within
     the registry repo)

8. Scheduled Actions (every
   6 hours) refresh data for all
   registered plugins:
   - download_count
   - download_total
   - icon_path/icon_url
   - stargazers_count
   - unavailable status
   → regenerate the index
   (NOT: tag, version,
   download_url, build_tier)

9. GitHub Pages auto-redeploys
   → plugin appears, download
     button points directly to
     the asset on the plugin's
     own GitHub Release (never
     hosted by Axolotl)

─────────────────────────────────────────────

Frontend (plugin-registry GitHub Pages):
- Read-only data viewer
- Fetches data/index.json
- No authentication required
- Simply renders the plugin list
```

## 5. Data schemas

### 5.1 `plugin.yml` (standard PocketMine-style file, primary source of truth)

Fields that MUST be read automatically (never ask the developer to re-enter these manually):
`name`, `version`, `api` (PM API version), `main`, `author`/`authors`, `description`.

When present, the optional `contributors` field should also be read
automatically and merged into the registry entry's `author` array.

Note: `depend` (virion/dependency) is available in plugin.yml but not currently displayed in the registry.

### 5.2 Fields in submission YAML file (developer-submitted)

- `repo_url` (required) — GitHub URL to the plugin repository
- `category` (required) — the **main** category: one category id from `data/taxonomy.json`
- `extra_categories` (optional) — up to 2 more category ids, for plugins that span several areas (§5.5)
- `subcategories` (optional) — up to 5 subcategory ids, each belonging to `category` or to one of `extra_categories` (§5.5)
- `icon_path` (optional) — relative path to the icon file inside the repo
- `keywords` (optional) — search keywords (max 10)

### 5.3 Registry index JSON entry structure (example)

```json
{
  "id": "owner/repo-name",
  "name": "PluginName",
  "version": "1.2.0",
  "api": ["5.x"],
  "author": ["username", "contributorname"],
  "description": "A short description of what this plugin does.",
  "category": "economy",
  "extra_categories": ["gameplay"],
  "subcategories": ["shops", "currency", "crates"],
  "icon_path": "assets/icon.png",
  "icon_url": "https://raw.githubusercontent.com/owner/repo/HEAD/assets/icon.png",
  "repo_url": "https://github.com/owner/repo",
  "repo_id": 123456789,
  "download_url": "https://github.com/owner/repo/releases/download/v1.2.0/Plugin.phar",
  "download_count": 1234,
  "download_total": 5678,
  "stargazers_count": 42,
  "build_tier": "verified",
  "attested": true,
  "immutable": true,
  "asset_digest": "sha256:0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef",
  "attestation_checked_at": "2026-08-12T00:00:00Z",
  "approved_at": "2026-08-01T00:00:00Z",
  "last_synced_at": "2026-08-12T00:00:00Z",
  "unavailable": false,
  "unavailable_reason": null,
  "all_tags": ["v1.2.0", "v1.1.0"],
  "dev_build": null,
  "featured": false,
  "featured_marked_at": null,
  "submission_pr_number": 42,
  "keywords": ["economy", "shop"],
  "fork": false,
  "forked_from": null
}
```

**Fields refreshed by sync workflow** (every 6 hours):
- `download_count` — download count for current approved version, read from the release whose tag equals the entry's approved `tag` (and the `.phar` asset matching `download_url`) — **never** from `/releases/latest`, which can be a newer, unapproved version
- `download_total` — cumulative downloads across all stable releases (see the note below on how this differs from "submitted" releases)
- `icon_path`, `icon_url` — re-resolved per 3-tier fallback
- `stargazers_count` — from GitHub API
- `unavailable` / `unavailable_reason` — marked true if repo/release inaccessible (`repo-missing`, `release-missing`), if the approved asset's digest no longer matches (`asset-changed`, §5.4), or if the repository at the entry's name is not the one that was approved (`repo-changed`, §5.7)
- `repo_url`, `download_url` — **only** when a rename or transfer of the same repository is detected via `repo_id` (§5.7)
- `last_synced_at` — timestamp of last sync

**Fields NOT modified by sync workflow** (reflect approval-time state):
- `id`, `repo_id` — the entry's stable key and the repository's immutable GitHub id (§5.7)
- `tag`, `version` — reflect version at approval time; `download_url` too, except for the rename case above
- `build_tier`, `attested`, `immutable`, `asset_digest`, `attestation_checked_at` — reflect attestation, release immutability and the file's sha256 at approval time
- `all_tags`, `dev_build` — managed by approval workflow only
- `approved_at` — never changes after first approval

`download_count` is the download count for the current approved stable version. `download_total` is the cumulative download count across all stable releases ever submitted. Frontend displays these as `{download_count}/{download_total}`.

> **Known gap**: the sync workflow currently sums *all* stable (non-prerelease) releases for `download_total`, not only the tags listed in `all_tags`. A release published after approval therefore counts toward the total before it is submitted. Aligning it with `all_tags` is a tracked follow-up (see ROADMAP "Known issues").

> **Implementation note**: sync calls `GET /repos/{owner}/{repo}/releases?per_page=100` once per plugin and derives both `download_count` and `download_total` from that list. `/releases/tags/{tag}` is only an extra request when the approved tag is not within the newest 100 releases. A missing approved release/asset marks the entry `unavailable`.

`build_tier` is one of: `"verified"` (valid SLSA attestation from pmmp-plugin-actions **and** an immutable release, i.e. `attested` and `immutable` are both `true`), `"attested"` (a valid attestation, but the release is mutable) or `"unverified"` (no valid attestation — CI-built without attestation, manual upload, etc.; an immutable release alone does not help, because nothing shows the `.phar` matches the source). The order is verified > attested > unverified, and the stored tier only ever goes down (§5.4). There is no `null`: a plugin that is not proven at least attested is unverified (whether its release is *available* is the separate `unavailable` flag, not a tier). The tier is always derivable from `attested` and `immutable`, which are stored separately so the site can say *why* an entry has the badge it has. Note: `github-actions[bot]` is not a trust signal because it can be impersonated by anyone — only SLSA attestation provides cryptographic proof of build origin. `icon_path` is the developer-submitted path or `null`; `icon_url` uses `HEAD` in place of a branch name so GitHub resolves it server-side to the current default branch — no API call to look up the branch is needed. If neither the submitted path nor `icon.png` nor `assets/icon.png` resolves, the registry's own default icon (constant TBD) is used. `unavailable: true` may be set by the sync workflow when a repo or release becomes inaccessible rather than silently dropping the entry. `all_tags` tracks all stable release tags that have been submitted (newest first), used for cumulative download counting.

### 5.4 Release integrity (immutable releases + asset digest)

**Problem.** "Verified build" must mean the file a maintainer reviewed is the file users download. A SLSA attestation only says where a `.phar` was built; if the release is mutable its owner can later delete the asset and upload a different one under the same tag, and the registry would keep showing the badge.

**What each badge promises.** `build_tier` is derived from the two facts recorded at approval:

| Badge | `attested` | `immutable` | What the registry promises |
|---|---|---|---|
| **Verified build** | yes | yes | The `.phar` was built by the trusted workflow from the repository's code, **and GitHub guarantees it cannot be replaced**. This is prevention. |
| **Attested build** | yes | no | The `.phar` was built by the trusted workflow from the repository's code *as it was at approval*. The owner can still replace it. The registry compares the file's digest on every sync (every 6 hours) and takes the plugin offline when it changed, but that is **detection, not prevention**: a user who downloads in between can get a replaced file, and a replacement that is put back before the next sync is never seen. The plugin page says so plainly and shows how long ago the file was last checked (`last_synced_at`). |
| **Unverified** | no | either | No proof of where the `.phar` came from. If the release is immutable the file cannot change, but nothing shows it matches the source. |

**Why three badges, and why these names.** With only "Verified" and "Unverified", a plugin that did the hard part (a valid attestation) but whose release is mutable was labelled the same as one with no evidence at all, which understates it and gives developers no reason to attest. It would also have left the top badge unreachable until `pmmp-plugin-actions` can publish immutable releases. The middle badge deliberately does not say "verified", so "Verified build" keeps one meaning. Considered and rejected: showing "Verified" with a note about the mutable release (the badge would promise more than is enforced, and developers would have no reason to enable immutable releases), and keeping "Verified" until a sync notices a replacement (the badge would stay green through the up-to-6-hour blind window and through a replace-and-restore).

**Immutable releases** (a GitHub feature the repo owner turns on in the repository or organization settings) lock a *published* release: its tag and assets cannot be changed or deleted. It applies only to releases published after the setting was enabled, and assets must be attached before publishing (create the release as a draft, upload, then publish). The Releases API exposes it as `immutable: true` on the release object, and every asset has a `digest` (`sha256:...`).

**At approval** (`approve-pr`, same read-only checks as validation, never executing plugin code):
1. Read `immutable` from the approved release (API boolean).
2. Verify the SLSA attestation as today. Store the result as `attested`.
3. Compute the sha256 of the downloaded `.phar` (the workflow already does this for the attestation check). If the API also returns an asset `digest`, they must agree, otherwise reject. Store as `asset_digest`.
4. Run `gh release verify-asset <tag> <phar>` (needs a recent `gh`) on the downloaded file. This checks GitHub's own signed release attestation, which exists only for immutable releases, so the API boolean is not trusted alone. The stored `immutable` is `true` only when the API boolean is true **and** this command succeeds.
5. `build_tier = "verified"` when `attested` and `immutable` are both true, `"attested"` when only `attested` is true, otherwise `"unverified"`. A release that is not immutable, or a `.phar` without attestation, is still accepted.

**At every sync** (no `.phar` download, no extra API calls: the release list is already fetched):
- Compare the approved asset's current API `digest` with `asset_digest`. A SLSA attestation is bound to the file's digest, so an unchanged digest means the attestation recorded at approval still holds; this is how §6 layer 5 ("re-verified on every sync") is satisfied without re-downloading anything.
- Different digest, or `immutable` was true at approval and is not now: set `unavailable: true` and `unavailable_reason: "asset-changed"`. The site shows the plugin as unavailable and its download button is disabled. A maintainer reviews it again; re-approval writes a new `asset_digest`. If the file later goes back to exactly the approved digest, the next sync lists the entry again (the bytes are the ones that were reviewed); the badge never changes either way. An entry that is already flagged `asset-changed` and still differs does not cause a new commit on every sync.
- Sync never raises `build_tier`, `attested` or `immutable`. Upgrading requires a new approval.
- An asset whose API `digest` is null (very old uploads) cannot be compared; the entry is left as is and listed in the sync log.

**What this does not cover.** The owner can still publish a *new* release; that is a different, unapproved version (`tag` is what was approved) and shows up only after a new submission. Repositories that never enabled immutable releases get at most "Attested build" (§7) and are still protected by the digest comparison, which detects a replacement but does not prevent it.

**Dependencies outside this repo.** The recommended build action (`axolotl-pm/pmmp-plugin-actions`) must publish its release in an immutable-friendly way (draft, upload assets, publish) and `CONTRIBUTING.md` must tell developers how to turn the setting on. Entries approved before this change have no `attested` / `immutable` / `asset_digest`. The old rule only gave "verified" to a `.phar` whose attestation was valid, so until the missing facts are recorded the site shows an entry stored as `verified` as **"Attested build"** (the attestation was checked, immutability is not known), and any other entry by what is stored. The maintainer-triggered `backfill-integrity.yml` workflow (dry run by default; `scripts/backfill_integrity.py`) checks the approved release of each such entry and records the three fields, and (Phase 12, §5.7) the repository's `repo_id`, fetching only what an entry is missing. It never raises a badge: an entry stored as "verified" that does not have both conditions drops to "attested" (or to "unverified" if the attestation no longer verifies), every other tier stays as it is, and a higher badge for an entry needs a new approval. For an immutable release the recorded digest is exactly the file that was approved (GitHub locks a release from the day it is published). For a mutable release it is the file as it is on the day of the backfill, which nothing can prove is the file that was reviewed; the report says so.

### 5.5 Taxonomy: categories and subcategories

**Why.** Many plugins span several areas (a claim plugin with a shop, a crates plugin with an economy), and a single category is too coarse to find "a furniture plugin" or "a jobs plugin". So a plugin has one main category for display, may list up to two more categories, and narrows each with subcategories. New kinds of plugins (custom content such as furniture and custom mobs) get a proper place.

**`data/taxonomy.json`** is the single source of truth, in the registry repo next to `index.json`:

```json
{
  "version": 1,
  "categories": [
    {
      "id": "economy",
      "label": "Economy",
      "description": "Economy, shops, currencies",
      "subcategories": [{ "id": "shops", "label": "Shops" }, { "id": "currency", "label": "Currency" }]
    }
  ]
}
```

- The order of the file is the display order. Ids are lowercase kebab-case and **unique across the whole file** (so a subcategory id never needs its category to be understood in a URL or in the index).
- Labels and descriptions may change freely. **Ids are never renamed or reused for something else**: entries store ids. To retire one, stop offering it but keep it in the file with `"deprecated": true`; entries that still carry it keep working, and the site ignores ids it does not know.
- `custom content` is a top-level category (`content`) with subcategories such as furniture, custom mobs, custom items, custom blocks, models & skins and resource packs.

**Rules.**
- `category` is the **main** category: required, one category id. It is the one shown wherever a single category is needed (cards, plugin page header).
- `extra_categories` is optional: at most 2 ids, no duplicates, none equal to `category`.
- `subcategories` is optional: at most 5 ids, no duplicates, and each must belong to `category` or to one of `extra_categories`.
- A plugin counts as being in its main category **and** in every extra category: filtering by any of them lists it.
- Anything else rejects the submission with a message listing the valid ids. `keywords` stay free-form search words and are unrelated.

**Where each part reads it:**
- `validate-pr` and `approve-pr` read `taxonomy.json` from the **base branch** of the registry (via the Contents API at the base ref), never from the PR head. A fork PR can edit any file it contains; if the workflow trusted the PR's copy, a submitter could add a subcategory to the taxonomy in the same PR that uses it. Changes to the taxonomy are ordinary maintainer-reviewed PRs.
- `schema/plugin-entry.schema.json` can no longer list the categories as an `enum`; `category` becomes an id pattern, `extra_categories` an array of id patterns (max 2, unique) and `subcategories` an array of id patterns (max 5, unique). Membership is enforced by the workflows, and a consistency check for `taxonomy.json` itself (unique ids, valid shape) runs on any PR that touches it.
- `approve-pr` writes `category`, `extra_categories` and `subcategories` on first approval **and on re-submission** (today a re-submission does not update `category`, see ROADMAP known issues). The sync workflow never modifies them: they are approval-time, maintainer-reviewed data.
- The site fetches `taxonomy.json` at runtime, like `index.json`, and caches it per visit. If it cannot be fetched, the site falls back to the categories it finds in the index (id shown as the label) and hides the subcategory filter instead of breaking.

**Site behaviour.**
- `/plugins` filter: pick a category (a plugin matches if it is its main or an extra category), then the subcategories of that category appear as chips. Changing the category clears the chips. Selected subcategories are in the URL (`?category=economy&sub=shops,jobs`) and a plugin must have **all** of them: choosing more narrows the result.
- The plugin page shows the main category, the extra categories and the subcategories as links to that filter. The Home category chips stay top-level only.

**Existing entries** have no `extra_categories` or `subcategories` and are treated as empty lists; nothing needs backfilling. A maintainer or the author can add them with a re-submission.

### 5.6 Removing a plugin (unsubmit)

**Problem.** Once approved, a plugin stays in `data/index.json`. Authors need a way to take it down (abandoned, renamed, wrong repo, security issue), and maintainers need one for takedowns. A submission file cannot be reused for this: it is deleted right after approval, so there is nothing left to delete.

**A removal request** is a file in `removals/`, opened as a PR exactly like a submission:

```yaml
# removals/owner-repo.yaml
repo_url: https://github.com/owner/repo   # required: the registry entry to remove
reason: No longer maintained              # optional, one line, at most 200 characters
```

**Rules (checked by `validate-removal`, checked again by `approve-removal`):**
1. **One removal per PR, and nothing else in it.** The PR contains exactly one file under `removals/`: no submission, no taxonomy change, no edit to `data/index.json` or a workflow.
2. **The entry must exist.** `repo_url` is turned into `owner/repo` with the same strict pattern used for submissions and matched, ignoring case, against the `id` of an entry in `data/index.json`. The `id` stays the key even if the repository is later renamed on GitHub.
3. **Who is asking is classified, and only one case can be proven automatically.** GitHub does not let a workflow see the collaborators of someone else's repository (the API answers `403 Must have push access to view collaborator permission` to the registry's token), so "has push access to the plugin repository" cannot be checked. What can be proven is this: the PR author's login equals the **current owner of the registered repository**. "The registered repository" is found by its immutable `repo_id` (§5.7), **not** by the name typed in the request, because names can be taken over, and so can a login after an account is renamed: if `alice` renames to `alice2` and a newcomer registers the login `alice` and creates a repository `Old`, "the login equals the owner in the URL" would wrongly verify the newcomer. For an entry without a `repo_id` yet, the repository is found by name and one created after the entry was approved counts as a stranger. That request is classified **`owner`**. Every other request is accepted by validation but classified **`needs-confirmation`**: an organization repository, a collaborator, a maintainer takedown, and also a repository that no longer exists (its owner can no longer be checked, so a former owner is **not** verified automatically), or a GitHub error. The check summary says so plainly, and it is **not** an error.
4. **A maintainer decides, and the label is the confirmation.** As with a submission, nothing happens until a maintainer adds the `approved` label (§2). For `needs-confirmation` requests, adding it means the maintainer is satisfied that the requester controls the plugin (for example they belong to the organization that owns it) or that the maintainer is acting for a reason of their own (a security takedown). The existing `auto-approve` workflow merges the PR unchanged, since it only looks at the label.

**What `approve-removal` does** (runs after the merge, like `approve-pr`): reads the merged PR's file list from the API, re-checks rules 1 and 2 and re-classifies the requester from the PR author recorded on GitHub (it does not trust the earlier validation), removes the entry from `data/index.json`, deletes the request file, and commits with a message that has the plugin id, the requester's login, how the requester was classified (`owner` or `needs-confirmation`) and the reason flattened to one line, so the history shows who asked and on what basis. It runs as two jobs: a read-only one that looks the PR up on GitHub, and a second one, the only one with `contents: write`, that applies the removal and pushes (after a rebase, retried, because another workflow may have pushed to the index meanwhile). Running it twice is harmless.

**What removal does not do.**
- It does not touch the plugin's repository or releases.
- It does not block a later re-submission: submitting again later is an ordinary new submission, with no cooldown and no memory of the old entry.
- It leaves no tombstone in the index; the reason lives only in git history and is not shown on the site.
- A removed plugin that was featured simply frees its featured slot.

**Entries that went dead** (repository deleted or made private, release removed, `asset-changed`) stay in the index as `unavailable` with their `unavailable_reason`, because that state can be temporary (a repository made private by mistake, an API error). A maintainer who decides one is gone for good removes it with the same request, using rule 3 (second or third case). There is deliberately no automatic pruning.

**Security.** The file is untrusted input: it is parsed with `yaml.safe_load`, `repo_url` must match the strict `owner/repo` pattern, `reason` is limited in length and flattened before it reaches a commit message, and nothing from it is interpolated into a shell command (values pass through `env:` and argument lists). The only thing that makes the change effective is the maintainer's `approved` label.

### 5.7 Repository identity: renames, transfers and name reuse

**Problem.** An entry used to be identified only by the name `owner/repo`. On GitHub a repository can be renamed, an account can be renamed, and a repository can be transferred to another owner. The old name keeps redirecting for a while, but it can be **taken by someone else**: then every link built from the old name (download, README, icon, the sync's API calls) points at a stranger's repository, while the registry still shows the approved plugin. A submission under the new name would also have created a second entry for the same plugin.

**Identity.** At approval the registry records **`repo_id`**, GitHub's numeric repository id (`id` in `GET /repos/{owner}/{repo}`). It never changes for the life of the repository, through renames and transfers. The entry's **`id`** (`owner/repo` as approved) stays the stable key of the entry: links like `/plugins/<id>`, bookmarks and the featured list do not break when the repository is renamed. Everything that talks to GitHub or builds a GitHub link uses the **current** name, which is `repo_url`, never `id`.

**At submission** (`validate-pr` and `approve-pr`):
- An existing entry is found by `repo_id` first, then by `id`. A re-submission of a renamed repository therefore **updates the existing entry** (its `repo_url` follows the new name, its `id` stays) instead of creating a duplicate.
- The same `id` with a **different** `repo_id` means the name now belongs to another repository. The submission is rejected with a message that a maintainer must first deal with the old entry (a removal request, §5.6).

**At every sync.** For an entry with `repo_id`, sync looks the repository up **by id** (`GET /repositories/{repo_id}`), not by name:
- It answers with the current `full_name`. If that differs from the name in `repo_url`, the repository was renamed or transferred: sync uses the new name for everything (stars, releases, icon) and updates `repo_url`, and also `download_url` to the approved asset's current URL, but only if that asset (same tag) still has the digest recorded at approval (§5.4), or no digest was recorded. The approved asset is found by its file name when its old URL no longer matches. If the file changed, the entry goes offline (`asset-changed`) and `repo_url` still follows the rename while `download_url` stays put. `id`, `tag`, `version`, the digest and the badges are untouched.
- It answers 404: the repository is deleted or private, so the entry becomes `unavailable` (`repo-missing`). Whoever now holds the old name is never consulted, so name reuse cannot affect an entry that has a `repo_id`.
- Any other error is treated like any transient API error today.

**Entries approved before `repo_id` existed** are looked up by name, which is exactly the weakness above, until they are backfilled. Until then sync applies one conservative check: if the repository found at that name was **created after the entry was approved** (`created_at` later than `approved_at`), it cannot be the approved repository, and the entry becomes `unavailable` with `unavailable_reason: "repo-changed"` for a maintainer to look at. The existing backfill workflow also records `repo_id`, and refuses to record it (reporting the entry instead) when it finds the same condition.

**Removal.** A removal request finds its entry by `id` **or** by the current `repo_url`, so an author who types the repository's new name is still found; and who owns the repository is decided from the `repo_id`, not from the name typed (§5.6).

**Not covered.** A repository that is deleted and then re-created under the same name by its owner has a new `repo_id`: the entry stays `unavailable` until a maintainer removes it and the plugin is submitted again. Renaming a GitHub *account* needs nothing special: the requester check in §5.6 compares the login with the owner part of the current name.

## 6. Security model (defense in depth — 5 layers)

Do not skip or simplify the following layers during implementation:

1. **Frontend**: all text from external sources (`description`, README) is rendered as escaped text / via a sanitized Markdown renderer (e.g. `rehype-sanitize`). Never raw `innerHTML`.
   - *Implementation note*: raw HTML in a README is only parsed into elements by `rehype-raw`, so `rehype-sanitize` must run **after** it in `rehypePlugins` (a sanitizer placed before it, or one that only looks at `raw` nodes, never sees the HTML). The site uses `rehype-sanitize`'s default (GitHub-style) schema plus the `github-alert-*` class on `<div>`; `<iframe>`, `<form>`, `<style>`, `<base>`, inline `style=` and `on*` handlers are stripped.
2. **Data entry point**: use structured YAML files in `submissions/` via Pull Requests — structured submissions, not free text.
3. **GitHub Actions**:
   - `permissions:` at the workflow level defaults to `contents: read`; elevate scope only per-job, only where needed.
   - Never interpolate workflow inputs directly into `run:` — always pass through `env:` first.
   - Never combine `pull_request_target` with checkout-and-execute of fork code.
   - Validation of `plugin.yml`/README is always read-only via the API — never clone-and-execute a developer's repo.
   - Verify submitter has permission to the submitted repository (owner or collaborator).
4. **Human review**: mandatory, cannot be bypassed by any automated validation. This is the only layer that catches semantic threats (a malicious plugin that passes schema validation).
5. **Post-publish**: the index published to Pages only ever contains data that has passed sanitization + approval. The approved `.phar` is checked against its stored sha256 on every periodic sync (§5.4); a changed file takes the entry offline until a maintainer reviews it again.

## 7. Handling plugins without `pmmp-plugin-actions` / without CI

- **Hard requirement**: the repo must have at least one **stable** (non-prerelease) GitHub Release with a `.phar` asset — built by any means (Axolotl's recommended CI, a custom CI, or a manual upload). GitHub's `/releases/latest` endpoint is used to find the candidate release; this specifically excludes pre-releases. Since `pmmp-plugin-actions` marks nightly/development builds as pre-releases, a repo that only has pre-release `.phar` assets does **not** satisfy this requirement and is rejected with guidance to cut a stable release.
- The system **never builds** anything on a developer's behalf.
- The badge shown is determined by:
  - A valid SLSA attestation exists **and** the release is immutable → **"Verified build"**
  - A valid SLSA attestation exists but the release is mutable → **"Attested build"**; the plugin page explains the difference and how recently the file was checked
  - No valid attestation (CI-built without attestation, manual upload, etc.), whether or not the release is immutable → **"Unverified"**; the site explains what is missing
- Note: `github-actions[bot]` is **not** treated as a trust signal because it can be impersonated by anyone. Only SLSA attestation provides cryptographic proof of build origin.
- If the repo has no stable Release with a `.phar` at submission time → **reject automatically**, with a message pointing to the `pmmp-plugin-actions` template/docs as the fastest path to setting up CI.

## 8. Label taxonomy

Workflows assign the following labels. Labels are mutually exclusive per workflow run:

| Label | Applied by | Meaning |
|---|---|---|
| `featured` | Maintainer (on merged PR) | Plugin is featured, sorted to top |
| `approved` | Maintainer (on PR) | Approved for inclusion in the index |

**Featured label behavior:**
- The `featured` label only takes effect when applied to a **merged** PR.
- Label changes on open PRs (not yet merged) are ignored.
- Maximum 10 featured plugins at a time; the oldest is automatically unfeatured.
- Unavailable plugins cannot be featured.
- Uses GitHub API with SHA validation for atomic updates (no race conditions).

Note: Submission validation labels are posted as PR comments, not as GitHub labels.

## 9. Non-goals (do not implement unless explicitly requested)

- A centralized build service (like Poggit-CI).
- Hosting/proxying `.phar` files on Axolotl's own infrastructure.
- Live GitHub API queries per page-view from visitors (must go through the statically-generated index instead).
- Permanently storing a developer's personal token anywhere in server/secrets storage.
- Auto-approving/auto-merging submissions without human review (maintainer must add `approved` label).

## 10. Future work (optional, not a current priority)

- Client-side full-text search (Lunr.js/Fuse.js) over the static index once the plugin count grows large enough to warrant it.
- A developer dashboard (download stats, list of owned plugins) — kept read-only from public data, requiring no additional token scope.
- Automatic discovery via GitHub Topics (e.g. topic `axolotl-plugin`) as a complement to manual submission, while still preserving the manual approval gate.

## 11. Tech stack

- **Frontend**: React + Vite, **TypeScript** (not plain JS).
- **Styling**: **Tailwind CSS**.
- **Hosting**: GitHub Pages (static export from Vite build, served from the registry repo).
- **CI/build**: GitHub Actions for both the site build/deploy and the registry validation/index workflows.
- **Authentication**: None (fully GitHub-native via fork+PR submission).