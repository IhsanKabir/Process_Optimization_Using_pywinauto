# Travelport Automation — Roadmap

Tracks work that is agreed on but deliberately deferred to future sessions. Items here are
**not** speculative wish-lists — each one has been discussed, scoped, and pushed out on
purpose so the current release can ship.

---

## Deferred — Feedback, Accounts, and Tiers

> **Ground truth (2026-04-23 live-infra discovery):** Earlier revisions of this plan
> asked "which collector?" and "which identity provider?" Both are already answered by
> shipped infrastructure this file hadn't caught up to. Read this block first; every
> item below depends on it.

### Infrastructure that actually exists (verified 2026-04-23)

**Two repos, three deploys:**

| Repo / branch | Deploys to | Notes |
| --- | --- | --- |
| `IhsanKabir/Process_Optimization_Using_pywinauto` (this repo) → `main` | GitHub Releases (`TravelportAuto.exe`) | Desktop build via `build_app.ps1`. Latest live: `1.4.0` (2026-04-13). |
| `IhsanKabir/Aviation-Inventory-Pricing-Intelligence-Using-CatBoost-LightGBM-MLP` → `master` | **Cloud Run API + Vercel web** | Live backend + web UI. This is the only branch that ships. |
| Same repo → `main` | **Nothing. Orphaned.** | Force-push target of `.github/workflows/mirror-aviation-web.yml` in this repo. Has no runnable app; deploy workflows only trigger on `master`. |

**Live URLs (verified by curl 2026-04-23):**

- Web: `https://aviation-inventory-pricing-intellig.vercel.app` — `deploy-web-vercel.yml` on push to public repo's `master`
- API: `https://aero-pulse-api-591603094460.asia-south1.run.app` — `deploy-api-cloud-run.yml` on push to public repo's `master`. Service: `aero-pulse-api`, region `asia-south1`, GCP project `aeropulseintelligence`, dataset `aviation_intel`. Last successful deploy 2026-04-13T12:24Z.

**OpenAPI endpoints already live (from `/openapi.json` on 2026-04-23):**

- `/health`
- `/gds/*` — `changes`, `changes/summary`, `fares`, `fares/history`, `runs`, `runs/latest`, `taxes`, `taxes/{airport_code}`
- `/api/v1/meta/airlines`, `/api/v1/meta/routes`
- `/api/v1/reporting/*` — 13 endpoints covering current-snapshot, change-dashboard, change-events, forecasting, penalties, taxes, route-monitor-matrix, export.xlsx, cycles, etc.
- `/api/v1/user-auth/login`, `/register`, `/me`, `/oauth-login`, `/logout`
- `/api/v1/access-requests`, `/api/v1/access-requests/{request_id}`

### What's actually broken

1. **Mirror-to-deploy pipeline is disconnected.** [`.github/workflows/mirror-aviation-web.yml`](.github/workflows/mirror-aviation-web.yml) force-pushes the `aviation_web_integration/**` subtree from this repo's `main` → public repo's `main`. But **nothing deploys from `main`** on the public repo. Verified:
    - [`aviation_web_integration/apps/api/app/routers/travelport_feedback.py`](aviation_web_integration/apps/api/app/routers/travelport_feedback.py) + [`repositories/travelport_feedback.py`](aviation_web_integration/apps/api/app/repositories/travelport_feedback.py) exist on `main` but **not on `master`**.
    - [`aviation_web_integration/apps/api/main_patch.py`](aviation_web_integration/apps/api/main_patch.py) says "add these two lines to `apps/api/app/main.py`" — they are **not** in `master`'s `main.py` (verified: only `gds_router` is registered there).
    - `POST https://aero-pulse-api-.../travelport-agent/feedback` → **404** (verified by curl).
    - Same pattern for web: `aviation_web_integration/apps/web/app/downloads/page.tsx` exists on `main` but the live site deploys its own `apps/web/app/downloads/page.tsx` from `master`. Mirrored edits never reach users.
