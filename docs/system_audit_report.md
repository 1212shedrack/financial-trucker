# PFAMS — System Audit and Upgrade Report

**Date:** 20 December 2026
**Scope:** Full inspection, bug fixing, security review and UI refresh of the
Personal Financial Analytics and Management System (Django).
**Baseline:** git commit `330954d` (working tree was clean before any change).
The original archive `truker.zip` is untouched next to the project folder.

Related documents: [`api_requirements.md`](api_requirements.md) ·
[`testing_report.md`](testing_report.md) · [`deployment_notes.md`](deployment_notes.md)

---

## 1. Summary

Every application, model, view, form, URL configuration, serializer, template,
stylesheet and script in the project was read before any change was made. The two
reported production errors were traced to their root causes and fixed:

1. **`IntegrityError at /wallets/add/`.** The wallet form never checked the
   per-user unique constraint, so a duplicate name reached the database. The
   form now checks names per user and case-insensitively, explains when the name
   belongs to a deactivated wallet, and turns a simultaneous-submission race into
   a form error.
2. **"Profile photo storage is not configured on the server."** On Vercel,
   uploads require Supabase Storage variables that exist in the local `.env`
   (not deployed) but evidently not in the Vercel environment. Separately, the
   deployment lockfile `uv.lock` was missing `django-storages` and `boto3`.
   The lockfile was regenerated, diagnostics were added (`manage.py check_storage`),
   and profile edits are no longer lost when photo storage is unavailable. **The
   administrator must still add the storage variables in Vercel.** That step can't
   be done from the code (see `api_requirements.md` §2).

The audit also found and fixed **19 further defects**: functional, financial-accuracy
and security. The UI was refreshed: the landing page was redesigned, and decorative
gradients, glows, animations and emoji were removed. 53 new automated tests were
added. All 120 tests pass (see `testing_report.md`).

No credentials, `.env` files, database records or existing migrations were changed.

---

## 2. Architecture review

**Stack:** Django 5.0 · Django REST Framework · PostgreSQL on Supabase (SQLite
locally) · Supabase Storage via `django-storages` S3 · WhiteNoise · Bootstrap 5 +
Bootstrap Icons + Chart.js (vendored, works offline) · pandas/NumPy for analytics ·
openpyxl/xlsxwriter/reportlab for exports · deployed on Vercel (ASGI entrypoint in
`pyproject.toml`).

| App | Responsibility | Key models |
|-----|----------------|------------|
| `core` | Landing, dashboard, language switch, audit log, REST API (`/api/`), offline sync endpoint, storage placeholder, template filters | `AuditLog`, `OfflineSyncReceipt` |
| `accounts` | Registration, login/logout, password change/reset, profile and photo | `UserProfile` (1:1 with `auth.User`, auto-created by signal) |
| `accounts_wallet` | Wallets (cash, bank, mobile money) and transfers; balances are computed, not stored | `Account`, `Transfer` |
| `transactions` | Income, expenses, categories (per-user + shared defaults), recurring items | `Income`, `Expense`, `Category`, `RecurringTransaction` |
| `budgets` | Category spending limits with 80% / 100% thresholds | `Budget` |
| `goals` | Savings goals and contributions | `FinancialGoal`, `GoalContribution` |
| `debts` | Loans and receivables with repayments | `Debt`, `DebtRepayment` |
| `analytics` | Summaries, trends, net worth, health score, forecast, calendar (pandas/NumPy) | — (service only) |
| `notifications` | In-app alerts (budget, recurring, goal milestones) | `Notification` |
| `reports` | CSV/Excel/PDF export, CSV import with preview, JSON backup/restore | — |

**Data flow:** HTML form → class-based `View` → `ModelForm` (validation, per-user
querysets) → model `save()` → database. Every view requires login and fetches
objects with `get_object_or_404(Model, pk=pk, user=request.user)`, so a modified
URL ID returns 404 for other users' records. The REST API (`UserOwnedMixin`)
filters every queryset by `request.user`. The PWA (`static/js/offline.js`) queues
income/expense forms in IndexedDB while offline and posts them to `/api/sync/`,
which re-validates them with the same Django forms and deduplicates by `client_id`.

