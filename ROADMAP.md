# Axolotl Plugin Repository — Roadmap

> Companion document to `ARCHITECTURE.md`. That document defines *what*
> the system is and the constraints it must respect; this document defines
> *what to build, in what order* — each phase below is scoped to be a single
> focused unit of work, assuming earlier phases are already in place.

---

## Prerequisites (must be done manually, before Phase 1)

These require a human logged into GitHub — Claude cannot do these for you:

- [ ] Ensure the `axolotl-pm/plugin-registry` repository exists with GitHub Pages enabled.
- [ ] Decide the final Pages domain / repo name for the site.

---

## Phase 1 — Registry repo skeleton

**Goal**: the registry repo has the structure to receive submissions.

- [x] `submissions/` folder for PR-based submissions.
- [x] `data/index.json` placeholder (empty array) — the file that scheduled Actions will regenerate later.
- [x] `schema/plugin-entry.schema.json` — JSON Schema for a single registry index entry (based on architecture §5.3), used to validate output in later phases.
- [x] `CONTRIBUTING.md` explaining the submission flow at a high level, linking to `pmmp-plugin-actions` for developers who don't yet have CI.

## Phase 2 — Validation workflow

**Goal**: when a PR is opened/synced with a submission file, it gets automatically validated.

- [x] `.github/workflows/validate-pr.yml`, triggered on `pull_request: opened/synchronize/reopened`.
- [x] Steps (all read-only, per architecture §6.3):
  - Find submission files in `submissions/` folder
  - Parse `repo_url` from the YAML file.
  - Verify submitter has permission to the submitted repository.
  - Fetch `plugin.yml` via the Contents API, validate required fields exist.
  - Call `/releases/latest` — fail with guidance if it returns 404 (no stable release) or if the latest release has no `.phar` asset. Pre-release / nightly builds alone are not sufficient.
  - Check for a SLSA attestation on the asset; determine badge tier (`verified` / `unverified`).
  - Security scan (Semgrep PHP analysis).
- [x] Explicit `permissions:` block, scoped per architecture §6.3.

## Phase 3 — Approval → index write workflow

**Goal**: when a maintainer adds the `approved` label, the plugin gets written into `data/index.json`.

