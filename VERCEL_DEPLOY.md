# ProNet ko Vercel par deploy karna

## Zaroori baat (Vercel ki limits)
- Vercel serverless hai: **disk save nahi hoti** -> uploads (photos, article images, verification files) ke liye S3-compatible bucket zaroori hai (Cloudflare R2 free tier theek hai).
- Ek request ki body max **4.5 MB** -> bari images/videos/reels upload nahi hongi. Chhoti images theek hain.
- Background threads aur ffmpeg nahi -> video conversion nahi hogi (mp4/webm seedha chalti hain).
- Database SQLite nahi chalegi -> Neon Postgres use karein.

## 1) Neon database
1. neon.tech -> project -> **Connection string** (Pooled connection) copy karein. Format: `postgresql://user:pass@ep-xxx-pooler.region.aws.neon.tech/neondb?sslmode=require`

## 2) Bucket (Cloudflare R2)
1. Cloudflare -> R2 -> bucket `pronet-files` banayen.
2. Bucket Settings -> **Public access (r2.dev)** enable karein -> `S3_PUBLIC_URL` woh `https://pub-xxxx.r2.dev` hai.
3. R2 -> Manage API Tokens -> Object Read & Write token -> Access Key ID / Secret.
4. `S3_ENDPOINT_URL` = `https://<ACCOUNT_ID>.r2.cloudflarestorage.com`
   (Verification files `private/` folder me jati hain aur signed link se hi khulti hain.)

## 3) Vercel project
1. Vercel -> Add New -> Project -> GitHub repo `dotpro_social` import.
2. Framework Preset: **Other**. Root Directory: repo ka root (jahan `manage.py` hai). Build/Output settings khali chhor dein.
3. Environment Variables: `.env.vercel.example` ki list ke mutabiq daalein.
4. Deploy.

## 4) Tables banana (apne PC se, ek baar)
```
venv\Scripts\activate
pip install -r requirements.txt
set DATABASE_URL=postgresql://...neon...?sslmode=require
python manage.py migrate
python manage.py createsuperuser
```
Har naye migration ke baad yahi `migrate` dobara chalayen.

## SECRET_KEY banane ka command
```
python -c "from django.core.management.utils import get_random_secret_key as g; print(g())"
```

## Masail
- 500 error: Vercel -> Deployments -> Logs dekhein. Test ke liye `DEBUG=1` kar ke redeploy.
- "CSRF verification failed": `CSRF_TRUSTED_ORIGINS` me apna exact https domain daalein.
- Images nahi dikh rahin: R2 public access aur `S3_PUBLIC_URL` check karein.
- Daily jobs (`settle_results`, `settle_sessions`): Vercel Cron ya GitHub Actions se chalayen.

## Live sessions (optional variable)
| Name | Value |
|---|---|
| `LIVE_TURN_URLS`, `LIVE_TURN_SECRET` | Optional. Your own coturn server so live rooms connect on strict networks (see LIVE_OWN_SERVER.md). `LIVE_MAX_PARTICIPANTS` (default 8) and `LIVE_MAX_SPEAKERS` (default 4) are optional too. |

Run `NEON_UPDATE_live.sql` once in the Neon SQL Editor before the live pages are used.

## Phase 27 — optional environment variables (Vercel → Settings → Environment Variables)

| Variable | Purpose |
|---|---|
| `SITE_URL` | e.g. `https://dotprosocial.vercel.app` (links in emails) |
| `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`, `DEFAULT_FROM_EMAIL` | SMTP for password reset + notification emails (e.g. Brevo/Gmail app password). Without them emails only print to the log. |
| `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` | "Continue with Google". Redirect URI: `<SITE_URL>/auth/google/callback/` |
| `ADSENSE_CLIENT` (`ca-pub-…`), `ADSENSE_SLOT` | Google AdSense on article pages; `/ads.txt` is served automatically |

Before deploying run `NEON_UPDATE_phase27.sql` in the Neon SQL Editor (safe to re-run).

Demo accounts: `python manage.py secure_demo_accounts` gives the public demo admin/moderator random passwords (printed once).
Use `--all-demo` for every demo user, `--deactivate` to switch them off.

## Phase 28 — payments, WhatsApp alerts (optional environment variables)

| Variable | Purpose |
|---|---|
| `STRIPE_SECRET_KEY`, `STRIPE_WEBHOOK_SECRET`, `PAYMENT_CURRENCY` (default `usd`) | Card top-ups. In Stripe add a webhook to `<SITE_URL>/creator/wallet/stripe/webhook/` for `checkout.session.completed` (and `async_payment_succeeded`) and copy its signing secret. |
| `MANUAL_PAY_DETAILS` | EasyPaisa / JazzCash / bank lines separated by `\|`, e.g. `EasyPaisa: 03xx-xxxxxxx (DotPro)\|Meezan Bank: PK.. ` . Users send a screenshot; approve it in Admin → Payment orders → action "Approve". |
| `WHATSAPP_TOKEN`, `WHATSAPP_PHONE_ID`, `WHATSAPP_TEMPLATE`, `WHATSAPP_TEMPLATE_LANG` | WhatsApp Cloud API alerts (opt-in per user in Settings). A template with one `{{1}}` variable is required to message people first. |

