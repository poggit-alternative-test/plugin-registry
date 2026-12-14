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
- [ ] Permission check is bypassed for repos that are forks (the `is_fork and parent` branch allows them without owner/collaborator verification), and a 403 from the collaborator API is only a warning.
- [ ] §7 rejection is not enforced: missing `plugin.yml`, no stable release, or no `.phar` only emit annotations (no `exit 1`); `approve-pr` then fails *after* the PR is already merged.
- [ ] §6.3 violations: `${{ steps.*.outputs.* }}` is interpolated into `run:` (files list, and `plugin_repo` taken from the submitter's YAML without the regex check); `$FILE` is expanded into Python source via an unquoted heredoc; workflow-level `permissions` include unused `security-events: write` and `id-token: write`.
- [ ] The security report is produced by a workflow a fork PR can modify (`pull_request` uses the PR's own workflow file), so `security-report.json` can be forged; for fork PRs `workflow_run.pull_requests` is usually empty, so the comment may never post. Treat the report as advisory; the human review gate is the only real control.
- [ ] `approve-pr` does not re-run the permission check or the Semgrep scan despite Phase 3 saying it re-runs the Phase 2 checks; re-submission does not update `name`/`category`.
- [ ] `sync-index` marks entries `unavailable` on transient API errors (rate limit / 5xx), and its result order changes every run (`as_completed`), causing noisy diffs. `sync-index`, `approve-pr` and `featured-monitor` all push to `data/index.json` without rebasing.
- [ ] `download_total` sums all stable releases instead of only the tags in `all_tags` (ARCHITECTURE §5.3 says "submitted"); `approve-pr` excludes `nightly` tags from it while `sync-index` does not.
- [ ] `schema/plugin-entry.schema.json` is not used by any workflow, and `build_tier` is declared `type: string` while its `enum` allows `null` (covered by Phase 9).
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

---

## Explicitly out of scope for this roadmap

- Any form of authentication / login (submission is via fork+PR only)
- Any external service beyond GitHub
- Anything listed in architecture §9 (non-goals)