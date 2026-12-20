# PFAMS — External Services and Configuration Requirements

This document lists every external service PFAMS depends on, what it is used for,
where it is integrated, and which environment variables the administrator must
provide. **No credentials are stored in this document or in the source code.**
Values belong in the Vercel project settings (production) or in the local `.env`
file (development), which is git-ignored.

| # | Service | Required? | Status in code |
|---|---------|-----------|----------------|
| 1 | Supabase PostgreSQL | Required in production | Integrated (`personal_finance/settings.py`) |
| 2 | Supabase Storage (S3-compatible) | Required for uploads on Vercel | Integrated (`settings.py`, `core/storage.py`) |
| 3 | SMTP email provider | Required for password reset | Integrated (Django email backend) |
| 4 | Vercel (hosting) | Required | Configured via `pyproject.toml` `[tool.vercel]` |
| 5 | Redis cache | Optional, not used | Package installed only |
| 6 | Payment gateway (M-Pesa, Airtel Money, etc.) | Not required | Not integrated |

---

## 1. Supabase PostgreSQL (database)

**Purpose:** Stores all users, wallets, transactions, budgets, goals, debts and notifications.

**Integrated in:** `personal_finance/settings.py` → `build_database_config()`.

**How it is selected:**
- Locally, if `DB_ENGINE` is unset (the default), Django uses the SQLite file `db.sqlite3`.
- On Vercel (`VERCEL=1`, set automatically by Vercel), or when `DB_ENGINE` is not SQLite,
  `DATABASE_URL` is parsed and PostgreSQL is used.

| Variable | Required | Description |
|----------|----------|-------------|
| `DATABASE_URL` | Yes (production) | Supabase connection string. The transaction pooler (port 6543) is supported; server-side cursors are disabled for it. |
| `DIRECT_URL` | Recommended | Session/direct connection string, used when running `migrate` (poolers can break long migrations). Not read by Django automatically; use it as `DATABASE_URL` when you run migrations. |
| `DB_SSLMODE` | No (default `require`) | SSL mode if not included in the URL. |

---

## 2. Supabase Storage (profile photos, receipts, income attachments)

**Purpose:** Vercel's filesystem is read-only and temporary, so uploaded files
cannot be saved to disk there. PFAMS stores them in a **private** Supabase Storage
bucket through its S3-compatible API and serves them with time-limited signed URLs.

**Integrated in:**
- `personal_finance/settings.py` → `build_default_storage_config()`
- `core/storage.py` → `UnconfiguredStorage` (safe placeholder when credentials are missing)
- `core/management/commands/check_storage.py` → diagnostics
- Python packages: `django-storages[s3]` and `boto3` (`requirements.txt`, `pyproject.toml`, `uv.lock`)

**Root cause of "Profile photo storage is not configured on the server."**
This message appears when the app runs on Vercel and at least one of the
variables below is missing from the Vercel environment. The local `.env` file is
**not** deployed (it is git-ignored), so every variable must also be added in
*Vercel → Project → Settings → Environment Variables*. In addition, the
deployment lockfile (`uv.lock`) did not contain `django-storages`/`boto3`; it has
been regenerated (see `docs/deployment_notes.md`).

| Variable | Required | Description |
|----------|----------|-------------|
| `USE_SUPABASE_STORAGE` | Yes | `True`. (Defaults to `True` on Vercel.) |
| `SUPABASE_URL` | Yes | Project URL, e.g. `https://<project-ref>.supabase.co`. |
| `SUPABASE_STORAGE_BUCKET` | Yes | Name of a **private** bucket, e.g. `pfams-private-uploads`. |
| `SUPABASE_S3_ACCESS_KEY_ID` | Yes | S3 access key ID (Supabase → Project Settings → Storage → S3 Connection → *New access key*). |
| `SUPABASE_S3_SECRET_ACCESS_KEY` | Yes | Matching S3 secret key. Shown only once when created. |
| `SUPABASE_S3_REGION` | Yes | The region shown on the same S3 Connection page (for example `<region shown in Supabase>`). |
| `SUPABASE_S3_ENDPOINT` | No | Derived from `SUPABASE_URL` automatically. Override only if Supabase shows a different endpoint. |
| `SUPABASE_STORAGE_QUERYSTRING_AUTH` | No (default `True`) | Keep `True` so files stay private and are served by signed URL. |
| `SUPABASE_STORAGE_URL_EXPIRE` | No (default `604800`) | Signed URL lifetime in seconds (max 7 days). |