**Balances** are derived as opening balance + income − expenses ± transfers
(`Account.current_balance` and `with_current_balance()` annotation). They're never
stored, so they can't drift. **Net worth** = active wallet balances + receivables
remaining − loans remaining. **Money** is stored as `DecimalField(15, 2)`; summation
happens in the database as `Decimal`.

**Identity:** all tables use auto-increment `BigAutoField` primary keys (globally
unique). Every financial table has a non-null `user` foreign key with
`on_delete=CASCADE`. Business uniqueness is per user: `Account (user, name)`,
`OfflineSyncReceipt (user, client_id)`.

---

## 3. Bugs identified, root causes and fixes

Severity: **H** = data loss, security or crash · **M** = wrong behaviour · **L** = minor.

| # | Sev | Bug | Root cause | Fix |
|---|-----|-----|------------|-----|
| 1 | H | `IntegrityError` page when adding a wallet with an existing name | `unique_together (user, name)` is skipped by `ModelForm.validate_unique()` because `user` isn't a form field. Deactivated wallets are hidden but still hold their name. | `AccountForm.clean_name()` checks per user, case-insensitively, with a specific message for inactive wallets. The view catches `IntegrityError` from concurrent submits as a form error. Names that aren't changed on edit skip the check, so the existing case-variant pair in the data (user 6 has "Tigo" and "tigo") stays editable. |
| 2 | H | Profile photo upload fails on Vercel | Supabase Storage variables missing from the Vercel environment. `uv.lock` lacked `django-storages`/`boto3`. | Lockfile regenerated. Missing variable *names* are logged and shown by `manage.py check_storage`. Profile details are saved even if the photo can't be. Requirement documented. |
| 3 | H | Income/expense never affected wallet balances from the UI | Migration `0002` added `Income.account`/`Expense.account`, but the forms never exposed the field. | Added an "Account" select, limited to the user's active wallets (plus the record's current wallet when editing). Added to the API serializers. |
| 4 | H | Cross-user data reference through the API | Serializer `category` (and `goal`, `account`) fields accepted any primary key, so another user's private category could be linked and its name read back via `category_name`. | `UserScopedFieldsMixin` limits related querysets to the requesting user (+ shared defaults for categories). |
| 5 | H | Open redirect after login | `redirect(request.GET['next'])` without validation | `url_has_allowed_host_and_scheme()`; falls back to the dashboard. |
| 6 | H | Open redirect in language switch | Redirected to the unvalidated `Referer` header | Same validation as #5. |
| 7 | H | CSV import fails completely on PostgreSQL when one row is bad | Errors caught inside one `atomic()` block without a savepoint; PostgreSQL aborts the transaction, so all later rows fail | Savepoint per row. The validator now also rejects over-long descriptions and huge amounts, and maps unknown payment methods to "other". |
| 8 | M | Budget at exactly 100% showed green ("OK") | `percentage_used` is capped at 100, so `80 <= pct < 100` was false and `spent > amount` was false | `is_warning` uses the exact ratio: ≥ 80% and not exceeded. Labels show the uncapped percentage (e.g. "135% used"). |
| 9 | M | Budget-exceeded / warning alerts were sent only once, ever | Dedupe matched any past notification with the category name | Dedupe within the current calendar month, by exact title. |
| 10 | M | Recurring-due reminder sent only for the first occurrence | Same "forever" dedupe | Dedupe per title and due date. |
| 11 | M | Goal milestones could be skipped | Dedupe used `message__icontains="25"`, which also matches "TSh 250,000" | Matches the exact phrase "reached 25% of your". |
| 12 | M | Error flash messages were unstyled | `messages.error` → CSS class `alert-error`, which doesn't exist in Bootstrap | `MESSAGE_TAGS = {ERROR: 'danger'}` |
| 13 | M | Profile form validation errors were invisible | Template rendered fields but never their errors | Error text under every field. |
| 14 | M | Malformed filter URLs caused 500 errors | Raw `GET` values passed to the ORM (`?category=abc`, bad dates or amounts) | Values parsed and validated; invalid ones ignored. The API returns 400 for bad dates. |
| 15 | M | Backup/restore lost categories, wallet links and budgets; could crash | Export omitted category/account names and budget dates; restore used `get_or_create` (crashes on same-name categories) | Export v1.1 includes them; restore resolves names, accepts older v1.0 files, shows a safe error message. |
| 16 | M | API contribution edit/delete left goal totals wrong | `perform_update`/`perform_destroy` not overridden | Goal total adjusted by the delta, under a row lock. |
| 17 | M | Concurrent goal contributions could overwrite each other | Read-modify-write without a lock | `select_for_update()` in both the web view and the API. |
| 18 | M | Landing page "Everything You Need" section was empty | Template looped over a `features` variable the view never provides | Landing page rebuilt with real content. |
| 19 | L | Self-XSS via category names / income sources in the analytics page | `json.dumps(...)` + `|safe` inside `<script>` | Switched to `json_script`. |
| 20 | L | Spoofed `X-Forwarded-For` could break login on PostgreSQL | Unvalidated value written to `GenericIPAddressField` | IP validated. Audit-log write failures are logged and never break the request. |
| 21 | L | Debts accepted zero/negative principal, negative interest, due date before start | Only HTML `min` attributes | Server-side validation. |
| — | L | Smaller items | — | JSON 401 instead of a login redirect for analytics/notification JSON endpoints; `months` parameter bounded; password-reset email uses `DEFAULT_FROM_EMAIL` and logs failures; image validator handles decompression bombs and empty files; amounts on analytics pages now use thousands separators; "Recent Transfers" card on Wallets was empty; grammar fix "An active goal". |