2. **No `DEFAULT_API_BASE_URL`.** [feedback_client.py:69-74](feedback_client.py#L69-L74) raises `FeedbackSubmissionError("Feedback delivery is not configured on this machine yet...")` when empty. [agent_config.py:54-60](agent_config.py#L54-L60) resolves from env → JSON → `""`. Every field install without the env var set fails loudly on the first feedback submit.
3. **Desktop client doesn't use the existing auth endpoints.** [feedback_client.py](feedback_client.py) sends `Authorization: Bearer <device_token>` only. No sign-in flow, no keyring, no use of `/api/v1/user-auth/login`. Feedback rows cannot be attributed to a real user.

### Decisions already made by deployed code (do not re-debate)

- **Collector:** FastAPI + BigQuery on Cloud Run. Live. C1 (GitHub/Linear proxy) from earlier revisions is off the table — choosing it means abandoning a live service + mirror + web app.
- **Identity backend:** `/api/v1/user-auth/*` on the deployed API. The old "Option A paste-token / B Google OAuth / C Keycloak" decision is obsolete — the server already does email/password + Google OAuth. Desktop work is client integration, not provider choice.
- **Storage:** BigQuery (`aeropulseintelligence:aviation_intel`). Not Postgres. Swapping would be a rewrite; don't.

**What still needs a product decision (and only this):** whether paid tiers ship now
or are deferred pending demand evidence. See Item 3.

---

### 1. Fix the feedback channel

**Status:** ✅ Fully shipped (2026-04-25).

---

### 2. Login / user identity

**Status:** ✅ Fully shipped (steps 2.1–2.3, 2.4, 2.5–2.6, 2.8 — 2026-04-25).

**What changed:** The old plan asked "Option A paste-token, Option B Google OAuth, or Option C Keycloak?" Moot. The deployed API already exposes email/password (`/register`, `/login`, `/me`, `/logout`) and Google OAuth (`/oauth-login`). There's also `/api/v1/access-requests`, implying a web-side approval workflow already exists.

**Goal:** Desktop GUI uses the same account the user uses on the web. Every desktop network call that can be attributed carries `Authorization: Bearer <user_token>`.

**Open question for whoever picks this up (5-minute check):** Does `POST /api/v1/user-auth/login` return a bearer token in the body, or set a session cookie? Read `apps/api/app/routers/user_auth.py` (or wherever) on the public repo's `master` branch to confirm the contract. This decides whether desktop stores a long-lived JWT in keyring or manages a cookie jar. Both work, but they shape the client code differently.

**Work (assumes bearer token; adapt 2.1/2.5 if it's cookies):**

| Step | Where | Change |
| --- | --- | --- |
| 2.1 | This repo — new `auth_manager.py` | Wrap `keyring`. Functions: `save_token(token: str)`, `get_token() -> str \| None`, `clear_token()`. Service name: `"TravelportAuto"`, username: `"user_token"`. |
| 2.2 | This repo — [TravelportAuto.spec](TravelportAuto.spec) | Add `'keyring.backends.Windows'` and `'win32ctypes.pywin32.pywintypes'` to `hiddenimports`. **Packaging risk verified:** without these, `keyring` silently uses in-memory backend in the exe and tokens do not persist across runs. |
| 2.3 | This repo — [gui.py](gui.py) | First-run dialog: email + password fields, button → `POST /api/v1/user-auth/login`. On success, save token to keyring. On 401, show server message. Show current user (from `/me`) in status bar. Menu: "Sign out" clears keyring. |
| 2.4 | This repo — [gui.py](gui.py) | "Sign in with Google" button → open browser to `/api/v1/user-auth/oauth-login`, poll or receive redirect for token. Can be deferred to a follow-up if email/password suffices for beta. |
| 2.5 | This repo — [main.py](main.py) CLI | `--user-token` flag > keyring > `TRAVELPORT_USER_TOKEN` env var. Exit 2 with clear message if still missing for commands that need auth. Commands that don't need auth (e.g. local parse-only) keep working anonymous. |
| 2.6 | This repo — [feedback_client.py](feedback_client.py) | Prefer user token over device token when keyring has one. `Authorization: Bearer <user_token>`. Keep `device_id` in payload for telemetry continuity. |
| 2.7 | Public repo `master` | Confirm a "revoke token" admin action exists (CLI or dashboard) so leaked tokens can be killed. Tokens should carry `jti` and be revocable server-side. If missing, add it. |
| 2.8 | Tests — this repo | `auth_manager` roundtrip (mock `keyring`); CLI `--user-token` precedence; GUI login error-paths (401, 5xx, network); feedback falls back to device token when keyring empty; revoked-token returns 401. |

**Why deferred:** Ships after Item 1 so feedback submissions already carry user headers the day auth lands. No external blocker.

---

### 3. Pricing tiers + free tier

**Status:** Deferred — **still blocked on demand validation**. Unchanged.

**Top-level challenge:** Is there evidence of willingness-to-pay? If not, piggy-back usage fields onto the Item 1 feedback payload (routes/day, FTAX airports/day, penalty runs/day), let it run a quarter, then decide tiers with real data. Everything below assumes demand is validated.

**What's planned (if validated):**

- **Free tier:** Some limit (e.g., N routes per day or N currency pulls per day).
- **Paid tiers:** Higher quotas, priority support, possibly premium sheets (penalties, tax reports).

**Auth provider is no longer a blocker** — `/api/v1/user-auth/*` is the identity layer. What still blocks:

- Free-tier cap: "N routes/day"? "N FTAX airports/day"? "Fares only; no penalty/tax sheets"?
- Paid mechanism: flat subscription, metered, or **license keys**?
- Quota boundary: soft-warn + upgrade prompt, or hard-block **new runs only** (never abort in-flight — see risk)?

**Work (license-key path recommended for a 1–100 user niche):**

| Step | Where | Change |
| --- | --- | --- |
| 3.1 | Public repo `master` | `licenses` table (BigQuery or whichever relational store `user-auth` already uses — check first). Columns: `user_id`, `plan`, `valid_until`, `device_limit`, `status`. |
| 3.2 | Public repo `master` | `GET /api/v1/entitlements` — returns signed JWT (`{plan, quotas, exp=24h}`). Desktop caches until `exp`. |
| 3.3 | Public repo `master` | `POST /api/v1/usage` — batched counter uploads from desktop. |
| 3.4 | This repo — new `entitlement_client.py` | Cache signed JWT. Verify signature locally (public key bundled in exe); no network on hot path. Refresh when `exp - now < 1h`. |
| 3.5 | This repo — [main.py](main.py) orchestrator | Before each **run** (not each op): `can_start_run(expected_metric_count)`. **Do not abort mid-run** — partial Excel files corrupt workflow. |
| 3.6 | This repo — [gui.py](gui.py) | Status bar "Pro · 37 / 50 routes today". Menu "Enter license key" / "Upgrade plan" opens browser. |
| 3.7 | Public repo | Anti-tamper: signed JWT with server private key; client verifies with public key. Server returns 429 on exhaustion. |
| 3.8 | Tests | Signed JWT verify/reject; cached entitlement survives offline up to `exp`; block-new-run-on-exhaustion (not mid-run); batch usage upload retries. |

**Risks that shaped this plan (unchanged):**

- **Hard-block mid-run corrupts Excel output.** 3.5 gates at run-start only.
- **Per-op revalidation fails on flaky networks.** Signed JWT with 24h offline grace avoids the churn.
- **Stripe is ~2 sprints of webhooks/idempotency/tax.** License keys skip all of that; fit the 1–100 user niche.

**Why deferred:** Product decision (demand evidence) outside the code.

---

### Recommended sequence (revised 2026-04-25)

**Items 1, 2, and 6 are fully shipped.**

**Step 0 (one question):** Is paid-tier demand validated?

- **Not validated** → Let usage telemetry run a quarter (already piggybacking on feedback
  payloads). Revisit Item 3 when there is evidence of willingness-to-pay.
- **Validated** → Item 3, sequentially: entitlements endpoint, usage batching, run-start
  gating. No Stripe; license-key path recommended for 1–100 user niche.

**Item 1.10 done:** Alert policy `618920956491326622` is live in Cloud Monitoring.

---

### 6. Auto-generate downloads page from GitHub Releases

**Status:** ✅ Fully shipped (2026-04-25).

**What's broken:** The live downloads page at `https://aviation-inventory-pricing-intellig.vercel.app/downloads` is served from the public repo's `master` branch at `apps/web/app/downloads/page.tsx`. It contains a hardcoded `RELEASES: Release[]` array (12 entries as of 2026-04-13, last manual update v1.3.8). GitHub Releases on the desktop repo `IhsanKabir/Process_Optimization_Using_pywinauto` already has newer tags (`1.3.9`, `1.4.0`) — the page is stale within hours of every release.

**Hard prerequisite:** Edit on the **public repo's `master` branch**, not this repo's `aviation_web_integration/`. The mirror pipeline is orphaned (see Ground truth block) — edits to the subtree copy do not reach the live site.

**Options:**

- **(a) Server-side fetch at build/revalidate time (recommended).** Convert `downloads/page.tsx` to an async server component. Fetch `https://api.github.com/repos/IhsanKabir/Process_Optimization_Using_pywinauto/releases?per_page=30` with `{ next: { revalidate: 3600 } }`. ISR refreshes hourly; Vercel's edge cache absorbs traffic; no GitHub token needed (60 req/hr/IP anonymous is ample). ~30 lines of code, no workflow plumbing.
- (b) GitHub Action triggered by `release` event on this repo, opens a PR against public repo's `master` rewriting the `RELEASES` array. Heavier infra, no runtime benefit.

**Edge cases to handle:**

- Release with no `.exe` asset → `exe_url: null` (the existing `Release` type already allows this).
- Filter out `draft: true`; optionally filter `prerelease: true`.
- Derive `label: "Latest"` from the first non-prerelease, non-draft entry.
- Fall back to the hardcoded `RELEASES` array if the fetch throws (network issue during build).

**Post-ship follow-up (2026-04-25):** v1.5.1 was the first release served live via the
GitHub API. The asset was uploaded as a `.zip` (not `.exe`), so the `parseGitHubReleases`
finder returned `null` and the page showed "Download coming soon". Fixed by widening the
`find` predicate to accept both `.endsWith(".exe")` and `.endsWith(".zip")`. Committed
`eccfc46` to public repo `master` — Vercel redeployed automatically. ISR cache revalidates
within 1 hour; `?_vercel_no_cache=1` forces an immediate fresh render.

---

### 4. Click reliability across PCs and screen sizes

**Status:** ✅ Shipped.

**Root cause:** `LINE_HEIGHT=20` and `D_BUTTON_X_RATIO=0.855` were hardcoded absolute values measured on one machine. On a bigger screen / different DPI the terminal renders at a larger line height — by line 7 the click Y was already ~28px off, outside the ±9px fan-out. Affected D button, More Fares/Flights, BDT Fare Exists, and Penalty clicks.

**What was shipped:**

Phase A — Calibration infrastructure (`calibration.py`)

- Reads Windows system DPI at startup.  **Correction (post-test):** DPI scaling was removed from `compute_line_height` — the 20 px baseline was already measured in physical pixels (exe manifest sets `PerMonitorV2`), so scaling it by DPI double-counted. The empirical baseline of 20 px is correct across DPI scales; Phase C delta learning handles any per-machine deviation.
- Also added `SetProcessDpiAwareness(2)` at the top of `gui.py` and `main.py` (before any window creation) so source-level runs match the compiled-exe manifest.  Removed a stale late call to `SetProcessDpiAwareness(1)` that fired after `tk.Tk()` (too late to have any effect).
- Persists to `%APPDATA%\TravelportAuto\calibration.json`; loaded by `SmartpointAutomation.__init__` into `self._line_height` and `self._content_top_padding`.
- All 5 `LINE_HEIGHT` calculation sites in `smartpoint_automation.py` now use the calibrated value.
- **Recalibrate button** added to the GUI bottom bar — resets to baseline and confirms the new line height.

Phase B — Landmark-anchored clicks (no more hardcoded ratios)

- `_find_d_char_column`: finds the rightmost standalone `D` in the right 30% of the `+TQ`/`BOOK` line; passes `char_idx` to `_text_line_to_pixel`. Falls back to `D_BUTTON_X_RATIO` only if char detection fails.
- `_find_link_char_column`: reusable helper for any regex-matched link; used for BDT Fare Exists and More Fares — both now click at the actual text character column.

Phase C — Self-correcting delta accumulation

- `record_click_delta` in `calibration.py`: rolling 50-entry history of Y offsets used on successful retries. When the average drifts > 0.5px, nudges `line_height` by ±1px and marks source as `"learned"`. Saved to JSON on every successful non-zero-offset click (D button and More Fares sites).

**History:**

- D clicks worked on dev machine; failed on larger screen — clicked close but not on target. See screenshot: `d OPTION CLICK.png`.
- Post-ship: DPI-scaling overcorrected (25 px at 125% DPI) causing clicks to land ~2 lines below. Fixed by removing DPI scaling — baseline 20 px physical is correct on all tested machines.

**Current unpushed review (2026-04-20):**

- `smartpoint_automation.py:2235` still logs `x_ratio` after the retry loop was refactored to iterate `x_positions`. If the first BDT Currency Fare click misses, that debug line raises `NameError`, aborting the retry fan-out and making the roadmap-4 fix appear flaky on harder machines.
- The newer fail-safe hardening also exposed a bounds-assumption bug in `_get_terminal_focus_point`: the clamp uses `rect.right` / `rect.bottom` directly even when the fallback rect path only guaranteed `left` / `top` plus derived width/height. In the current local full-suite run this shows up as 4 regressions in `tests/test_smartpoint_automation.py`.
- The separate FTAX global-airport search changes are not the main blocker for roadmap 4. They pass in the repo `.venv`; the remaining follow-up there is packaging discipline so `airportsdata` stays installed and bundled in the exe.

**Solution options considered:**

1. Surgical patch
   - Replace the stale `x_ratio` reference with the actual clicked X coordinate.
   - Normalize fallback rect bounds once inside `_get_terminal_focus_point` before clamping.
   - Update the clipboard-focus tests to match the intentional `_safe_focus_click` path.
   - Lowest risk and the fastest way to restore confidence in the roadmap-4 changes.
2. Broader hardening refactor
   - Extract a shared rect-normalization helper and a single focus-click abstraction.
   - Add dedicated regression tests for "first click misses, retry succeeds" and for rects missing `right`/`bottom`.
   - Cleaner long term, but wider change surface than needed for the current blocker.

**Recommended updated plan:**

- Take the surgical patch first; do not expand roadmap-4 behavior again until the current automation suite is green.
- Fix the stale variable in `click_currency_link` and re-run the BDT Currency Fare retry path.
- Make `_get_terminal_focus_point` clamp from normalized bounds (`left/top/right/bottom`) rather than raw rect attributes.
- Update/add focused tests for:
  - currency-link retry after an initial miss;
  - fallback rects that lack `right`/`bottom`;
  - the `_safe_focus_click` path introduced by the fail-safe fix.
- Re-run `.venv\Scripts\python.exe -m pytest -q -o addopts=''` and keep the suite green before packaging.
- Smoke-test the packaged exe on at least two display setups (100% and 125% DPI, different resolutions) before pushing.

**Live follow-up (2026-04-20 11:47):**

- `fs_debug.log` confirms the pricing row text is stable and still renders `D  R` at the far right of the `BOOK/+TQ` line, so the parser is not losing the landmark.
- The runtime log still shows the first D click opening a repriced `PRICING OPTIONS` screen instead of the tax breakdown, which matches the live symptom that the click can land on `R` even when the detected `D` column is correct.
- The current follow-up patch now chooses the more conservative of the ratio-based X and the character-based X (with a larger left bias derived from terminal character width), and it keeps probing the next offsets when Smartpoint returns to another pricing screen instead of aborting after the first miss.

**Next live verification:**

- Re-run the same case and inspect the fresh `run_*.log` for the new `using x=...` D-click line and multiple offset attempts.
- If the screen still reprices instead of opening the tax breakdown, tune the left bias from the logged `char_x`, `ratio_x`, and `using x` values rather than changing the line-height calibration again.

---

### 5. FTAX extraction crash — PyAutoGUI fail-safe

**Status:** ✅ Shipped.

**Root cause:** `_copy_terminal_text` called `pyautogui.click(x=safe_x, y=safe_y)` for terminal focus. When the Smartpoint window was positioned near the physical top-left corner of a monitor (common on multi-monitor setups), `_get_terminal_focus_point` returned coords near `(0, 0)` — pyautogui's fail-safe fired and crashed the entire run.

**What was shipped:**

Part A — Clamped focus point in `_get_terminal_focus_point`

- Result is now clamped to at least 5px inside the terminal rect bounds on all sides. Logs a debug message whenever clamping was needed.

Part B — `_safe_focus_click` helper (eliminates fail-safe path)

- All three focus-only clicks in `_copy_terminal_text` replaced with `self._safe_focus_click(x, y)`, which uses `_pw_mouse.click` (pywinauto / Win32 SendInput) directly — no pyautogui, no fail-safe check.

Part C — One-shot retry on `FailSafeException`

- The entire focus+copy block in `_copy_terminal_text` is wrapped in `try/except`. If a `FailSafeException` still reaches it, it logs a warning, re-fetches the rect, retries once via `_safe_focus_click`, and returns `""` on second failure instead of crashing the run.

**History:**

```text
pyautogui.FailSafeException: PyAutoGUI fail-safe triggered from mouse moving to a corner of the screen.
  File "smartpoint_automation.py", line 1459, in run_ftax_command
  File "smartpoint_automation.py", line 790, in _wait_for_response
  File "smartpoint_automation.py", line 675, in _copy_terminal_text
```

---

## Current session — shipped items (not deferred)

These are done and live on `main` so the next reader knows not to re-open them:

- **v1.5.38 (2026-12-15):** connecting to Smartpoint first finds its window by
  title with plain Win32 calls (`window_finder.py`, `InternalGetWindowText`) and
  attaches by handle. The UI Automation title search asked every window for its
  name, so one frozen program ("Not Responding") made the connect take 91 s and
  later steps crawl; the title scan takes ~0.04 s and the attach ~0.2 s. The old
  UI Automation strategies still run if no title matches.
- **v1.5.37 (2026-12-15):** the Previous Rates file for Currency Rate mode is read
  block by block: a sheet laid out like the Currency Rate report ("Current Date"
  in A-B, "Previous Date" in D-E) used to give "No valid rates found" because
  only A-B was read. The block dated the previous day wins, else the first block
  with rates (`currency_archive._read_xlsx_rates`). A run that stops on an error
  now shows "✗ Stopped: <reason>" and a pop-up instead of "Finished".
- **v1.5.36 (2026-11-23):** the gross-check note names the date FS priced
  ("FS priced I for 02DEC at BDT 57,118; today's I fare gives BDT 43,528"): the
  report's fares are FD's for travel today, FS prices ~30 days out, and the 15
  warnings left on 2026-11-02 were all fares for 02DEC that matched no FD class
  (seasonal), not report errors. A return route with no fares no longer marks
  its outbound table "INCOMPLETE" (BS ZYL-DOH); that table shows no RT Gross.
- **v1.5.35 (2026-11-23) — custom FS dates:** `--fs-dates` / the GUI "FS dates"
  field replaces the built-in FS schedule (30-36 and 90-96 days out) with the
  user's dates, for airlines whose tax/YQ/YR/Q details only price on other days.
  Accepts `15DEC..22DEC`, `2026-12-15..2026-12-22`, `+45..+50`, comma-separated;
  rejects past dates, >331 days ahead, and >60 dates (`fs_dates.py`).
- **v1.5.34 (2026-11-02):** Re-run missing updates the original report (below);
  the gross check finds the priced class by fare basis, not the first segment's
  booking class (SV MED-DAC books B but prices QAOTSAB4, the Q fare); a return
  route Smartpoint showed no fares for (BS DOH-ZYL) is no longer listed for
  re-run, and the hidden `_run_info` remembers it (`no_fares`) across re-runs.
- **Re-run missing updates the original report (2026-10-08):** every fare report
  keeps its route list and change markers as JSON in a very hidden `_run_info`
  sheet (`report_run_info.py`). The GUI passes `--update-report <xlsx>`; the run
  loads that report's routes from `data/raw` (any age; an `_FS.txt` older than
  its FD is ignored as left over from an earlier run), rewrites the same file
  after copying it to `data/reports/backup/`, and keeps the original markers
  except for re-run routes whose fares moved. Falls back to a new report when
  the original is open in Excel, predates `_run_info`, or a route's saved screen
  is missing.
- **v1.5.33 (2026-10-08):** removed the post-copy deselect click from v1.5.32; it
  moved Smartpoint's typing cursor so the next command was typed into the old
  output (`RATEFZSGBP1BDT` -> INVALID INPUT). Only Escape remains after a copy.

- **Weakness fixes after v1.5.31 (2026-10-07):**
  - D-click on a teal theme failed: Escape does not clear the Ctrl+A highlight
    (now a safe click deselects after every copy), a green "@" connection marker
    looked like «BOOK» (the green link must start the row), and "D" split into two
    strokes at a larger font (pieces joined by ~half a character; the deselect
    click was removed again in v1.5.33). Fixture:
    `tests/fixtures/fs_highlighted_teal.png`. Live re-test SQ JFK-DAC: first click.
  - Gross check: the parser records the priced class/fare basis; each table notes
    "check: FS priced X at BDT n, report gives BDT m" when its gross for that class
    is >1% off Smartpoint's TOT (13 of 115 captures).
  - FD/FS currency mismatch (TG BKK-DAC THB vs USD) converts with the same day's
    rate for the FD currency from another route instead of flagging.
  - Re-run/Resume merged routes are not recorded to the DB/BigQuery again.
  - Fares are numbers with "#,##0" formats (change markers in the format).
  - pyflakes 42 -> 0 and blocking in CI; black's "data" exclude also skipped
    database.py (now "data/").
  - Still open: RT Q is the one-way Q (exact needs an RT FS search per route);
    main() / click_d_button / report writer remain very large; GUI and main.py
    coverage ~11-12%.

- **GUI enhancements (2026-10-07):**
  - Options: one choice for Fares + taxes / Fares only / Taxes only (two checkboxes
    could both be ticked); One direction only; Add FTAX sheet; Pick… checklists for
    routes and airlines (BS, BG first; routes ordered by domestic airport); typo
    check under the filters and before Start.
  - Re-run missing: reads the newest fare report's Re-run Needed sheet and runs
    exactly those airline+route pairs (new `--pairs`). Resume last run: the GUI
    remembers the last run's settings + checkpoint session and offers Resume when it
    stopped early.
  - Progress table: Taxes (captured / re-run / no fares) and Ticket total columns,
    re-run rows amber, counter shows re-runs. Bottom bar: Start/Stop/Open Report,
    Re-run missing, Resume, Tools menu (Time calculator, open reports/logs folders,
    Recalibrate, Reset D-click), Feedback, Sign In. Status moved beside the steps.
  - Fixed mojibake throughout gui.py (status icons ⟳✓✗⚠, "▼ Hide technical log",
    log-matching patterns that could never match), the collapsed log still showing
    lines, and keyring debug noise in the GUI log.

- **Live retry fixes (2026-10-07):**
  - Never use PageUp/PageDown to scroll: in Smartpoint they send MU/MD ("CHECK
    ACTION CODE" on FS) and replace the screen. `_scroll_terminal` uses the mouse
    wheel. Verified live on FZ DAC-DXB option 7 and BS DAC-BKK.
  - `looks_like_fs_tax_breakdown` no longer accepts bare tax codes: aircraft types
    (AT7, DH8) on a plain option list parsed as taxes and passed as "extracted".
  - CLI ESC listener caught the app's own Escape presses (copy deselect) and
    stopped CLI runs after the first copy; now ESC must be held ~0.3 s.

- **Fare formulas and no figures from partial data (2026-10-07):**
  - Formulas (user rule; Q not added, YQ/YR doubled for RT):
    With YQ/OW = OW + (YQ+YR)/R; OW gross = OW + T/R (DAC origin: OW·R + T);
    With YQ/RT = RT + 2·(YQ+YR)/R;
    RT gross = RT + (G + G_ret − K3 + 2·(YQ+YR))/R, G = government taxes = T − YQ − YR
    (DAC origin: in BDT). Carrier charges follow where the ticket starts, so the
    return one-way's own YQ/YR is replaced by 2× this leg's. Verified on FZ
    DXB-DAC-DXB: 4,545 + 10,087 + 2×5,684 = TAXES 26,000 (T + T_ret was 3,089 short).
  - Q added to gross once per ticket (this leg's Q x ROE x R) so gross matches
    Smartpoint's TOT: OW gross = OW + (T + Q)/R; RT gross adds the same Q once.
    On 114 captured FS options, 101 land within 1% of TOT (most exactly). The 13
    misses differ with or without Q: the FS-priced fare (often a connection) is not
    the FD fare shown for that RBD letter. Non-USD fares with Q but no ROE are flagged.
  - Q parser: sums every Q in the fare construction ("Q16.55", "Q DXBDXB33.10",
    "Q27.13Q20.00"). The old pattern only took the first city-pair Q, so Q was 0 or
    partial on 14 of 115 captures (e.g. WY DAC-MCT 110, QR DAC-DOH 20). All 115 now
    satisfy fare components + Q = NUC total.
  - Verified on EK DAC-ZVJ screens: TAXES equals the sum of tax codes (Q is not in
    it); Q sits in the FARE amount (365.00 + Q 2.60 = 367.60 NUC -> USD368), and a
    RT ticket carries one Q (DACDAC), not one per leg. Gross from the FD amount
    without Q is therefore ~Q below TOT; kept as-is by user decision.
  - Never show a figure built from partial data: `_leg_tax_gaps` blanks a leg's
    With YQ/Gross and flags "INCOMPLETE – re-run: <reason>" when the tax breakdown,
    an EQU-based rate (parser falls back to 1.0), total tax, or FD/FS currency
    agreement is missing; RT gross also needs the return leg. Re-run Needed lists
    each route with its reason plus return routes never extracted (not for
    --one-direction). Flags on the 115 captured routes: TG BKK-DAC (FD THB vs FS
    USD), BS ZYL-DOH (no DOH-ZYL).

- **FS: next date instead of paging (2026-10-07):** the FS tax-detail loop no
  longer clicks More Flights / MD up to 5 pages per date. If page 1 has no pure
  option for the airline it moves straight to the next date.

- **Fare report ordering, missing-tax flags, original currency (2026-10-07):**
  - Sections list DAC-outbound before inbound (DAC-BKK, then BKK-DAC) on every
    sheet (`_section_sort_key`); airlines follow `AIRLINE_PRIORITY = ("BS", "BG")`
    then alphabetical (`_airline_sort_key`).
  - Individual Tables: a route with fares but no tax breakdown keeps only
    RBD/OW/RT and gets a red "TAXES MISSING – re-run" title. RT/Gross needs both
    legs' taxes; previously a missing return leg silently understated it, now
    the column is omitted and the title says so.
  - New "Re-run Needed" sheet (2nd tab, only when needed) lists those routes with
    the Route/Airline filter values (`_collect_missing_tax_routes`).
  - Tax Breakdowns: "Original ({base})" column beside "Amount (BDT)" (= BDT ÷
    exchange rate; same value when base is BDT). The BDT column is unchanged.

- **Screen-located clicks (2026-10-06):**
  - **Why:** clicks predicted Y from a fixed 20 px line height + calibration. A
    user screenshot on a 1920x1080 laptop showed the terminal renders at 14 px
    per line, so by option 3-4 every prediction (and the ±18 px fan-out) was
    lines off. Reset D-click could not help: it only reset the guess. UIA text
    bounds are unavailable (see v1.5.6) and the D link has no typed format.
  - **What:** `screen_locator.py` analyses a screenshot of the SmartRichTextBox
    (Pillow ImageGrab): background, text bands, measured line pitch, and FS
    option rows (green «BOOK» on the left + single-glyph blue D, R on the right).
    `_text_line_to_pixel`, the currency link and the More-prompt fallback use
    the measured pitch; D and BOOK click the on-screen glyph first, skip the
    5 s manual window, and do not overwrite calibration when that hit works.
    Calibration/fan-out remain the fallback when capture or detection fails.
  - Tests: `tests/test_screen_locator.py` and `tests/test_screen_located_clicks.py`
    use the real screenshot (`tests/fixtures/fs_options_terminal.png`), including
    a 1.5x-scaled copy for larger displays. `tests/conftest.py` disables real
    screen capture for every test.
  - **Pending:** live verification on the affected machines.

- **Weakness-analysis cleanup (2026-10-06):**
  - **CI was red on every push** (black step). Repo black-formatted once; `.flake8` and
    `pyproject.toml` exclude build/dist/tmp dirs; CI actions bumped, fail-fast off,
    coverage floor 53% (ratchet up). `keyring` added to `requirements.txt`.
  - **FTAX parser:** 9 of 33 real captures with a TAX RATE block parsed to zero rates.
    Now handles amount-first (`1 MYR`, `45AED`), trailing percent (`ECONOMY  5 PERCENT`),
    chained multi-line `...AND` conditions, and no longer dedupes identical rate lines
    across airports. Tests in `tests/test_tax_parser.py` are built from real captures.
  - **Tax report:** taxes that parsed to no rates were silently missing from the
    summary (misindented placeholder row). Fixed; report modules now tested.
  - **Terminal driver:** silent `except: pass` handlers now log (debug, or warning
    when every clipboard backend fails).
  - **main.py split:** pure helpers moved to `route_filters.py`, `tax_airports.py`,
    `fs_screens.py`, `db_url.py`. `main()` itself (~1950 lines) is not yet decomposed:
    that needs live Smartpoint runs to verify each mode.
  - Coverage 49% -> 54%.

- **Server-side Google OAuth code exchange (2026-04-26):**
  - **Why:** Shipping `agent_config.json` with `google_oauth_client_secret` in the zip
    exposes the secret to anyone who downloads it. Even though Google marks Desktop
    app secrets as "not truly secret," an extracted secret lets anyone impersonate the
    app's OAuth branding and burn its quota.
  - **What changed:**
    - New API endpoint `POST /api/v1/user-auth/google-code-exchange` added to
      `apps/api/app/main.py` (public repo commit `e9edfa6`, auto-deployed to Cloud Run).
      Accepts `{code, code_verifier, redirect_uri, client_id}` from desktop, exchanges
      with Google using server-stored `GOOGLE_CLIENT_SECRET`, fetches userinfo, upserts
      user, creates session, returns `{user, session_token, session}`.
    - `google_oauth.py` rewritten: removed `_exchange_code()` and `_get_userinfo()`
      (direct-to-Google calls). Added `_exchange_via_server()` which POSTs the code to
      the API. `run_google_oauth_flow(client_id, api_base_url)` no longer takes
      `client_secret`. Returns `OAuthResult` (replaces `GoogleUser`) with
      `session_token` already included — no second API call needed from the GUI.
    - `agent_config.py`: removed `_load_google_client_secret()` and
      `GOOGLE_OAUTH_CLIENT_SECRET`. Only `GOOGLE_OAUTH_CLIENT_ID` remains on the client.
    - `gui.py`: `_start_google_oauth` imports `AUTH_API_ROOT` instead of
      `GOOGLE_OAUTH_CLIENT_SECRET`. `_google_oauth_worker(client_id, api_base_url)`
      collapses from ~45 lines to ~15 — no manual HTTP to `/oauth-login` needed because
      the server endpoint returns the session token directly.
  - **What to do before shipping v1.5.2:**
    1. Set `GOOGLE_CLIENT_SECRET` env var on Cloud Run:

       ```sh
       gcloud run services update aero-pulse-api \
         --region asia-south1 \
         --set-env-vars GOOGLE_CLIENT_SECRET=<your_secret>
       ```

    2. Remove `google_oauth_client_secret` from `agent_config.json` next to the exe.
       The zip can now be distributed without any OAuth secret.
    3. Verify Google Sign-In end-to-end before releasing.
  - **Result:** The zip only needs `GOOGLE_OAUTH_CLIENT_ID` (in `agent_config.json` or
    env var). The client secret never leaves the server. Rotation = one Cloud Run env
    var update, no re-ship required.

- **Partial report on force-stop — fare mode `StopRequested` leak fixed (2026-04-26):**
  - **Root cause:** `StopRequested` (in `smartpoint_automation.py`) extends `SystemExit`,
    not `Exception`. It was raised by `_check_stop()` inside `automation.run_command()` /
    `run_fs_command()` when the user pressed Stop. Tax and Penalty modes wrap their
    extraction loops in `except StopRequested:` and call `_stop_run(partial_data=…)`.
    **Fare mode had no such handler.** The exception propagated past the for-loop,
    past `main()`, and hit `gui.py`'s `except SystemExit: pass` in the worker thread.
    By that point `raw_texts` was out of scope, so `result_path` came back `None`
    and the GUI showed *"Stopped — no data captured yet"* even though FD files for
    successful routes were already on disk.
  - **Fix:** Wrapped the fare-mode for-loop body (`main.py` lines 2402–2706) in
    `try / except StopRequested:` that logs and `break`s. Added `StopRequested` to
    the local import at the top of the fare-mode block (was importing only
    `SmartpointAutomation`). When the exception fires mid-iteration the loop now
    exits cleanly, `raw_texts` keeps whatever was scraped, and the existing
    `_parse_stop` / `_stop_run(partial_data=all_route_data)` chain at lines 2841–2851
    writes the partial report.
  - **Why earlier "partial report" fix wasn't enough:** previous session added
    `_parse_stop = None if stop already set else _stop` so `process_route_data`
    wouldn't return an empty dict — but that code path only runs if the for-loop
    *exits gracefully*. With the unhandled `StopRequested`, control never reached
    the parse phase at all.
  - **FTAX section not yet wrapped.** It's an opt-in `--include-ftax` flow and the
    user's repro is non-FTAX. If/when an FTAX run fails the same way, wrap
    lines ~2719–2787 the same way.

- **Item 2 (login / user identity — steps 2.1–2.3, 2.5–2.6, 2.8):**
  - New `auth_manager.py`: wraps `keyring` library (Windows Credential Locker in exe,
    system default in dev). Functions: `save_token`, `get_token`, `clear_token`,
    `is_signed_in`. Service name `"TravelportAuto"` / username `"session_token"` are
    stable — changing them would log out all users.
  - `TravelportAuto.spec` — added `keyring`, `keyring.backends.Windows`,
    `win32ctypes`, `win32ctypes.pywin32.pywintypes` to `hiddenimports` so the Windows
    Credential Locker backend is bundled in the exe and tokens persist across runs.
  - `AUTH_API_ROOT` constant added to `agent_config.py` pointing at the live Cloud Run
    API root (used by GUI for `/api/v1/user-auth/*` calls).
  - GUI changes:
    - "Sign In" button in the bottom bar; replaces with "Account ▾" when signed in.
    - Clicking "Account ▾" pops a menu showing the email and a "Sign out" option.
    - Login dialog: email + password fields, `<Return>` to submit, inline error display.
    - On successful login the session token is stored in keyring; the user email is
      shown as `● email` in the right side of the bottom bar.
    - On sign-out: keyring cleared, label hidden, button reset to "Sign In".
    - Startup: 1.5 s after launch, a background thread reads the stored token and calls
      `GET /api/v1/user-auth/me` to confirm it's still valid. If valid, the user label
      appears silently with no dialog.
  - **Item 2.4 — Sign in with Google (shipped 2026-04-25):**
    - New `google_oauth.py`: stdlib-only PKCE flow. Generates code verifier/challenge,
      picks a free localhost port, starts a one-shot HTTP redirect server, opens the
      browser to Google's consent page, waits for the callback, exchanges the auth code
      for an access token, fetches userinfo (email, name, sub) from Google.
    - Login dialog restructured: "Sign in with Google" is the primary button. Email +
      password moved below an "or sign in with email" separator as the secondary path.
    - On success the worker POSTs `{email, full_name, auth_provider="google", sub}` to
      `/api/v1/user-auth/oauth-login` and stores the returned session token in keyring.
    - `GOOGLE_OAUTH_CLIENT_ID` constant added to `agent_config.py` — reads from env var
      or `agent_config.json`. Requires a Desktop application OAuth 2.0 credential from
      Google Cloud Console (APIs & Services → Credentials → Create → Desktop app).
    - `google_oauth` added to `TravelportAuto.spec` hiddenimports.
  - `main.py` — `--user-token` CLI flag for headless runs that need an authenticated
    identity. Precedence: `--user-token` > keyring > `TRAVELPORT_USER_TOKEN` env var.
  - `feedback_client.py` — `submit_feedback` now accepts an optional
    `user_session_token` kwarg and a new `_resolve_session_token()` helper. When a
    user session is available (explicit arg > keyring > env var), feedback is sent with
    `X-User-Session: <token>`; device token falls back to `Authorization: Bearer` only
    when no user session exists. `device_id` stays in the payload regardless.
  - 14 new tests across `test_auth_manager.py` and `test_feedback_auth.py` covering
    keyring roundtrip, clear/is_signed_in, constant stability, and all token-precedence
    branches (explicit > keyring > env > device).

- **Item 1 (feedback channel, desktop side — steps 1.3–1.8, 1.11):**
  - `DEFAULT_API_BASE_URL` baked into `agent_config.py` so fresh installs with no env/JSON
    automatically target the live Cloud Run API. Env/JSON overrides still respected.
  - "Feedback delivery is not configured" guard removed from `feedback_client.py`.
  - Failure classification: `URLError`/`TimeoutError`/`OSError` → `FeedbackQueuedForRetry`;
    `HTTPError 5xx` → `FeedbackQueuedForRetry`; `HTTPError 4xx` → `FeedbackSubmissionError`
    (rejected without retry, server message surfaced to user).
  - New `feedback_queue.py`: JSON offline queue at `%APPDATA%\TravelportAuto\feedback_queue.json`.
    Cap 50 entries (oldest dropped); `drain_feedback_queue` helper flushes on success.
  - GUI: `FeedbackQueuedForRetry` closes the dialog and shows "Saved for Later" instead of
    leaving the submit button re-enabled and showing an error.
  - GUI startup: `_drain_feedback_queue_async` fires 3 seconds after launch in a background
    thread, flushing any queued payloads from previous offline sessions.
  - PII scrubber (`_scrub_context`): redacts any context key matching `pass|pwd|token|secret|key|auth|cred`
    and any string value containing an absolute file path before POST.
  - 29 new tests across `test_feedback_client.py` and `test_feedback_queue.py` covering
    all failure branches, PII scrubbing, default URL resolution, and queue lifecycle.

- **Item 1 (feedback channel, public repo — steps 1.0–1.2, 1.9, 1.10) — fully live 2026-04-25:**
  - Mirror workflow deleted (step 1.0 — option a chosen). All future API/web changes
    go directly as PRs against the public repo's `master`.
  - `apps/api/app/routers/travelport_feedback.py` and
    `apps/api/app/repositories/travelport_feedback.py` landed on `master` and deployed
    to Cloud Run. Router registered in `main.py` with `prefix="/travelport-agent"`.
    Import bug fixed: router originally used an absolute `from app.repositories import …`
    which failed at Cloud Run startup; corrected to the relative `from ..repositories import …`
    matching the pattern in `gds.py`.
  - `POST https://aero-pulse-api-591603094460.asia-south1.run.app/travelport-agent/feedback`
    returns HTTP 200 for a valid payload (verified 2026-04-25).
  - **BigQuery table (1.2):** `aeropulseintelligence:aviation_intel.ops_travelport_feedback`
    created via BigQuery Console with the 14-column schema from `repositories/travelport_feedback.py`.
    Manual POST confirmed a row inserts successfully.
  - **Rate limiting (1.9):** In-process sliding-window limiter — 10 POST/min/IP,
    uses rightmost `X-Forwarded-For` entry (Cloud Run trusted ingress). Returns 429.
  - **Observability (1.10):** Cloud Monitoring alert policy created (2026-04-25).
    Policy ID: `projects/aeropulseintelligence/alertPolicies/618920956491326622`.
    Fires when `aero-pulse-api` emits any 5xx responses over a 5-minute window;
    sends email to `ihsankabir999@gmail.com`. Script in repo was rewritten from
    MQL to `conditionThreshold` (MQL requires explicit bool column; threshold does not).
  - Vercel CLI pinned version (`41.7.2`) bumped to `latest` in `deploy-web-vercel.yml`
    to fix the concurrent Vercel deploy failure.

- **Passive usage telemetry (demand validation for Item 3):**
  - New `usage_tracker.py`: daily counters (`fare_routes`, `ftax_airports`,
    `penalty_runs`, `currency_runs`) persisted in `%APPDATA%/TravelportAuto/usage_stats.json`.
    30-day retention with auto-prune. Thread-safe (`threading.Lock`). Silently
    swallows all I/O errors so a broken stats file never interrupts a run.
  - `feedback_client.build_feedback_payload` now merges `get_today_context()` into
    the `context` dict automatically — every feedback submission carries today's run
    counts and `usage_days_active_30d` without the user doing anything.
  - `main.py`: `increment("fare_routes", n)` / `increment("ftax_airports", n)` /
    `increment("penalty_runs")` / `increment("currency_runs")` called at run
    completion for each mode.
  - 10 new tests in `test_usage_tracker.py`: roundtrip, accumulation, metric
    isolation, invalid metric ignore, zero-context, days-active counting, pruning,
    malformed JSON, and end-to-end feedback-payload injection. 268 total tests passing.

- **Feedback dialog Submit button hidden (2026-04-25):**
  - The Submit and Cancel buttons were being pushed off-screen because the message
    `ScrolledText` widget had `expand=True` and `height=11`, consuming all available
    vertical space at the dialog's minimum size.
  - Fix: footer frame (Submit + Cancel) is now packed directly on the dialog window
    with `side="bottom"` before the body — anchoring it to the bottom regardless of
    how tall the message box grows or how small the window is resized.
  - Dialog height increased from 430 → 460 px, minimum height 360 → 400 px.
  - Message text height reduced from `height=11` → `height=7` (minimum hint only;
    still expands to fill available space above the pinned footer).

- **Partial report on force-stop (2026-04-25):**
  - **Penalty mode gap fixed:** `_stop_run` now accepts a `partial_penalty` list.
    Both penalty stop points (loop break + post-loop check) pass the accumulated
    `penalty_records` so whatever was scraped before Stop is written to
    `penalty_report_<timestamp>_partial.xlsx`.
  - **Fare/tax modes — root cause fixed:** `process_route_data` checks
    `stop_event.is_set()` at the start of every iteration. When stop was already
    set before parsing began (extraction done, user pressed Stop mid-FS), parsing
    broke on the very first file_key and returned an empty dict. `_stop_run` then
    got `partial_data = {}` which is falsy → no report written → GUI showed
    "Stopped — no data captured yet" despite having backed-up FD files.
    Fix: compute `_parse_stop = None if stop already set else _stop` before calling
    `process_route_data`. If stop was requested during extraction, parsing runs to
    completion on all captured keys (stop_event=None); if stop is pressed during
    parsing itself, the normal per-iteration break still fires.
  - **GUI:** `_on_done` now distinguishes partial vs full reports. Partial files
    (filename contains `_partial`) show **amber** "⚠ Partial report saved — …"
    and still enable the "Open Report" button. Stopped with no data shows
    "Stopped — no data captured yet" in red instead of plain "Stopped".

- **Feedback visibility + reply path (2026-04-25):**
  - **Where admin sees feedback:** BigQuery Console →
    `aeropulseintelligence:aviation_intel.ops_travelport_feedback`. Query newest rows
    via `ORDER BY submitted_at_utc DESC`. No separate dashboard needed.
  - **Admin email notification:** `travelport_feedback.py` router now fires a
    background Gmail SMTP email to `ihsankabir999@gmail.com` after every successful
    BigQuery insert. Subject: `[TravelportAuto Feedback] <subject>`. Body includes
    category, submitter email, app version, device, and full message. Non-blocking —
    runs in a daemon thread; failure is logged as a warning and never surfaces to the
    user. Requires `GMAIL_NOTIFY_PASSWORD` Cloud Run env var (Gmail App Password).
    **Deployed 2026-04-25:** env var set via Cloud Shell →
    revision `aero-pulse-api-00053-9jp` serving 100% traffic.
  - **User reply path:** Signed-in users see "Replies will be sent to your registered
    email" in the feedback dialog. The submitter's email is passed in `context_json`
    so the admin can reply directly. Users not signed in see "Sign in so we can reply
    to your feedback."
  - **Success message updated:** After submit, dialog confirms "We'll review it and
    reply to your registered email if needed."
  - Commit `a5227dd` on public repo `master`; Cloud Run redeploys automatically.

- **Item 6 (downloads page):**
  - `apps/web/app/downloads/page.tsx` converted from a static hardcoded array to an async
    Next.js server component. Fetches
    `https://api.github.com/repos/IhsanKabir/Process_Optimization_Using_pywinauto/releases`
    with `{ next: { revalidate: 3600 } }` (ISR, hourly refresh). Falls back to
    `FALLBACK_RELEASES` if the GitHub API is unavailable at build/revalidate time.
    Filters out drafts; pre-releases kept in the table but can be excluded by adjusting
    the filter. First non-draft entry automatically labelled "Latest".
  - **v1.5.1 zip-asset fix (2026-04-25):** v1.5.1 was released as `TravelportAuto.zip`.
    The original asset finder only matched `.exe` so the download button showed "coming
    soon". Fixed to accept both `.exe` and `.zip`; committed `eccfc46` to public repo
    `master`. Going forward, either format will render a download button.

- **v1.5.18 — Hot-fix bundle: Q-charge sheet routing + Option 2/3 manual click + DAC-origin gross in BDT (2026-04-30):**

  Three independent fixes for issues found by running v1.5.17 on real
  fares.  Each is small and targeted.

  **(A) Q-charge currency rules wrong on two sheets in v1.5.17**
  - **Bug:** v1.5.17 mis-located the Q-charge display logic — the change
    intended for the *YQ-YR-Q Charges* sheet (`_write_yq_charges_sheet`,
    line ~2216) was instead applied to the *Tax Breakdowns* sheet
    (`_write_tax_breakdown_sheet`, line ~1949).  Result on a CNY-base fare
    (CZ CAN-DAC, Q=28.97 USD, ROE=6.9, rate=18.0):
    - Tax Breakdowns sheet: header said `Amount (CNY)` instead of
      `(BDT)`, and YQ/YR/tax-codes/totals were divided by the rate so they
      rendered ~125× too small.
    - YQ-YR-Q Charges sheet: Q was divided by the rate (treated as if it
      were BDT), so it rendered as ~1.61 CNY instead of the correct
      ~200 CNY (a 125× under-display).
  - **Fix in `excel_report.py`:**
    - `_write_tax_breakdown_sheet` reverted to BDT for everything.  Only
      Q now does USD→BDT via `q_usd × roe × exchange_rate`.
    - `_write_yq_charges_sheet` corrected: YQ/YR still divide by
      `exchange_rate` (BDT → base), but Q now multiplies by `roe`
      (USD → base).  Header `Amount ({base_cur})` was already correct.
  - **Tests added:** four new tests in `test_excel_report.py` lock down
    the per-sheet formulas using the user-supplied CZ CAN-DAC numbers:
    - Tax Breakdowns header `Amount (BDT)`, Q displayed as `q × roe × rate`.
    - YQ-YR-Q Charges header `Amount (CNY)` for a CNY-base fare,
      Q displayed as `q × roe`, YQ/YR as `÷ rate`.
  - Individual Tables sheet, WithYQ column, and Gross fare column were
    correct in v1.5.17 — no changes needed there.

  **(B) D-click Option 2/3 manual click was being thrown away**
  - **Symptom (work-PC log run_2026-04-30_1558):** for routes whose pure-
    airline option was Option 2 or 3 (e.g. FDMCTZYL/BG, FDDOHCGP/BS,
    FDDOHZYL/BG), the auto fan-out failed all 24 attempts and the user's
    manual D-click between attempts didn't get attributed.  Eventually
    the saved offset was cleared, the next "no saved position" run
    re-prompted, and the user had to keep manually clicking.
  - **Root cause:** v1.5.17's `_post_click_screen_matches_option` required
    `FS-{option_index+1} ADT` *exactly* in the post-click screen.  When
    the user clicked D for an Option-N row mid-fan-out, the screen
    *was* a valid tax breakdown — but the FS-N marker rendered in a
    format the strict check missed.  The code then fell through to the
    "screen changed but tax parser rejected it" branch and sent `I` to
    reset the screen, wiping the user's successful click.
  - **Fix:** reverted the auto-success check to plain
    `looks_like_fs_tax_breakdown(result)` (the v1.5.16 behavior).  The
    manual-click region validation (`_is_manual_click_in_d_region`) is
    *unchanged* — stray clicks (tab strip, focus recovery) are still
    rejected.  We give up the +TQ-vs-D paranoia in exchange for not
    rejecting legitimate Option 2/3 manual clicks.

  **(C) Gross fare column in BDT for DAC-origin routes only**
  - **Per user spec:** routes whose outbound origin is DAC keep gross in
    BDT (the booking office's local currency).  Routes from elsewhere
    (CAN-DAC, MCT-DAC, etc.) use the fare's base currency.
  - **Fix in `_write_individual_tables_sheet`:**
    - New per-route `gross_currency = "BDT" if outbound_origin == "DAC"
      else base_cur`.
    - Header changed to `OW/Gross({gross_currency})` — `(BDT)` for DAC
      origins, fare-base for others.
    - Gross calc branched: DAC origins do `(ow × exchange_rate) +
      tax_ow` (BDT), other origins do `ow + tax_ow / exchange_rate`
      (base).
  - WithYQ column unchanged — still in fare's base currency for all
    origins.

  **Tests:** 324 passing (was 323 in v1.5.18 attempt).  +1 test for
  non-DAC-origin gross-currency rule.  Existing test that asserted
  `OW/Gross(USD)` for `BG_DAC-MLE` updated to expect `(BDT)` per the
  new DAC rule.

  **Deferred to v1.5.19:** the user reported that selecting a snapshot
  file from a different directory in the GUI's "Compare against" field
  did not produce a comparison.  Need a full log around `[3.5] Detecting
  changes...` to diagnose; truncated in the v1.5.18 report.

- **v1.5.17 — Bundle: D-click manual-learn validation, Q-charge in NUC/USD, gross fare in base currency, ETA stabilization (2026-04-30):**

  This release bundles four independent fixes.  Each is additive — none
  changes behavior for users/PCs where the prior path was already working.

  **(A) D-click manual-learn validation + saved-offset sanity + FS-N tightening**
  - **Problem (from work-PC log `run_2026-04-30_0944`):** During a multi-option
    BG/AUH-DAC fan-out, pyautogui's auto-click at `(1757, 499)` produced a
    tax-breakdown-shaped screen — but the click was on the +TQ column, not the
    D button.  Concurrently a stray click was recorded at `(1197, 123)` (the
    Smartpoint tab strip / focus-recovery area).  Phase D attributed credit to
    the stray click, persisted `d_click_offset = [-554, -385]`, and the next
    run's saved-X variants tried clicking at off-pane coordinates like
    `(1197, -117)`.  Total fan-out failure each time, until the user
    re-clicked manually.

  - **Fix in `smartpoint_automation.py`:**
    - **`_is_manual_click_in_d_region(ux, uy, base_x, base_y)`** — every
      manual-click capture (initial 5s window, mid-fan-out attribution, and
      15s post-exhaust fallback) must satisfy: inside the SmartRichTextBox
      pane, within ±line_height·1.5 of the target row's Y center, AND within
      ±100 px of base_x.  Stray clicks (tab strip, title bar, focus recovery,
      mouse fail-safe pulling out and back) are logged and ignored, never
      learned.  The mid-fan-out path also now iterates clicks newest-first so
      the *latest* in-region click is picked, not the first stray.
    - **`_saved_offset_is_sane(...)`** — defangs corrupted calibration files
      on entry to `click_d_button`.  If `|x| > rect.width/2` or `|y| > 4 ×
      line_height`, the saved offset is dropped and a re-learn is forced.
      The bogus `(-554, -385)` from the log fails both checks.
    - **`_post_click_screen_matches_option(text, option_index)`** — auto-
      success now requires `FS-{option_index+1} ADT` in the post-click
      screen, not just any tax-breakdown-shaped output.  Guards against +TQ
      clicks producing similar-looking screens for the wrong option.

  **(B) Q charge captured from fare-construction line, in NUC (= USD)**
  - **Problem:** The Q surcharge is filed by airlines in NUC (= USD by IATA
    convention).  In the captured terminal text it appears in the IATA fare
    construction line as `Q ORIG_DEST AMOUNT` (e.g. `Q CANDAC28.97`).  The
    pre-v1.5.17 regex `\bQ\s*(\d+...)\b` could not match this format because
    of the city codes between `Q` and the number — `q_charge` was silently
    `0` on every fare for as long as this format has been used.  When the
    field WAS interpreted (in any branch that summed it with YQ/YR), it was
    incorrectly treated as BDT, double-counting if a value ever showed up.
  - **Fix in `tax_breakdown_parser.py`:**
    - New regex `_RE_Q_CHARGE_NUC = r"\bQ\s+[A-Z]{3}\s*[A-Z]{3}\s*(\d+\.\d+)"`
      to capture the construction-line format (e.g. `Q CANDAC28.97 → 28.97`).
    - New regex `_RE_ROE = r"\bROE\s*(\d+\.\d+)"` to capture Rate of Exchange
      (local-per-NUC).
    - `q_charge` field semantically is now NUC (USD).  `roe` field added,
      defaults to `1.0` for USD-base fares (the common case).
  - **Display rules per user spec:**
    - **Individual Tables** sheet — Q rendered in BDT (single place that
      uses the equivalent currency).  Conversion: `q_bdt = q_usd × roe ×
      exchange_rate`.  For USD-base fares this collapses to
      `q_usd × exchange_rate` which is the fare's own scraped rate.
    - **YQ-YR-Q Charges** sheet — header changed from `Amount ({equ_cur})`
      to `Amount ({base_cur})`.  YQ and YR converted from BDT to base via
      `÷ exchange_rate`; Q converted from USD to base via `× roe`; the
      tax-codes section and `Total Taxes` / `Total Amount` all also
      converted to base.
    - **WithYQ** column (Individual Tables) — Q intentionally NOT added.
      The user wants Q to "stand alone" and never affect any other fare
      column.  WithYQ = `ow + (yq+yr)/exchange_rate` (in base).

  **(C) Gross fare column in fare's base currency (was always BDT)**
  - **Problem:** The Individual Tables sheet hardcoded `OW/Gross(BDT)` and
    `RT/Gross(BDT)` headers and computed `(ow × exchange_rate) + tax_ow`
    (BDT result).  Bangladesh-only assumption that breaks for India, China,
    or any non-USD-base fare display.
  - **Fix:** Header is now `OW/Gross({currency})` per row, and the
    computation is `ow + (tax_ow / exchange_rate)` → fare's base currency.
    Q is not added (per spec).

  **(D) ETA stabilization for long-running tasks (especially tax mode)**
  - **Problem (work-PC report):** "ETA could not show time after the first
    calculation" in tax mode.  Root cause: `_estimate_remaining_seconds`
    used current `elapsed / completed` for per-unit, so `per_unit` grew
    while a long-running route was still in flight (elapsed grew, completed
    stayed put).  ETA actually *increased* mid-route, then snapped down at
    each completion event — visually jittery and increased toward the end
    of long tax-mode runs (each airport runs ~150 FTAX commands).
  - **Fix in `gui.py`:** New `_capture_eta_progress_tick()` helper records
    `per_unit_seconds` at each completion event (FZS, tax airport, fare
    route).  `_refresh_eta` no longer recomputes per-unit; it uses the
    locked value and subtracts time-since-lock so the displayed ETA
    monotonically counts down between completions.

  **No behavior change on the developer laptop** for any of (A)–(D).
  Validation only rejects clicks objectively outside the D-row region;
  Q/gross changes are display-only and apply consistently across PCs;
  ETA fix is also display-only (no logic in the run path changes).

  **Tests:** 319 passing.  +12 D-click guards (region + sanity + FS-N + 2
  integration tests), +3 parser tests for the construction-line Q and ROE.

- **v1.5.16 — char_x-anchored D-click offset, tax-mode ETA, Reset button moved, penalty comparison sheet (2026-04-30):**
  - **D-click offset anchored to `char_x`:** stores a second offset relative
    to the per-line D-glyph landmark detected by `_find_d_char_column`.  At
    apply time the char_x-anchored offset is preferred (more stable across
    terminal-width changes); legacy base_x-anchored offset is the fallback.
    Both fields written on every successful learn; `clear_d_click_offset`
    clears both.
  - **Tax-mode ETA fix:** GUI log parser now matches `[N/M] Airport: …`, so
    the ETA overlay actually updates during tax runs instead of staying
    stuck on "calculating after first route…".
  - **Reset D-click button** moved from inside the filters group to the
    bottom bar next to Recalibrate, with a tooltip.
  - **Penalty Comparison sheet** added to the penalty Excel: side-by-side
    reissue/refund × Before-24h / Within-24h / NOSHOW grid grouped by
    Route → Carrier → RBDs.  First-change-free rules get a `*` suffix.
    Records sharing identical bucket values collapse into one RBDs row.
  - 12 new tests; 304 passing total.

- **v1.5.15 — D-click stale-offset recovery (2026-04-30):**
  - **Auto-invalidate inside `click_d_button`:** when every auto-attempt
    fails AND a saved offset was in play, the offset is cleared from
    calibration.json before the manual 15-second fallback wait.  Next run
    starts the manual-learning window from scratch.
  - **`Reset D-click calibration` button in the GUI** drops the saved offset
    on demand so the user can force relearning without sitting through a
    fan-out exhaust + 15-s wait.
  - 4 new tests covering clear behavior + auto-invalidate fire/noop branches.

- **v1.5.14 — recovery: revert v1.5.12/v1.5.13 D-click ordering, fix keyring bundling, fix update flow (2026-04-30):**
  - **Reverted v1.5.12 char_x_early insert and v1.5.13 smart-first rule.**
    Saved-X prefix is back to the v1.5.11 ordering (six saved-X variants,
    then the standard fan-out).  Restores click behavior on every PC where
    it had been working.
  - **Login fix:** PyInstaller 6.19 wasn't following keyring 25.x's
    entry-point plugin discovery from a bare `hiddenimports` list — only the
    `.dist-info` was bundled.  Switched to `collect_all('keyring')`.
  - **In-app update fallback:** when the latest release ships only a `.zip`
    (true since v1.5.0 onedir builds), the in-app update prompt now opens
    the GitHub release page in the browser instead of reporting "no exe
    download link".

- **v1.5.13 — D-click smart-first: trust char_x landmark when saved offset disagrees (2026-04-29):**
  - **Problem:** Even with v1.5.12 promoting `char_x_delta` to attempts 5–7, the
    work PC's saved offset (`x=6`) still pointed at the BOOK column for *every*
    EK / DAC-DXB option — the click landed on BOOK for all four saved-X core
    attempts before the char_x wave finally reached the real D glyph at #5.
  - **Fix in `smartpoint_automation.py`:** When `|saved_x − char_x_delta| ≥ 30`,
    treat the saved offset as stale (learned at a different layout) and put the
    `char_x_delta` variants at attempts #1–3 instead of #5–7. Saved-X core
    follows as a fallback, then the wide ±18 sweep, then the standard fan-out.
    When the saved offset and char_x landmark agree (within 30 px), the
    pre-existing v1.5.12 ordering is preserved (saved-X first).
  - On the work PC the very first click should now land on the real D glyph,
    Phase D records `(49, 0)` as the new offset, and subsequent runs hit D on
    attempt #1 forever.

- **v1.5.12 — D-click fan-out: try char_x column early for multi-option screens (2026-04-29):**
  - **Problem:** On USBA-27784, D-click worked for options at lines 7 and 13 but
    silently failed for option 3 at line 21 on 3-option pricing screens. The log showed
    `char_x=1801` (actual D column) vs `base_x=1752` — 49 px gap — but the char_x
    secondary wave was attempt #16, never reached before the user stopped the run.
  - **Fix in `smartpoint_automation.py`:** When Phase D has a saved X offset and
    `char_x` is 10+ px right of `base_x`, the three `char_x_delta` variants (Y=0, -9,
    +9) are now inserted into the saved_x prefix immediately after the four core
    saved-X attempts, making them attempts 5–7 instead of 16+. The ±18 wide-Y sweep
    and full primary/secondary/tertiary fan-out follow unchanged.
  - No calibration or fallback changes; existing behavior on the dev laptop is
    unaffected.

- **v1.5.11 — percent-based FTAX rate parsing + infant exemptions (2026-04-28):**
  - **Problem:** FTAX screens for some taxes (e.g. Bangladesh E5) express rates as
    "15 PERCENT ON EMBARKATION FEE - BD" instead of a fixed "BDT NNN" amount.
    The parser silently dropped these lines; the tax report showed no rate for E5.
  - **Fix in `tax_parser.py`:**
    - New regexes: `_RE_PERCENT` (matches "X PERCENT ON/OF ... - CODE"),
      `_RE_BASIS_CODE_TRAILING` (trailing "- BD"), `_RE_BASIS_CODE_EMBEDDED`
      ("-BD-"), `_RE_DATE_COND` (standalone condition prefix lines like
      "TKT/TVL ON/AFTER 16AUG20").
    - Consecutive percent lines with the same condition (e.g. three "15 PERCENT" lines
      after "TKT/TVL ON/AFTER 16AUG20") are merged into a single rate entry with
      `basis_codes=["BD","P7","P8"]` and `percent=15.0`.
    - `result` dict now carries an `"exemptions"` list. The EXEMPTIONS section is
      parsed (not skipped): pax-type headers like "INFANTS" open a new exemption
      group; subsequent percent lines populate it. Infant exemption renders as
      "15% of P7+P8" (no BD) in the report.
    - Deduplication bypass: `seen_lines` dedup was dropping EXEMPTIONS-section
      percent lines that already appeared in TAX RATE. Fixed by bypassing dedup
      for any line that matches `_RE_PERCENT`.
  - **Fix in `tax_report.py`:**
    - `EXEMPT_FILL` (yellow `FFF2CC`) declared as a module-level constant.
    - Rate rendering: when `rate["percent"]` is present, displays
      `"15% of BD+P7+P8"` instead of a currency/amount pair.
    - Exemption rows appended after section rates with `[INFANTS]` in the
      Terminals column and yellow fill.
  - New test file `tests/test_tax_parser_percent.py`: 9 tests covering old BD-only
    rate, new BD+P7+P8 grouped rate, condition capture, exemption parsing, INFANTS
    pax_type, P7+P8 in infant, and exemption non-bleed into main sections.
  - 281 tests pass.

- **v1.5.11 — manual D-click learning: 5s initial window before auto fan-out (2026-04-28):**
  - **Problem:** On uncalibrated PCs (no saved `d_click_offset`), `pyautogui.moveTo`
    immediately grabbed the mouse for the first auto-click attempt, giving the user
    zero time to click manually.
  - **Fix:** When `saved_offset is None`, a 5-second window opens before the auto fan-out
    starts. A log message prompts "Click the D button now (5 s) — auto-click starts after."
    If a manual click is detected via the background monitor thread and the clipboard
    confirms an FS tax breakdown, the offset is learned and saved immediately. If no
    manual click is made within 5 s, the standard fan-out proceeds unchanged.
  - **Working-PC safety:** The 5-second window is skipped entirely when Phase D has a
    saved offset (i.e., any machine that has successfully clicked D at least once before).
    No behavior change on the developer laptop.

- **v1.5.10 — concurrent manual D-click detection via background thread (2026-04-28):**
  - **Problem:** Manual click learning (v1.5.9) only engaged after the fan-out was
    fully exhausted. If the user clicked during auto fan-out, the click was lost.
  - **Fix:** A background `threading.Thread(daemon=True)` starts before the first
    auto-click attempt and monitors `GetAsyncKeyState(VK_LBUTTON)` + `GetCursorPos()`
    every 20 ms. All left-button-up events are recorded as `(timestamp, x, y)`.
    After each auto `pyautogui.click()`, a `post_click_t` timestamp is captured; any
    recorded click more than 100 ms after `post_click_t` is attributed to the user
    (not to pyautogui), and its offset is learned. Thread is stopped in `try/finally`
    regardless of success or failure.

- **v1.5.9 — manual D-click fallback with position learning (2026-04-28):**
  - After the fan-out is exhausted without success, a 15-second window prompts the
    user to click the D button manually. If a click is detected via the background
    monitor and the clipboard confirms a tax breakdown, the offset `(user_x - base_x,
    user_y - base_y)` is persisted to `calibration.json` as `d_click_offset` so
    the next run skips the fan-out entirely.

- **v1.5.8 — skip blank clipboard reads in `_wait_for_response` (2026-04-28):**
  - **Root cause:** On the work laptop, the D-click at fan-out attempt 5 landed only
    2 px from the actual D and likely succeeded. However, the immediate post-click
    clipboard read returned empty (focus loss / clipboard race). With
    `stability_checks=1`, `_wait_for_response` treated a single empty read as
    "screen changed to empty" and returned `""`, causing `click_d_button` to
    misclassify the successful click as a miss and continue the fan-out.
  - **Fix:** Added `if not new_text.strip(): continue` inside `_wait_for_response`'s
    polling loop. Empty reads are silently skipped; the loop waits for the first
    non-empty clipboard snapshot before comparing for stability. No behavior change
    when the clipboard always returns content (developer laptop).

- **v1.5.7 + Phase D learning (2026-04-27):**
  - **Phase D — D-click offset persistence.** After the wider fan-out finds the
    working `(x_off, y_off)` for D-click on this machine, the tuple is persisted
    to `calibration.json` as `d_click_offset`. On every subsequent D-click in
    this run (and in future runs on the same machine) the saved offset is
    prepended to the try-list, so the click succeeds on the first attempt
    instead of re-executing the entire 14-attempt fan-out. Self-correcting:
    if the saved offset stops working (screen layout change), control falls
    through to the standard fan-out which then overwrites the saved offset
    with whatever new position succeeds.
  - New helpers in `calibration.py`: `record_d_click_offset()` and
    `get_d_click_offset()`. New `d_click_offset: [int, int]` field in
    `calibration.json`.
  - Existing Phase C `record_click_delta` tests pass unchanged — Phase D is a
    separate, additive learning channel.

- **v1.5.7 fix (2026-04-27) — wider D-click fan-out for PCs where left-bias is too aggressive:**
  - **Problem:** On a 1920x1080 work laptop with terminal rect 707px wide, all
    9 D-click attempts missed because the actual D button hitbox was ~50 px
    right of the `min(char_biased_x, ratio_x)` blend (`base_x=1752` vs
    `char_x=1801`). The primary fan-out only goes ±15 px X / ±9 px Y, which
    never reaches the unbiased char_x territory. User diagnostic with manual
    cursor hover confirmed click position was off by 49 px X — outside the
    primary fan-out range.
  - **Fix:** `click_d_button` in `smartpoint_automation.py` now appends a
    secondary wave of click offsets centered on the unbiased `char_x` (the
    raw column-based pixel coordinate from `_find_d_char_column`) whenever
    the gap between `char_x` and `base_x` is >= 10 px. Plus a tertiary wave
    of ±18 px Y attempts at both centers to absorb modest line-height
    variance per machine. Total max attempts climb from 9 → 16, but only
    when the primary 9 fail — no regression on PCs where the first attempt
    succeeds.
  - User confirmed clicks land in the terminal area but always above/below
    the actual D — so the issue was *position*, not click delivery (which
    rules out UIPI elevation blocking).

- **v1.5.6 fix (2026-04-27) — UTF-8-tolerant snapshot loader:**
  - **Problem:** `--compare-snapshot <file>` aborted the entire run with
    `'utf-8' codec can't decode byte 0xca in position 17: invalid continuation byte`
    when the referenced JSON archive was written by an older build that used
    the Windows default code page. `_load_snapshot_file` in `change_detector.py`
    only caught `OSError`/`json.JSONDecodeError`; the `UnicodeDecodeError` (a
    `ValueError` subclass) leaked out and was caught by `main.py:2909`'s
    `except ValueError` → `sys.exit(1)`.
  - **Fix:** `_load_snapshot_file` now tries UTF-8, then UTF-8-sig (BOM), and
    finally falls back to `errors='replace'` so corrupted-encoding files load
    with U+FFFD substitutions rather than aborting the run. A warning is
    logged in the fallback case so the user knows.
  - Side note: this session also produced `uia_textrect_probe.py` — a
    standalone diagnostic that proved SmartRichTextBox does **not** implement
    UIA TextPattern spatial bounds (`GetBoundingRectangles` returns empty for
    every range, including the full DocumentRange). The UIA-rect approach for
    resolution-independent clicks is therefore not viable; click-positioning
    work continues via a different path (pending diagnostic logs from the
    locked-down work laptop).

- **v1.5.5 fix (2026-04-27) — UIA TextPattern fallback for non-RichEdit terminals:**
  - **Problem:** v1.5.4's `WM_COPY` fallback worked only on RichEdit-based
    controls. On the locked-down work laptop, even WM_COPY returned empty —
    SmartRichTextBox is a custom .NET/WPF control that doesn't respond to
    `EM_SETSEL`/`WM_COPY`. Symptom: every clipboard read returned 0 chars
    despite the focus-independent path engaging.
  - **Fix:** Added `_read_text_via_uia()` and `_read_text_focus_independent()`
    cascade in `smartpoint_automation.py`. Reads terminal text directly via
    `IUIAutomationTextPattern.DocumentRange.GetText(-1)`, which works on
    .NET/WPF/XAML controls that expose UIA TextPattern. Tries pywinauto's
    `iface_text` first, then direct comtypes `GetCurrentPattern(10014)`,
    then legacy IAccessible `Value` as a final fallback.
  - Wired into `_copy_terminal_text` at the same three fallback points as
    WM_COPY: focus-failure branch, heavy-fallback branch, and the final
    safety net before deselect.
  - Confirmed working on the work laptop (user: "previous problem is fixed").

- **v1.5.4 fix (2026-04-26) — focus-independent clipboard read for locked-down PCs:**
  - **Problem:** On work laptops where the user can't run TravelportAuto as
    Administrator, the AttachThreadInput fix (v1.5.3) wasn't always sufficient —
    SetForegroundWindow could still be silently blocked, causing the keystroke
    Ctrl+A/Ctrl+C path to send keys to the wrong window (or nowhere). User
    observation: "I haven't seen selecting all in the terminal."
  - **Fix:** Added `_copy_via_messages()` in `smartpoint_automation.py` that uses
    `SendMessage(EM_SETSEL, 0, -1)` + `SendMessage(WM_COPY, 0, 0)` directly to
    the SmartRichTextBox HWND. This is **focus-independent** — works regardless
    of whether Smartpoint is the foreground window, regardless of UAC elevation,
    and requires no admin rights on either side.
  - Wired in three places inside `_copy_terminal_text`:
    1. When the focus check fails (instead of returning empty immediately).
    2. After the heavy fallback can't confirm foreground.
    3. As a final safety net before deselect, if every keystroke path returned
       empty even with focus reportedly working.
  - Falls back gracefully if the SmartRichTextBox doesn't expose a real Win32
    HWND or doesn't respond to EM_SETSEL/WM_COPY.

- **v1.5.3 fix (2026-04-26) — multi-PC focus failure:**
  - **Problem:** On PCs where Smartpoint runs elevated (Admin) and TravelportAuto does
    not, `SetForegroundWindow` was silently blocked 100% of the time by Windows UIPI.
    Symptom: every clipboard capture returned 0 chars; log showed "Window foreground not
    confirmed after Win32 focus attempt" on every attempt.
  - **Fix:** `focus()` in `smartpoint_automation.py` now uses `AttachThreadInput` to
    link our thread's input state to Smartpoint's thread before calling
    `SetForegroundWindow`, plus a `keybd_event(VK_MENU)` ALT-key pulse that convinces
    Windows the calling process had recent user input (required for cross-privilege
    foreground requests). Both are undone cleanly after the call.
  - If the issue persists on a specific machine, running TravelportAuto as Administrator
    (right-click → Run as administrator) remains the definitive workaround.

- **v1.5.2 release (2026-04-26):**
  - Built via `build_app.ps1` with `VERSION = "v1.5.2"`.
  - Primary changes:
    1. **Server-side Google OAuth code exchange** — `client_secret` never ships in the
       zip. Desktop sends only the auth code + PKCE verifier to the new API endpoint
       `POST /api/v1/user-auth/google-code-exchange`; server holds the secret.
    2. **Fare-mode StopRequested fix** — "Stopped — no data captured yet" no longer
       appears when routes were already scraped before the user pressed Stop.
    3. **auto-bundled `agent_config.json`** — `build_app.ps1` writes a secrets-free copy
       (only `google_oauth_client_id`) next to the exe after every build. Users no
       longer need to copy it manually from a previous install.
    4. **BOM-free JSON write** — `build_app.ps1` uses
       `[System.IO.File]::WriteAllText(..., [System.Text.UTF8Encoding]::new($false))`
       instead of `Out-File -Encoding utf8`; PowerShell 5.1 was writing a UTF-8 BOM
       that silently broke `json.load()` in Python, causing "Google Sign-In is not
       configured" even with `agent_config.json` present.
  - To publish: zip `dist\TravelportAuto`, upload to GitHub Releases as `TravelportAuto.zip`.

- **v1.5.1 release (2026-04-25):**
  - Built via `build_app.ps1` with `VERSION = "v1.5.1"`.
  - Primary change: Google Sign-In replaces email/password as the default login path.
  - Published to GitHub Releases (`IhsanKabir/Process_Optimization_Using_pywinauto`)
    as tag `1.5.1` with asset `TravelportAuto.zip` (exe + installer zipped; `.exe` alone
    was locked by a running instance during the first compress attempt).
  - `gh release create` used via Git Bash (PowerShell 5.1 `&&` operator unsupported).
  - Google OAuth client credentials (`client_id`, `client_secret`) stored in gitignored
    `agent_config.json` at the exe root — never committed to source control. Loaded by
    `agent_config.py` with precedence: env var → JSON file → empty string. Requires a
    Desktop application OAuth 2.0 credential from Google Cloud Console.

- Standalone Currency Rate report (`--currency-report` CLI flag, GUI radio option,
  seed archive, USD change tracker with red-date suffix).
- Removed the legacy "Exchange Rates (FZS)" sheet from the main fare workbook.
- CLI ETA text output (`[ETA ~Xm Ys] ... done/total`) every 5 items when tqdm cannot
  render a bar (frozen exe, redirected stdout, etc.).
- Windows global ESC listener for CLI runs — ESC anywhere on the system aborts the
  run via the shared `stop_event`, matching the GUI's behavior.
- **Future Tax UI rename:** "Taxes" radio button relabelled "Future Tax"; internal
  mode value kept as `"tax"` for backwards compatibility.
- **Hide irrelevant checkboxes in Future Tax mode:** "Fares Only" and "Taxes Only"
  checkboxes are hidden (not just disabled) when mode is `"tax"` — they have no
  meaning for FTAX and cluttered the panel.
- **Future Tax airport filter:** The Route field is relabelled "Airport:" in FTAX mode.
  Hint text updated to accept any of: airport code, airport name, country code/name,
  or a route (origin is extracted). e.g. `DAC`, `Dhaka`, `BD`, `DAC-MCT`.
- **Ternary precedence bug in `_build_args`:** `x or None if cond else None` was
  silently always evaluating `x or None` regardless of `cond`. Fixed by extracting
  `is_tax`, `primary_filter`, and `airline_filter` variables with explicit ternaries.
  Root symptom: every Future Tax run started with SG/Singapore (first key in config).
- **Click reliability (#4) and FTAX fail-safe crash (#5):** See detailed write-ups in
  the Deferred section above (both marked ✅ Shipped).
- **DPI-scaling post-ship fix:** `calibration.py`'s `compute_line_height` was scaling
  the 20 px baseline by DPI ratio, overcorrecting to 25 px at 125% DPI and causing
  D-button clicks to land ~2 lines below target. Reverted to fixed 20 px baseline —
  the exe manifest already sets `PerMonitorV2`, so the baseline is in physical pixels
  and correct across scales. Also moved `SetProcessDpiAwareness(2)` to the very top
  of `gui.py` and `main.py` (before any window creation) for source-level runs.
- **Scroll-to-find-More-Fares dropdown crash:** `click_more_prompt_link` was focusing
  the terminal for the pre-scroll refocus with `pyautogui.click(rect_center)`. The
  center of the terminal is always an interactive fare row, so it opened the
  `MAXIMUM STAY` / `MINIMUM STAY` dropdown and the subsequent `PageDown` scrolled
  the dropdown instead of the terminal, leaving the run stuck. Affected DAC-DOH QR,
  WY, and MCT routes. Replaced with a defensive `ESC ESC` → `_safe_focus_click(
  _get_terminal_focus_point())` (safe corner ~50 px, 30 px inside the rect) →
  `PageDown`, plus a post-scroll `_has_dropdown_activated` check with ESC recovery.
  See `smartpoint_automation.py:2427-2471`.
- **FS two-window date fallback:** replaced the single `MAX_FS_DATE_STEPS=32` cap
  (which only tried 2 offsets — 30 and 32 days out) with a two-window schedule:
  7 consecutive days starting at `FS_DATE_OFFSET_START=30` (≈1 month), then 7 more
  starting at `FS_DATE_FALLBACK_OFFSET=90` (≈3 months). `FS_DATE_STEP=1` for
  consecutive days, `FS_DATE_WINDOW_DAYS=7`. Rescues airlines whose first-month
  inventory has dried up or who only fly seasonally. See `constants.py:195-208`,
  `main.py:2450-2467`. Tests: `tests/test_fs_date_schedule.py`.
- **FZS precision preservation:** `fzs_parser.parse_fzs_output` was `round(..., 4)`-ing
  the extracted rate, so `1 QAR EQUALS 33.760812 BDT` became `33.7608` downstream.
  The currency report's cell format is already `"0.000000"` (6 decimals), so the
  rounding was purely lossy. Removed the `round` on both forward and inverse
  directions. Tests: `tests/test_fzs_parser.py` (4 tests pinning the precision
  contract).
- **India K3 origin-sensitive tax correction:** `tax_rt` for round-trip gross fares
  was naïvely summing outbound + inbound FS taxes. For routes like DAC-CCU-DAC
  this over-counted by K3 (~421 BDT) because the isolated inbound one-way scrape
  (CCU→DAC) bills K3 as if it were a standalone India-origin journey — it isn't
  when folded into an RT that starts in DAC. New helper module
  `origin_sensitive_taxes.py` exposes `compute_rt_tax_total(outbound_origin,
  outbound_fs_taxes, inbound_fs_taxes)` which strips `tax_breakdown["K3"]` from
  both legs when the outbound origin isn't an Indian IATA airport (determined via
  `airportsdata.load("IATA")` filtered by `country == "IN"`, cached with
  `lru_cache`). Extensible via `ORIGIN_SENSITIVE_TAX_CODES = {"K3": "IN"}` if
  other origin-sensitive codes surface. Wired in at `excel_report.py:1818-1832`.
  Tests: `tests/test_origin_sensitive_taxes.py` (14 tests including parametrized
  India airports, case insensitivity, empty/None legs, malformed breakdown).
  Known unknown: domestic India RTs like DEL-BOM-DEL — both scrapes have K3 and
  the current logic keeps both. Needs confirmation from a real scrape whether
  Indian domestic RTs legitimately pay K3 twice.

---

## Release Publishing Checklist

Follow these steps every time a new version ships. Learned from v1.5.1 mistakes.

### Step 1 — Bump the version (this repo)

Edit `gui.py` line ~411:

```python
VERSION = "vX.Y.Z"
```

Commit:

```powershell
git add gui.py
git commit -m "chore: bump version to vX.Y.Z"
git push origin main
```

### Step 2 — Build the exe

**Close any running TravelportAuto.exe first** — the zip step will fail if the exe
is locked by a running process.

```powershell
.\build_app.ps1
```

### Step 3 — Zip the output with the correct version name

```powershell
.\package_release.ps1 -Version vX.Y.Z
```

Writes `dist\TravelportAuto-vX.Y.Z-windows.zip` with only the shipped files
(exe, `_internal`, `agent_config.json`, `commands.txt`, `preferences.json`). It
refuses to run if gui.py's VERSION differs, the build is older than gui.py, or the
exe is in use, and aborts if any runtime file slips in.

**Never zip `dist\TravelportAuto\*` directly:** build_app.ps1 restores your local
`data\` folder (logs, scrapes, reports) and `_tpa_update.log` into that folder.

### Step 4 — Create the GitHub Release and upload the zip

```powershell
gh release create vX.Y.Z dist/TravelportAuto-vX.Y.Z-windows.zip --title "TravelportAuto vX.Y.Z" --notes "- Change 1`n- Change 2"
```

Or if the release was already created on GitHub first:

```powershell
gh release upload vX.Y.Z dist/TravelportAuto-vX.Y.Z-windows.zip --clobber
```

Verify only one asset exists after upload:

```powershell
gh release view vX.Y.Z --json assets --jq '.assets[].name'
```

If an old/wrong asset appears, delete it:

```powershell
gh release delete-asset vX.Y.Z TravelportAuto-OLD-NAME.zip --yes
```

### Step 5 — Verify the downloads page

The Vercel downloads page auto-refreshes from the GitHub Releases API every hour
(ISR `revalidate: 3600`). After the release is published, wait up to 60 minutes or
append `?_vercel_no_cache=1` to the URL to force an immediate refresh.

URL: `https://aviation-inventory-pricing-intellig.vercel.app/downloads`

The new version should appear as "Latest" with a working download button.

### Common mistakes (from v1.5.1)

| Mistake | Fix |
| --- | --- |
| Build done before bumping VERSION in gui.py | Always bump + commit first, then build |
| Zip named with wrong version (e.g. v1.5.0 instead of v1.5.1) | Name the zip manually with the correct version in Step 3 |
| Running exe locks the zip step | Close TravelportAuto.exe before Compress-Archive |
| `gh release upload` says "release not found" | Use the tag with `v` prefix: `v1.5.1` not `1.5.1` |
| `cd /c/Users/...` fails | That syntax is Git Bash only; in PowerShell use plain `cd` or just run `gh` from the current directory |
| Downloads page still shows old version | ISR cache — wait up to 1 hour or add `?_vercel_no_cache=1` |

---

## Housekeeping

When an item here moves from "deferred" to "in progress," move it into the active
todo list for that session. When it ships, delete it from this file (not into a
"done" log — that belongs in `git log`).