- [x] `.github/workflows/auto-approve.yml`, triggered on `pull_request: labeled` (filtered to `approved`).
- [x] `.github/workflows/approve-pr.yml`, triggered on `pull_request: closed` and `workflow_run` (from auto-approve).
- [x] Re-run the same read-only checks from Phase 2 (don't trust that nothing changed since validation).
- [x] Append/update the corresponding entry in `data/index.json`, matching the schema from Phase 1.
- [x] Commit with a scoped token (`contents: write` only, only in the write job).
- [x] Delete submission file after approval.

## Phase 4 — Scheduled sync workflow

**Goal**: keep the index fresh for all already-approved plugins without requiring resubmission.

- [x] `.github/workflows/sync-index.yml` on a `schedule:` trigger (every 6 hours, off-minute mark) + `workflow_dispatch`.
- [x] For every entry in `data/index.json`: refresh `download_count`, `download_total`, `icon_url`, `stargazers_count`, `unavailable`, `last_synced_at`.
- [x] Fields intentionally NOT updated by sync (reflect approval-time state): `tag`, `version`, `download_url`, `build_tier`, `attestation_checked_at`, `all_tags`, `dev_build`.
- [x] Resolve `icon_url` on every sync per the three-tier fallback (submitted `icon_path` → `icon.png` → `assets/icon.png` → null). Construct the raw.githubusercontent.com URL with the literal `/HEAD/` segment in place of a branch name — GitHub resolves this server-side; no API call to look up the plugin's default branch is needed.
- [x] Handle the "repo went private / release removed" edge case — mark the entry `unavailable` rather than silently dropping stale data.
- [x] Commit only if something actually changed (avoid empty commits / unnecessary Pages redeploys).
- [x] `download_count` is read from the release matching the entry's approved `tag` (asset matched by `download_url`), not `/releases/latest`. One `/releases?per_page=100` call per plugin feeds both `download_count` and `download_total` (see ARCHITECTURE §5.3).

## Phase 5 — Site (React + Vite + TypeScript + Tailwind)

**Goal**: a static site that reads `data/index.json` and renders a plugin list. No authentication required.

- [x] Vite + React + TypeScript project scaffold (served from the registry repo via GitHub Pages).
- [x] Tailwind CSS v3 configured with Axolotl Blue brand colors (`#084DE6`).
- [x] Fetch and render `data/index.json` (runtime fetch from registry repo).
- [x] Plugin list/grid view with search, category filter.
- [x] Plugin detail view with download button, badges.
- [x] UI component library: Button, Card, Badge, Spinner.
- [x] Dark/light theme with ThemeContext.
- [x] Responsive layout (mobile/tablet/desktop).
- [x] Deployed via GitHub Actions to GitHub Pages.

> **Note**: This is a read-only data viewer. No authentication is required — submission is done via fork+PR on GitHub.

> **Deployment note**: in the current test setup the site lives in its own repo (`poggit-alternative-test/poggit-alternative-test.github.io`, branch `main`), not in the registry repo, and fetches `data/index.json` at runtime. See the "Current test deployment" note in ARCHITECTURE §3.

## Phase 8 — Polish / hardening pass

- [x] Re-audit every workflow against architecture §6 (no direct `${{ }}` interpolation in `run:`, explicit `permissions:` blocks, no `pull_request_target` + fork execution).
- [x] Sanitize all externally-sourced text rendering (README/description) per §6.2.
- [x] Workflow fixes and comment cleanup (all issues resolved).

- [x] Add featured plugin monitor workflow (`featured-monitor.yml`).
  - Handles `featured` label changes on merged PRs
  - Enforces max 10 featured plugins (auto-unfeature oldest)
  - Uses GitHub API with SHA validation (no race conditions)
  - Retry logic with exponential backoff
  - Skips unavailable plugins

- [x] Add post-security-report workflow (`post-security-report.yml`).
  - Posts security analysis results as PR comment
  - Runs after validation workflow completes
  - Updates existing comment if re-run

### Phase 8 follow-up fixes (done after audit)

- [x] `featured-monitor.yml`: replaced the invalid `print(... >> open(...))` (a `TypeError`) with real `GITHUB_OUTPUT` writes; use the PR base branch instead of `github.ref_name` (`N/merge`) on `pull_request` events; gate every step on `is_featured_change` (a step-level `exit 0` does not stop later steps, so any label on a merged PR could set `featured`); pass `BRANCH` to the "Remove labels" step.
- [x] Site: README sanitization actually runs now (`rehype-sanitize` after `rehype-raw`; the old custom plugin only looked at `raw` nodes, which `rehype-raw` had already replaced). Removed `dompurify`.
- [x] Site: `preprocessAlerts` no longer rewrites `*`/`_` (it corrupted code) and skips fenced code blocks; README-relative links/images resolve against the plugin repo; per-plugin README state reset; version list no longer guesses `.phar` URLs for old tags.
- [x] Site: removed dead code (`Layout`, `PluginList`, `SearchBar`, `GitHubIcon`, mock data, `.env.example` with GitHub App IDs, CDN `marked`/`highlight.js` scripts); registry fetch is cached per visit; `tsc --noEmit` is clean.

### Known issues / follow-ups (NOT yet fixed — found in the audit)

`validate-pr.yml` / `post-security-report.yml` / `approve-pr.yml`:
- [ ] The submit permission check can only really pass when the PR author's login equals the repository owner: for anyone else the collaborators API answers 403 ("Must have push access to view collaborator permission") to the registry's token, which is treated as a warning, so collaborators and organization members are not verified. It also compares against `push`, a value that API never returns (it returns `write`). Decide how submissions should prove control of a repository (the same limitation shaped ARCHITECTURE §5.6).
- [ ] Permission check is bypassed for repos that are forks (the `is_fork and parent` branch allows them without owner/collaborator verification), and a 403 from the collaborator API is only a warning.
- [ ] §7 rejection is not enforced: missing `plugin.yml`, no stable release, or no `.phar` only emit annotations (no `exit 1`); `approve-pr` then fails *after* the PR is already merged.
- [ ] §6.3 violations: `${{ steps.*.outputs.* }}` is interpolated into `run:` (files list, and `plugin_repo` taken from the submitter's YAML without the regex check); `$FILE` is expanded into Python source via an unquoted heredoc; workflow-level `permissions` include unused `security-events: write` and `id-token: write`.
- [ ] The security report is produced by a workflow a fork PR can modify (`pull_request` uses the PR's own workflow file), so `security-report.json` can be forged; for fork PRs `workflow_run.pull_requests` is usually empty, so the comment may never post. Treat the report as advisory; the human review gate is the only real control.
- [ ] `approve-pr` does not re-run the permission check or the Semgrep scan despite Phase 3 saying it re-runs the Phase 2 checks; re-submission does not update `name` (it now updates `category`, `extra_categories` and `subcategories`, Phase 10).
- [ ] `sync-index` marks entries `unavailable` on transient API errors (rate limit / 5xx), and its result order changes every run (`as_completed`), causing noisy diffs. `sync-index`, `approve-pr` and `featured-monitor` all push to `data/index.json` without rebasing.
- [ ] `download_total` sums all stable releases instead of only the tags in `all_tags` (ARCHITECTURE §5.3 says "submitted"); `approve-pr` excludes `nightly` tags from it while `sync-index` does not.
- [ ] `schema/plugin-entry.schema.json` is not used by any workflow (`build_tier` is now `verified` or `unverified` only: the stale `null` is gone).
- [ ] ARCHITECTURE §6.5 said attestation is re-verified on every sync while §2 forbids sync from changing `build_tier`; resolved in §5.4 (digest comparison, downgrade-only), to be implemented in Phase 9.
- [ ] `featured-monitor` on `pull_request` events from forks gets a read-only token; the label path may still fail with 403 (needs a design decision, e.g. maintainer-triggered `workflow_dispatch`).

Site:
- [ ] "Last Synced" on the About page is the newest `last_synced_at` in the index, i.e. the last *change*, because sync only commits when something changed.
- [ ] Styling is mostly inline `style={{}}` + CSS variables, not Tailwind classes as the stack decision says.
- [ ] `axolotl-pm/pmmp-plugin-actions` is referenced by the site (`ACTIONS_REPO_URL`) and the workflows (signer) — decide when to move/copy it to the final org.

## Phase 9 — Release integrity (immutable releases + asset digest)

**Goal**: "Verified build" means the reviewed `.phar` cannot be swapped later. Design: ARCHITECTURE §5.4. Re-read §6 (security model) before touching any workflow here.

- [x] Schema: add `attested`, `immutable`, `asset_digest`, `unavailable_reason` to `schema/plugin-entry.schema.json` (optional/nullable so existing entries stay valid; fix `build_tier` `type`/`enum` while there).
- [x] `validate-pr.yml` / `post-security-report.yml`: show `attested`, `immutable` and the digest in the report; tell the submitter when a release is mutable and how to enable immutable releases.
- [x] `approve-pr.yml`: store `immutable`, `attested`, `asset_digest` (sha256 of the downloaded `.phar`, cross-checked with the API `digest` when present); `immutable` is true only when the API boolean is true **and** `gh release verify-asset` passes; `build_tier = verified` only when `attested` and `immutable` are both true; mutable releases are still accepted as unverified.
- [x] `sync-index.yml`: compare the approved asset's `digest` and `immutable`; on mismatch set `unavailable: true` + `unavailable_reason: "asset-changed"`; never raise a badge; list assets without a `digest` in the log.
- [x] Backfill workflow for entries approved before this phase (`backfill-integrity.yml` + `scripts/backfill_integrity.py`: maintainer-triggered, dry run by default, no automatic upgrade).
- [ ] Site: badge/detail text that says why a plugin is unverified, and the unavailable reason (`StatusBadge`, plugin detail).
- [x] Docs: `CONTRIBUTING.md` section on enabling immutable releases.
- [ ] Coordinate the draft → upload → publish flow in `axolotl-pm/pmmp-plugin-actions` (separate repo; without it, plugins built by that action cannot reach "Verified build" on an immutable repo).

## Phase 10 — Subcategories and `taxonomy.json`

**Goal**: plugins have a main category, up to 2 extra categories and up to 5 subcategories, categories and subcategories live in one file, and `/plugins` can filter by them. Design: ARCHITECTURE §5.5. Re-read §6 before touching any workflow here (the taxonomy must be read from the base branch, never from the PR head).

- [ ] `data/taxonomy.json`: all categories (existing 10 + `content`) with their subcategories; reviewed by the owner before anything depends on it.
- [x] Schema: `category` becomes an id pattern instead of an `enum`; add `extra_categories` (array of id patterns, `maxItems: 2`, `uniqueItems`) and `subcategories` (`maxItems: 5`, `uniqueItems`). Add a consistency check for `taxonomy.json` (unique ids, valid shape) that runs on PRs touching it.
- [x] `validate-pr.yml`: read the taxonomy from the base branch via the Contents API, validate `category` / `extra_categories` / `subcategories` (membership, limits, no duplicates, each subcategory belongs to a chosen category), reject with the list of valid ids. Remove the hard-coded `VALID_CATEGORIES`.
- [x] `approve-pr.yml`: validate again against the base-branch taxonomy; write `category`, `extra_categories` and `subcategories` for new entries **and on re-submission**; remove the hard-coded list.
- [x] Docs: `CONTRIBUTING.md` and `submissions/README.md` describe `extra_categories` and `subcategories` and point to `data/taxonomy.json` instead of copying the category table.
- [x] Site: fetch and cache `taxonomy.json`; `PluginEntry.extra_categories` / `subcategories`; `/plugins` category (main or extra) → subcategory chips with `?sub=` (all must match); category and subcategory links on the plugin page; graceful fallback when the taxonomy cannot be fetched; mock data with subcategories.

## Phase 11 — Removing a plugin (unsubmit)

**Goal**: an author, or a maintainer, can take a plugin out of the registry through a fork + PR, with a maintainer's `approved` label. Design: ARCHITECTURE §5.6. Re-read §6 before touching any workflow here.

- [x] Shared logic in `scripts/removal.py` (parse and check a request: strict `owner/repo`, `reason` limits, entry exists, requester classification, commit message) with unit tests in `tests/`.
- [x] `validate-removal.yml` on PRs that touch `removals/`: exactly one request file and nothing else in the PR; the entry exists; classify the requester (`owner` or `needs-confirmation`, never an error); clear error messages. It takes `scripts/removal.py` and `data/index.json` from the base branch, not from the PR.
- [x] `approve-removal.yml` (after `auto-approve`, `workflow_run` + `workflow_dispatch` with a PR number): re-check everything from the merged PR, remove the entry from `data/index.json`, delete the request file, commit with the reason flattened to one line; `contents: write` only in the write job.
- [x] Docs: `removals/README.md` (format) and a "Removing your plugin" section in `CONTRIBUTING.md`.
- [x] Check that `approve-pr` and `validate-pr` stay harmless for a removal PR (no submission file to process). Checked: `approve-pr`'s processing step leaves `data/index.json` byte-identical when there is no submission file (so it cannot overwrite a removal that lands at the same time); `validate-pr` skips every step after "Not a plugin submission" (read from its `if:` conditions, not run on GitHub).

## Phase 12 — Repository identity (`repo_id`: renames and name reuse)

**Goal**: a renamed or transferred repository is followed automatically, and a stranger taking over an old name cannot replace an approved plugin. Design: ARCHITECTURE §5.7. Re-read §6 before touching any workflow here; this phase changes the "sync never modifies `download_url`" rule in a scoped way.

- [x] Schema: `repo_id` (integer, minimum 1, optional) and `repo-changed` in the `unavailable_reason` enum.
- [x] `approve-pr.yml`: record `repo_id` (the repository info is already fetched for fork detection); match an existing entry by `repo_id` then `id` (so a renamed repository updates the entry instead of duplicating it); reject the same `id` with a different `repo_id`.
- [x] `validate-pr.yml`: the same two messages, using the base branch's index.
- [x] `sync-index.yml`: look up by `repo_id`; follow a rename (`repo_url`, and `download_url` only if the asset's digest still matches); 404 -> `repo-missing`; for entries without `repo_id`, `created_at` after `approved_at` -> `repo-changed`.
- [x] Backfill: record `repo_id` for old entries, refusing when the repository was created after approval.
- [x] `scripts/removal.py`: find an entry by `id` or by the current `repo_url`; decide who owns the repository from `repo_id`, not from the name typed (found while doing this: an account rename lets a newcomer pass "login equals owner in the URL").
- [ ] Site: use `repo_url` (never `id`) for the GitHub link, the releases link, the README and the icon; show the `repo-changed` reason; mock data with a renamed repository.
- [x] Docs: a short "Renaming your repository" section in `CONTRIBUTING.md`.

## Phase 13 — Three badges: Verified, Attested, Unverified

**Goal**: a plugin whose `.phar` has a valid attestation but whose release is mutable is labelled "Attested build", not "Unverified"; "Verified build" keeps meaning the full guarantee. Design: ARCHITECTURE §2 and §5.4 ("What each badge promises"). Re-read §6 before touching any workflow here.

- [x] Schema: `build_tier` enum becomes `verified`, `attested`, `unverified` (no `null`).
- [x] `approve-pr.yml`: `verified` when attested and immutable, `attested` when only attested, else `unverified`.
- [x] `scripts/backfill_integrity.py`: downgrade order verified -> attested -> unverified (an entry stored as `verified` without both conditions becomes `attested`, or `unverified` if the attestation no longer verifies); never raise a tier; update its tests.
- [x] `validate-pr.yml` and `post-security-report.yml`: the message and the report line say which badge the submitter will get and what is missing for the next one.
- [x] `sync-index.yml`: no logic change (it never touches the tier); check that comments and the `asset-changed` behaviour read correctly for "Attested".
- [x] Site: `effectiveTier` returns three tiers (a stored `verified` without `immutable === true` shows as Attested); a badge variant for Attested; the plugin page text for Attested says the file can still be replaced, that the registry checks every 6 hours and pulls the plugin if it changes, and shows how long ago it was last checked (`last_synced_at`); About page; mock data covering all three.
- [x] Docs: the "Build tiers" table in `CONTRIBUTING.md`, the "Immutable releases" section (what you get without it), and the `submissions/` text if it mentions the badges.

---

## Explicitly out of scope for this roadmap

- Any form of authentication / login (submission is via fork+PR only)
- Any external service beyond GitHub
- Anything listed in architecture §9 (non-goals)