---

## 4. Files modified

| File | Reason | Change | Expected behaviour |
|------|--------|--------|--------------------|
| `accounts_wallet/forms.py` | Bug 1 | `AccountForm(user=…)`, `clean_name()` per-user duplicate check | Friendly message instead of a server error |
| `accounts_wallet/views.py` | Bug 1 | `_save_account()` with `IntegrityError` handling; recent transfers in list | No 500 on duplicates or races |
| `accounts/models.py` | Upload security | `profile_photo_upload_to()` random per-user file names | `profile_photos/<uid>/<uuid>.png` |
| `accounts/forms.py` | UX | `accept` attribute on the photo input | File picker shows images only |
| `accounts/views.py` | Bugs 2, 5 | Savepoint around save, partial save when storage missing, safe `next`, reset email sender | See table above |
| `transactions/forms.py` | Bug 3 | `account` field with per-user queryset; tidied category querysets | Wallet balances move with transactions |
| `transactions/views.py` | Bugs 3, 14 | Validated filters, savepoints, storage-specific error message | No 500s on bad input |
| `transactions/services.py` | Upload security | Empty-file and decompression-bomb handling | Rejects malicious images cleanly |
| `core/serializers.py` | Bugs 3, 4 | `UserScopedFieldsMixin`; `account` field | API can't reference other users' records |
| `core/api_views.py` | Bugs 14, 16, 17 | Date validation (400), contribution delta + locking, validated `contribute` date | Consistent goal totals |
| `core/views.py` | Bugs 6, 20 | Safe referer redirect, IP validation, resilient `log_action` | — |
| `core/storage.py` | Bug 2 | Placeholder storage reports missing variable names (log only) | Actionable server logs |
| `core/models.py` | Correctness | `BACKUP_EXPORT` / `BACKUP_RESTORE` audit choices (already being written) | Correct admin labels |
| `personal_finance/settings.py` | Bugs 2, 12 | `SUPABASE_STORAGE_MISSING_SETTINGS`; `MESSAGE_TAGS` | — |
| `budgets/models.py` | Bug 8 | `usage_ratio`, `actual_percentage_used`, corrected `is_warning` | 100% shows amber, >100% red |
| `notifications/services.py` | Bugs 9–11 | Period-scoped and exact-match dedupe; emoji removed | Alerts repeat correctly |
| `notifications/views.py`, `analytics/views.py` | API behaviour, Bug 19 | JSON 401; bounded months; raw data for `json_script` | — |
| `goals/views.py`, `goals/forms.py` | Bug 17, text | Row lock; emoji removed; grammar | — |
| `debts/forms.py` | Bug 21 | Server-side validation | — |
| `reports/services.py`, `reports/views.py` | Bugs 7, 15 | Savepoints, validation, backup v1.1, safe errors | Import/restore robust |
| `uv.lock` | Bug 2 | Regenerated with `uv lock`; adds django-storages, boto3, botocore, s3transfer, jmespath, urllib3. No other version changed. | Vercel installs the storage backend |
| `templates/core/landing.html` | UI | Rebuilt: hero, product preview (labelled "Sample data"), features, steps, security, CTA, footer | Professional landing page, all links work |
| `static/css/style.css` | UI | Design tokens, typography, tabular numbers, focus states; removed gradients, glow, per-card animation and hover lift; landing styles | Calmer, consistent interface |
| `templates/base.html`, `templates/auth_base.html` | UI | Consistent brand mark, `<title>` pattern, text language labels instead of flags, accessible close buttons, quieter SW logging | — |
| `templates/accounts/profile.html`, `accounts/login.html` | Bugs 5, 13 | Field errors; hidden `next` | — |
| `templates/accounts_wallet/account_form.html`, `account_list.html` | Bug 1, UI | Form errors, labels; recent transfers table; neutral summary card | — |
| `templates/transactions/income_form.html`, `expense_form.html` | Bug 3 | Account selector | — |
| `templates/analytics/dashboard.html` | Bug 19 | `json_script` | — |
| `templates/analytics/net_worth.html`, `health_score.html`, `calendar.html` | UI | Gradient removed; `currency` filter (thousands separators) | "TSh 1,500,000" not "TSh 1500000" |
| `templates/budgets/*.html`, `templates/core/dashboard.html` | Bug 8 | Uncapped percentage labels | — |
| `static/js/service-worker.js` | Deploy | Cache version v3 → v4 | Browsers fetch the new CSS/JS |
| `tests/test_supabase_config.py` | Pre-existing error | Also patch two settings that only exist when storage is enabled in the environment | Test passes regardless of `.env` |
| `tests/test_views.py` | Intentional behaviour change | Profile storage test now expects the other fields to be saved | Matches the new, data-preserving behaviour |

