# PFAMS — Deployment Notes (Vercel + Supabase)

These steps deploy the December 2026 audit changes safely. Nothing in this
release deletes or rewrites existing data.

## 1. What changes on deploy

| Area | Change | Data impact |
|------|--------|-------------|
| Database | 2 new migrations (`accounts.0002`, `core.0003`) | **None.** Both only update Django's field metadata (upload path function, choice labels). On PostgreSQL they execute no SQL; see the `sqlmigrate` output in `docs/testing_report.md`. |
| Python packages | `uv.lock` regenerated so it includes `django-storages` and `boto3` | Required for Supabase Storage on Vercel. |
| Static files | `style.css`, `service-worker.js` (cache version bumped to `v4`) | Browsers refresh cached assets automatically. |
| Templates | Landing page redesign, form error display, wallet field on transactions | None. |

## 2. Before deploying

1. **Back up the database** (rollback point). Supabase dashboard → Database → Backups,
   or from a machine with the connection string:
   ```bash
   pg_dump "$DIRECT_URL" --format=custom --file=pfams_backup_$(date +%Y%m%d).dump
   ```
2. **Set the storage variables in Vercel** (Project → Settings → Environment Variables).
   They must exist in Vercel itself; the local `.env` is not deployed.
   Required names are listed in `docs/api_requirements.md` §2:
   `USE_SUPABASE_STORAGE`, `SUPABASE_URL`, `SUPABASE_STORAGE_BUCKET`,
   `SUPABASE_S3_ACCESS_KEY_ID`, `SUPABASE_S3_SECRET_ACCESS_KEY`, `SUPABASE_S3_REGION`.
3. Confirm `SECRET_KEY`, `ALLOWED_HOSTS` and `DATABASE_URL` are set in Vercel.

## 3. Deploy

1. Commit and push the changes on a branch, open a pull request, and let Vercel
   build a **Preview** deployment.
2. Run the migrations against Supabase **from a trusted machine** using the
   session/direct connection (not the transaction pooler):
   ```bash
   # PowerShell: $env:DATABASE_URL = "<DIRECT_URL value>"; $env:DB_ENGINE = "django.db.backends.postgresql"
   python manage.py migrate --plan     # review: should list accounts.0002 and core.0003 only
   python manage.py migrate
   ```
3. Verify storage with the same environment variables as Vercel:
   ```bash
   python manage.py check_storage --write-test
   ```
4. On the Preview URL: sign in, add a wallet, try adding the same wallet name
   again (expect a validation message, not an error page), upload a profile photo.
5. Merge to `main` to deploy to Production.

## 4. DEBUG must be turned off — read before changing it

`DEBUG` currently defaults to `True` when the variable is not set. With
`DEBUG=True` in production, any unexpected error shows a full Django traceback
page to visitors. That is how the original wallet `IntegrityError` page was seen.

The default was **intentionally not changed in code**. When `DEBUG=False`, static
files are served by WhiteNoise's `CompressedManifestStaticFilesStorage`, which
requires `python manage.py collectstatic` to have run during the build. The
`staticfiles/` folder is git-ignored and no build step was found in the repository,
so flipping `DEBUG` without that step would break every page.

Safe procedure:
1. Make sure the Vercel build runs `collectstatic`. For example, add a build
   command in Vercel → Project → Settings → Build & Development Settings:
   `python manage.py collectstatic --noinput`
   (the Vercel Python runtime also supports a build script; follow the current
   Vercel Django documentation).
2. Deploy a Preview with `DEBUG=False` and check that CSS and icons load.
3. Then set `DEBUG=False` for Production.

With `DEBUG=False`, errors show the app's own `500.html`, and the details go to the
Vercel function logs.

## 5. Custom domain

If you add a domain other than `*.vercel.app`, add it to `ALLOWED_HOSTS` (env var)
and to `CSRF_TRUSTED_ORIGINS` in `personal_finance/settings.py`, or form submissions
will fail with a CSRF error.

## 6. Rollback

| Change | How to revert |
|--------|---------------|
| Code | `git revert <commit>`, or redeploy the previous deployment from the Vercel dashboard (Deployments → ⋯ → *Promote to Production*). |
| Migrations | `python manage.py migrate accounts 0001` and `python manage.py migrate core 0002`. Both are metadata-only, so reverting is instant and loses no data. |
| Database (worst case) | `pg_restore --clean --dbname "$DIRECT_URL" pfams_backup_YYYYMMDD.dump` from the backup taken in step 2.1. |
| Original project | The untouched original archive `truker.zip` is kept next to the project folder, and git commit `330954d` is the pre-audit state. |

Profile photos uploaded after this release are stored under
`profile_photos/<user id>/`. Older photos keep their existing paths and keep working.
Rolling back the code doesn't affect either.