As soon as Stripe or manual payments are configured, the free demo top-up button disappears.
Run `NEON_UPDATE_phase28.sql` (after the Phase 26 and 27 files).

## Phase 29 — article donations

Readers can donate (minimum `MIN_DONATION`, default 5) from the "Enjoyed this article?" box under every article, by card (Stripe) or from their wallet.
The author gets the amount minus the platform fee in their wallet. Uses the same Stripe keys and webhook as wallet top-ups (Phase 28).
Test it with Stripe TEST keys (`sk_test_...`, webhook secret of a test-mode endpoint) and card `4242 4242 4242 4242`, any future date, any CVC.
Test accounts: `python manage.py setup_test_accounts --password "YourTestPass#1"` creates writer@test.pronet and reader@test.pronet (reader has test wallet money).
Run `NEON_UPDATE_phase29.sql` after the Phase 26-28 files.

## Phase 30 — article reactions
Article Like / Dislike (private, only the author sees the total), Donate button and a new comment box. Run `NEON_UPDATE_phase30.sql` after the Phase 26-29 files (the page keeps working without it, but Dislike stays hidden).

## Phase 31 (article comments Facebook-style)
Run `NEON_UPDATE_phase29_30_31.sql` in the Neon SQL Editor once. It creates the donation, dislike, comment-like and reply tables (safe to re-run). Until then the Donate/Dislike buttons and replies stay hidden and the author sees a "Setup needed" hint on the article page.

## PKR (rupees) mode
Set `PAYMENT_CURRENCY=pkr` in Vercel and Redeploy. Donation presets become Rs 500 / 1000 / 2500 / 5000 and the minimum donation defaults to Rs 500 (override with `MIN_DONATION`). Keep `MANUAL_PAY_DETAILS` set so EasyPaisa/JazzCash top-ups work.

## Phase 33 - EasyPaisa/JazzCash manual payments hardened
See EASYPAISA_GUIDE.md. Neon SQL (one row, safe to run twice):
`INSERT INTO django_migrations (app, name, applied) SELECT 'notifications','0018_payment_kinds',now() WHERE NOT EXISTS (SELECT 1 FROM django_migrations WHERE app='notifications' AND name='0018_payment_kinds');`

## Phase 34 - own WebRTC live rooms (no Jitsi)
Run `NEON_UPDATE_phase34_live_webrtc.sql` in Neon. Details and the coturn setup are in LIVE_OWN_SERVER.md.

## Phase 35 - pictures are compressed
Uploaded photos (profile avatar/banner, article cover, post and story images, group cover, company logo, project covers) are resized to at most 1600 px (avatars/logos 600 px) and saved as JPEG (WebP if transparent). Big phone photos are also shrunk in the browser before upload. No database change, no new env vars.

## Phase 36 - cover crop, auto-fit and cover gallery
Run NEON_UPDATE_phase36_cover_gallery.sql in Neon (new table accounts_coverimage). Covers: /me/covers/. Crop dialog works on cover, profile photo and article cover. No new env vars.

## Phase 37 - profile creator insights + donation campaigns (verified only)
Run NEON_UPDATE_phase37_campaigns.sql in Neon (tables creator_campaign, creator_campaigndonation). No new env vars. Campaigns use the same Stripe webhook as article donations.

## Phase 38 - audit fixes
No SQL and no new env vars. SECRET_KEY: set it in Vercel (any long random text). If missing, the app now derives a private key from DATABASE_URL instead of using a public default; note that changing DATABASE_URL later would then log everyone out.

## Phase 39 notes
- Chat attachments are stored in the private bucket (same as ID documents), never in public media. Optional env var `CHAT_MAX_FILE_MB` (default 4; Vercel accepts about 4.5 MB per request).
- New dependency `reportlab` (CV PDF). Redeploy picks it up from requirements.txt.
- Run `NEON_UPDATE_phase39_chat_attachments.sql` in the Neon SQL editor once.

## Phase 40 notes
- CV module: saved CVs, publish to recruiters, CV boost. Run `NEON_UPDATE_phase40_cv_module.sql` in Neon once.
- Optional env var `CV_BOOST_PRICE` (wallet units for an extra paid boost, default 2). Free boosts per month and boost length are in settings (`CV_BOOST_FREE_PER_MONTH`, `CV_BOOST_DAYS`).

## Phase 41 (hiring)
Run `NEON_UPDATE_phase41_hiring.sql` in the Neon SQL editor, then redeploy. New dependency: pypdf (CV skill import).

## Phase 42b (lead generation)
Run `NEON_UPDATE_phase42_leads.sql` in the Neon SQL editor (after `NEON_UPDATE_phase42_birthday.sql`), then redeploy. Public lead forms live at /l/<code>/ and work without login.

## Phase 43 – Ads Manager
Run `NEON_UPDATE_phase43_ads.sql` in the Neon SQL editor (after the lead generation SQL), then redeploy.
Optional env vars: `ADS_CPM` (price per 1000 impressions, default 2 / 300 in PKR mode), `ADS_MIN_BUDGET`, `ADS_MAX_BUDGET`.

## Phase 44 – Per-job application form
Run `NEON_UPDATE_phase44_jobform.sql` in the Neon SQL editor, then redeploy.

## Phase 45 (chat location + interviews)
Run `NEON_UPDATE_phase45_location_interview.sql` in the Neon SQL editor BEFORE redeploying.