## 5. Files created

| File | Purpose |
|------|---------|
| `accounts/migrations/0002_alter_userprofile_profile_photo.py` | Records the new upload-path function. 0 SQL statements on PostgreSQL. |
| `core/migrations/0003_alter_auditlog_action.py` | Records the two new audit choices. 0 SQL statements on PostgreSQL. |
| `core/management/commands/check_storage.py` | Administrator diagnostic for upload storage (prints names, never values). |
| `tests/test_audit_fixes.py` | 47 regression tests for the fixes above. |
| `tests/test_page_smoke.py` | 6 tests that render every page, filter, export and public page. |
| `docs/system_audit_report.md`, `docs/api_requirements.md`, `docs/testing_report.md`, `docs/deployment_notes.md` | Documentation. |

No `integrations/` folders were created. The only external integrations are the
database, storage and email; each is already a single Django setting or module
(`settings.py`, `core/storage.py`). Empty scaffolding for services that don't exist
(for example payments) would add maintenance without function.

## 6. Important files deliberately not modified

| File | Why |
|------|-----|
| `.env`, `.env.example` | Credentials must not be changed. `.env` values were never printed; only variable names and lengths were checked. |
| Existing migrations (`0001`, `0002`, …) | Never rewrite applied migrations. |
| `DEBUG` default in `settings.py` | Changing it on Vercel without a `collectstatic` build step would break all static files. Documented as an administrator action instead (`deployment_notes.md` §4). |
| `staticfiles/`, `static/vendor/` | Generated and third-party files. |
| `prisma/`, `package.json` | Tooling only; not used at runtime. |
| `analytics/services.py` | Logic reviewed and found correct. Totals are summed as `Decimal` in the database and converted to `float` only for chart JSON and display, where TZS values are far below float precision limits. Left unchanged to avoid regressions in charts. |
| `static/js/offline.js` | Reviewed: it sends every form field, so the new `account` field syncs automatically, and the server re-validates it per user. |

## 7. Database changes