**Setup steps**
1. Supabase dashboard → Storage → *New bucket* → name it, leave **Public** off.
2. Project Settings → Storage → S3 Connection → enable, then create an access key.
3. Add all variables above in Vercel for the *Production* (and *Preview*, if used) environments.
4. Redeploy.
5. Verify (in an environment with the same variables):
   `python manage.py check_storage --write-test`
   This prints variable *names* only, never values, writes a tiny test file and deletes it.

**Upload rules enforced by the app:** images must be real JPEG/PNG/GIF files
(content is verified with Pillow, not just the extension), max 5 MB; profile
photos are stored as `profile_photos/<user id>/<random>.ext`.

---

## 3. Email delivery (SMTP)

**Purpose:** Sends password-reset links (`accounts/views.py` → `PasswordResetRequestView`).

**Current state:** The default backend is `console`, which only prints emails to the
server log, so **password reset emails are not delivered** until SMTP is configured.
Delivery failures are logged and are not shown to the visitor.

| Variable | Required | Description |
|----------|----------|-------------|
| `EMAIL_BACKEND` | Yes | `django.core.mail.backends.smtp.EmailBackend` |
| `EMAIL_HOST` | Yes | e.g. `smtp.gmail.com`, `smtp.sendgrid.net`, `smtp-relay.brevo.com` |
| `EMAIL_PORT` | Yes | Usually `587` |
| `EMAIL_USE_TLS` | Yes | `True` for port 587 |
| `EMAIL_HOST_USER` | Yes | SMTP username |
| `EMAIL_HOST_PASSWORD` | Yes | SMTP password or app-specific password (e.g. a Gmail App Password) |
| `DEFAULT_FROM_EMAIL` | Yes | Sender address on a domain you control |

Any SMTP provider works; no code change is needed to switch provider.
A transactional provider is recommended for deliverability. Many have free tiers;
check current pricing before subscribing.

---

## 4. Vercel (hosting)

| Variable | Required | Description |
|----------|----------|-------------|
| `SECRET_KEY` | Yes | Long random value, different from development. |
| `DEBUG` | Yes | **Must be `False` in production** (see `docs/deployment_notes.md` for the static-files prerequisite). |
| `ALLOWED_HOSTS` | Yes | Comma-separated, e.g. `your-app.vercel.app,.vercel.app` |
| `VERCEL` | Set by Vercel | Enables PostgreSQL and remote storage defaults. |

`CSRF_TRUSTED_ORIGINS` already includes `https://*.vercel.app`. If a custom
domain is added, it must be added to `CSRF_TRUSTED_ORIGINS` in `settings.py`.

---

## 5. Redis (optional, not in use)

`django-redis` is installed and `REDIS_URL` exists in `.env.example`, but the app
uses the in-process `LocMemCache`. No action required. If a shared cache is ever
needed (for example rate limiting across serverless instances), a hosted Redis
URL would be supplied as `REDIS_URL` and `CACHES` updated.

---

## 6. Payment gateways (not integrated)

PFAMS **records** M-Pesa, Airtel Money, Tigo Pesa, Halotel and bank transactions
manually entered by the user. It does not move money and does not connect to any
payment or mobile-money API. No payment credentials are required.

If automatic import of mobile-money statements is wanted in the future, it would
require a commercial agreement with each provider (e.g. Vodacom M-Pesa Open API)
and would be implemented as a new module. This is a product decision and has
deliberately not been scaffolded.

---

## Not used: Prisma / Node

`package.json` and `prisma/schema.prisma` are only for inspecting the database
with Prisma Studio. The running application does not use them. They need no
credentials beyond `DATABASE_URL`/`DIRECT_URL`.
