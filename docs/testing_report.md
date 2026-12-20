# PFAMS — Testing Report

**Date:** 20 December 2026
**Environment:** Windows 11, Python 3.11.0, Django 5.0.6, project virtualenv `.venv`
(installed from `requirements.txt` plus `boto3`).

## Test environment safety

* Database: the local **SQLite** file (no `DB_ENGINE` in `.env`). Django's test runner
  creates and destroys a separate test database. Supabase PostgreSQL was **never contacted**.
* Upload storage: `USE_SUPABASE_STORAGE=False` was set in the process environment for
  every command. The local `.env` enables the live Supabase bucket, so this override
  prevents test uploads from reaching production storage. `.env` was not edited.
* Before applying migrations locally, the database was copied to
  `db.sqlite3.pre-audit.bak`. Afterwards, every table has the same row count as the
  backup; only `django_migrations` gained the 2 new entries.

## Results summary

| Check | Result |
|-------|--------|
| `manage.py check` | **Pass** — "System check identified no issues (0 silenced)." |
| `manage.py check --deploy` (with `DEBUG=False`) | 1 warning: `security.W009`, local `SECRET_KEY` shorter than 50 characters. Not changed (credential). Verify the production value. |
| `manage.py makemigrations --dry-run` | 2 new migrations from this audit (created). Pre-existing drift in 5 other apps, also present on the untouched baseline (see audit report §7). |
| Migration SQL on PostgreSQL | `accounts.0002` → **0 statements**; `core.0003` → **0 statements** (rendered with the PostgreSQL schema editor in collect-only mode, no connection). |
| `manage.py migrate` (local SQLite) | **Pass** — both applied. |
| Full test suite | **120 tests, 120 passed** in 141 s |
| Baseline suite (untouched commit `330954d`, run in a separate worktree) | 67 tests, 66 passed, **1 error before any change** (see below) |
| Local server smoke (`runserver`) | `/`, `/accounts/login/`, `/accounts/register/`, `/static/css/style.css`, `/service-worker.js` → 200; `/dashboard/`, `/wallets/add/` → 302 to login when signed out. No errors in the server log. |

### Pre-existing test issues and how they were resolved

| Test | Baseline result | Cause | Resolution |
|------|-----------------|-------|------------|
| `test_supabase_config…test_supabase_storage_uses_private_signed_s3_urls` | **Error** (`NameError: SUPABASE_STORAGE_QUERYSTRING_AUTH`) | The test patches most storage settings but not two that only exist when `USE_SUPABASE_STORAGE` is on in the environment | Test now patches those two as well; it no longer depends on the developer's `.env`. |
| `test_views…test_unconfigured_profile_storage_shows_actionable_error` | Passed on baseline; failed after the change | Intentional behaviour change: when photo storage is missing, the other profile fields are now **saved** (previously the whole form was discarded) | Assertion updated to follow the redirect and check that the same message is shown and `full_name` was saved. |

## Test inventory

| File | Tests | Origin |
|------|-------|--------|
| `tests/test_analytics.py` | 4 | existing |
| `tests/test_api.py` | 9 | existing |
| `tests/test_models.py` | 5 | existing |
| `tests/test_new_features.py` | 9 | existing |
| `tests/test_permissions.py` | 11 | existing |
| `tests/test_reports_import.py` | 6 | existing |
| `tests/test_supabase_config.py` | 8 | existing (1 fixed) |
| `tests/test_views.py` | 15 | existing (1 updated) |
| `tests/test_audit_fixes.py` | 47 | **new** |
| `tests/test_page_smoke.py` | 6 | **new** |
| **Total** | **120** | |

## What the new tests verify

**Wallet duplicate handling (`WalletDuplicateNameTests`, 8 tests):**
duplicate name rejected with a message (no 500); case-insensitive; inactive-wallet
explanation; **two different users can use the same name**; rename into an existing
name rejected; saving without renaming allowed; legacy "Tigo"/"tigo" pair stays
editable; simulated concurrent submission (form check bypassed) caught at the
database constraint and shown as a form error.

**Multi-user isolation (`UserIsolationTests`, 6 tests):** editing, deactivating or
activating another user's wallet by changing the URL ID → **404**, record unchanged;
lists and dashboard show only the user's own data; cannot record income into, or
transfer from, another user's wallet; API rejects another user's private category
(400); API lists only own income.

**Financial logic:** wallet balance after linked income/expense is exact to the cent
(`1000.00 + 250.50 − 100.25 = 1150.25`) in both the property and the annotated query;
inactive wallets are excluded from totals and net worth while their transactions are
kept; inactive wallets are not offered for new transactions. Budget thresholds:
79.99% OK · 80% warning · **exactly 100% warning** · 135% exceeded (bar capped at
100, label 135).

**Profile photos (`ProfilePhotoTests`, 4 tests; local temporary storage):** a valid
PNG is stored as `profile_photos/<user id>/<random>.png` (the original name
`../../my holiday.png` is not used); a shell script disguised as `.png` is
rejected with a visible error; an oversized file is rejected; with storage
unavailable, the other profile fields are saved and the user is warned. A receipt
upload with storage unavailable shows a message instead of a 500.

**Security:** external `next=` ignored on login, local `next=` followed; external
`Referer` ignored on language switch; spoofed `X-Forwarded-For` doesn't break login
and the audit entry is written; error messages render as `alert-danger`; multiple
registrations get distinct IDs, each with its own profile; analytics pages escape
`</script>` and HTML in user-entered names.

**Robustness:** malformed filters on income/expense/transaction lists → 200; bad API
date → 400; bad `months` → 200; logged-out JSON endpoint → 401; CSV import with a bad
middle row imports the other 2; over-long CSV descriptions flagged; backup exported by
one user and restored by another keeps category, wallet and budget, assigned to the
restoring user, and leaves the original user's data untouched; corrupt backup shows a
friendly error.

**Notifications:** budget-exceeded alert repeats in a new month but not twice in the
same month; goal milestone not suppressed by "TSh 250,000" in an older message.

**Goals API:** creating, editing and deleting a contribution keeps the goal total at
100 → 250 → 0; contributing to another user's goal → 400.

**Every page (`test_page_smoke.py`):** 45 authenticated pages (all list, detail, create,
edit and confirm-delete screens, analytics, reports, backup) return 200 with realistic
data; dashboard period/type filters including invalid custom dates; CSV, Excel, PDF and
JSON backup downloads; public pages for visitors; dashboard redirects visitors to login.

## Not tested (and why)

| Item | Reason |
|------|--------|
| Uploads to the real Supabase bucket | Deliberately avoided: tests must not write to production storage. Run `python manage.py check_storage --write-test` with the Vercel variables to verify. |
| Behaviour on Vercel / Supabase PostgreSQL | Requires deployment access. The migrations were verified to emit no SQL on PostgreSQL. |
| Password-reset email delivery | SMTP isn't configured (console backend). |
| Visual layout in real browsers and phones; browser console | No browser automation was available in this environment. Pages were verified by server-side rendering tests and markup review only. Recommended: check the landing page, dashboard and forms at 375 px, 768 px and 1440 px widths. |
| Offline / service-worker flow in a browser | Requires a browser. The server-side sync endpoint is covered by the existing `test_api.py` tests. |

## How to re-run

```powershell
cd truker
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt boto3
$env:USE_SUPABASE_STORAGE = "False"   # keep test uploads off the live bucket
.venv\Scripts\python manage.py check
.venv\Scripts\python manage.py test tests
```