* Two metadata-only migrations (see §5), verified to emit **zero SQL** on PostgreSQL.
* No tables, columns, constraints or rows were added, removed or altered.
* **Pre-existing drift (not introduced by this audit):** `makemigrations` reports
  73 pending `AlterField` operations in `accounts_wallet`, `budgets`, `debts`,
  `goals` and `transactions` on the *untouched* baseline as well. They appear to come
  from translated `verbose_name`/`help_text` added to models without migrations. They
  were left alone so this release stays minimal. Recommendation: generate them in a
  separate change, review with `sqlmigrate` against a staging database, then apply.
* Local data check: one user has two wallets whose names differ only by case
  ("Tigo"/"tigo"). This is allowed by the existing case-sensitive constraint, and the
  new validation keeps both editable. No data was modified.

## 8. Security review

**Verified sound (unchanged):** CSRF middleware and tokens on all POST forms;
destructive actions are POST-only; every object lookup is scoped to `request.user`
(checked by tests through URL ID tampering); ORM only (no raw SQL or `.extra()`);
template auto-escaping on; session cookies HttpOnly and Secure when `DEBUG=False`;
`X-Frame-Options: DENY`; HSTS when `DEBUG=False`; password validators enabled;
uploads checked by content (Pillow), type and size; private bucket with signed URLs;
offline sync is idempotent per `(user, client_id)`.

**Fixed:** open redirects (#5, #6), cross-user API references (#4), self-XSS (#19),
header-driven crash (#20), filter-driven 500s (#14), random upload names
(no user-controlled paths), and generic error messages that no longer show exception
text from backup restore.

**Remaining risks / administrator actions:**
1. **`DEBUG` is `True` unless set.** Set `DEBUG=False` in Vercel after enabling
   `collectstatic` (see deployment notes). Until then, unexpected errors show tracebacks.
2. `manage.py check --deploy` warns that the *local* `SECRET_KEY` is shorter than 50
   characters. Confirm the production key is long and random. It was not changed.
3. No login rate limiting. `django-ratelimit` is installed but unused; on serverless it
   needs a shared cache (Redis) to be effective.
4. The service worker caches authenticated pages and clears them on logout. On a shared
   device where the user never logs out, the pages remain in that browser's cache.

## 9. External services

See [`api_requirements.md`](api_requirements.md). Summary: Supabase PostgreSQL
(configured), **Supabase Storage (variables must be added in Vercel)**, **SMTP email
(not configured, so password-reset emails are only printed to logs)**. Redis is optional
and unused. No payment gateway is used or needed.

## 10. Testing results

See [`testing_report.md`](testing_report.md). Short version: Django system check
clean; **120 / 120 tests pass** (67 pre-existing + 53 new). On the untouched
baseline, 1 of the 67 pre-existing tests already errored; that test was made
environment-independent. Migrations verified metadata-only. Not tested: live Vercel/Supabase behaviour (needs production
credentials and access) and in-browser visual checks (no browser available in
this environment).

## 11. Remaining issues (not fixed, with reason)

| Issue | Why not fixed now |
|-------|-------------------|
| Storage variables on Vercel | Needs the administrator's Supabase credentials and Vercel access. |
| `DEBUG` default | Needs a verified `collectstatic` build step first. |
| Pre-existing migration drift (§7) | Out of scope for a minimal-risk release; needs staging review. |
| Monthly budgets track only the month of their `start_date` | Current behaviour is consistent and tested; making budgets roll over each month is a product decision. |
| Debt balance excludes interest | `interest_rate` is stored but not applied; adding amortisation is a feature, not a fix. |
| Password-reset email delivery | Needs SMTP credentials (`api_requirements.md` §3). |
| Swahili translations for new landing-page text | New strings fall back to English; `locale/sw/LC_MESSAGES/django.po` needs translating and recompiling. |
| Visual QA on real devices | Layouts use responsive Bootstrap grids and were checked in markup and tests, but not in a real browser here. |

## 12. Deployment and rollback

See [`deployment_notes.md`](deployment_notes.md). Rollback is `git revert`,
or promoting the previous Vercel deployment. The two migrations revert instantly
(`migrate accounts 0001`, `migrate core 0002`) with no data impact. A local copy of
the pre-audit SQLite database was saved as `db.sqlite3.pre-audit.bak` (git-ignored).
