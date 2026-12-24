# ProNet — LinkedIn-style professional network (Django) — Phase 1: Foundation

## Run (local)
    python -m venv venv
    venv\Scripts\activate          (Windows)   |   source venv/bin/activate (Linux/Mac)
    pip install -r requirements.txt
    python manage.py migrate
    python manage.py seed_demo      (optional demo data)
    python manage.py runserver

Open http://127.0.0.1:8000/  — demo login: ayesha@demo.pronet / Demo@12345 | admin: admin@pronet.test / Admin@12345

## Database
Default SQLite. PostgreSQL/Neon ke liye env var: DATABASE_URL=postgresql://user:pass@host/db?sslmode=require
(ya DB_NAME, DB_USER, DB_PASSWORD, DB_HOST, DB_PORT).

## Structure
- accounts/      custom User (email login), profile, Experience, Education, Skills, search
- network/       connections (send / accept / ignore / withdraw / remove), suggestions
- feed/          posts (text + image), likes (AJAX), comments, feed (My network / Discover)
- notifications/ notification model + navbar badges
- core/          helpers + seed_demo command
- templates/, static/   premium light theme

## Tests
    python manage.py test

## Phase 2 features
- **Messages** (`/messages/`): one-to-one chat between connected users, unread badge, seen ticks, live polling (4s), shared posts inside chat.
- **Share**: Share button on every post -> Repost to feed (optional thoughts), Send in message (multiple connections), Copy link.
- **Likers**: click the "N likes" line on a post to see who liked it (`/posts/<id>/likes/`).
- **Impressions & reach**: author sees impressions/reach under own posts; per-post analytics (`/posts/<id>/analytics/`) and overview (`/analytics/`).
  Impression = post shown to another user (once per 30 min per viewer); reach = unique viewers.
- Run `python manage.py migrate` after updating (new apps/migrations: chat, feed 0002, notifications 0002).

## Phase 3 features (Next-Generation Professional Network)

| Pillar | Where | What |
|---|---|---|
| Professional identity | profile | Portfolio projects, certifications, verified skill badges, skill endorsements (connections only), profile-strength meter |
| Jobs & clients | `/careers/` | Jobs and freelance projects, apply with cover letter, skill-match %, saved jobs, applicant pipeline (shortlist / interview / hire), services you offer, client requests |
| Start a business | `/careers/companies/`, `/collab/` | Company/business pages with followers; collaborate projects with team, join requests, task board, updates |
| AI career growth | `/ai/` | Profile review, headline/about rewrite, job match + skill gap, cover letter, 90-day roadmap, business plan, coach |
| Prove skills | `/proof/` | Timed MCQ tests (Python, SQL, Digital Marketing, Project Management), 70% pass mark, 24h retake cooldown; practical challenges reviewed by their creator |
| Collaborate | `/collab/` | Startup/project teams, roles, task board |
| Earn | `/creator/` | Wallet, paid products (guides, courses, templates), tips on posts/profiles, payout requests, platform fee |

### Important notes
* **Payments are demo mode.** Wallet top-up adds demo credit. Connect a real gateway (Stripe / JazzCash / Easypaisa) inside `creator/services.py::topup` before going live. Payouts are recorded as requests and must be paid manually (admin panel -> Payout requests).
* **AI**: works out of the box with built-in templates and checks. Set a free `GROQ_API_KEY` (console.groq.com) or `GEMINI_API_KEY` (aistudio.google.com) to get real LLM answers (`ANTHROPIC_API_KEY` also works). Order tried: Groq, Gemini, Anthropic. Limit per user per day: `AI_DAILY_LIMIT` (default 30).
* Settings: `PLATFORM_FEE_PERCENT` (10), `MIN_PAYOUT` (500).
* Skill tests are added automatically by `migrate`; `python manage.py seed_assessments` re-adds them if needed. Add more tests in the admin panel.

### Company networks (colleague tree)
When a member adds a company in Experience, everyone else who has the same company (name is normalized: "ABC", "abc", "ABC Pvt. Ltd." are the same) gets a notification that links to the company tree at `/company/<key>/`. The tree groups current employees by seniority (Leadership / Management / Senior & Leads / Team) with alumni below. Directory: `/company/` (Explore -> Company networks).

### Company pages and skill-relevant feed
* Anyone can create a company page (Home left card -> "Create a company page", or Explore -> Companies). The page owner can post updates as the page; followers see them in "My network" and "For you". The page shows open jobs and a link to the employee tree.
* Home has three tabs: **For you** (ranked by your skills, followed pages, connections, engagement and recency; posts show "Matches your skills"), **My network**, **Discover**. Matching is whole-word and case-insensitive, hashtags included. Add skills on your profile to personalise it.

## Design (v4)
International-style refinement: white header, calm blue palette, flat buttons, underline tabs, hairline cards. All in the last section of `static/css/app.css`.

## Phase 4: Pages, Groups, Page inbox and Profile views
- **Pages (Facebook style):** any user can create a Page (category, logo, about). The owner can add **admins** (`/pages/<slug>/admins/`). Admins post as the page, reply to comments *as the page*, delete any comment on the page's posts, read the inbox and see analytics.
- **Page inbox:** visitors press **Message** on a page. Admins get a notification and answer from `/pages/<slug>/inbox/`. The visitor gets a notification when the page replies. This is an inbox with replies, not live chat.
- **Page analytics** (`/pages/<slug>/analytics/`, admins only): followers, new followers, page visits and unique visitors, post impressions and reach, likes, comments, shares, engagement rate, messages, daily charts, top posts, follower locations and skills.
- **Groups** (`/groups/`): public groups join instantly; private groups need admin approval and their posts are visible only to members (feed, profile, post link, like, comment and share are all blocked for outsiders). Group admins approve or remove members, make other admins and delete any post.
- **Profile views:** opening someone's profile notifies them (once per viewer per 24 hours). `/me/views/` shows 7/30 day counts, a daily chart and recent viewers. In *Language & region* you can turn on **Browse profiles privately**: no notification is sent and your name is hidden (the other person only sees a count).
- Run `python manage.py migrate` after updating (new migrations in accounts, careers, community, feed, notifications).

## Identity verification (verified badge)
- User opens **Get verified** (`/verify/`): uploads ONE document (CNIC, passport or driving licence) and types its number, then records a short face video. The video check asks for a **random** sequence (look straight + 3 different head directions chosen by the server each time), so a pre-recorded clip or a bot cannot know the order.
- **One ID, one account:** only a keyed hash (HMAC) of the normalised number is stored, never the number. A database constraint stops the same document being pending/approved on two accounts, and one account can have only one active verification. A rejected attempt frees the number. Max 3 attempts per day.
- In the browser, the head turns are confirmed automatically with MediaPipe Face Landmarker (loaded from jsDelivr / Google storage, needs internet). If it cannot load, the video is still recorded and the reviewer is told that no automatic check ran.
- **The badge is only given by a human reviewer** (staff users: `/verify/review/`): they see the document, a selfie from the video, the video and the requested order, then Approve or Reject (reason required). Approve sets the blue badge shown next to the name on posts, comments, search/people cards and the profile. Staff can also remove a badge.
- Files are stored in `private_media/` (never web-served, only staff and the owner can fetch them through a permission-checked view) and are **deleted after the decision** (`VERIFICATION_PURGE_FILES=0` keeps them). Set `VERIFICATION_ID_PEPPER` in production (secret value) so the fingerprints are unique to your installation.
- Needs HTTPS in production for camera access (`localhost` / `127.0.0.1` is allowed for development).

## Reports, blocks and account moderation (Phase 5)

**Members**
- *Report* a profile, post or comment (flag icon). Reports are private; the reported person is never told who reported.
- *Block* a person (profile page). Blocked people cannot see each other's profile, posts or comments, cannot message or connect, and alerts between them are dropped. Manage under **Me > Blocked people**.
- **Me > My reports** shows the outcome of each report (under review / action taken / no violation).
- **Me > Account standing** shows warnings, decisions, the rule that was broken, and the appeal form.

**Moderators** (`is_staff`): **Me > Moderation** (`/moderation/`)
- Reports queue, member search, appeals queue, audit log.
- Decisions: *warning*, *read-only mode* (N days), *suspension* (N days), *permanent ban*, *remove content only*, or *dismiss*.
- A decision needs a reason that the member will read, and the rule that was broken.

**What makes it different**
1. **Weighted reports.** Each report carries the reporter's credibility (0.25 to 2.0). Upheld reports raise it, dismissed or overturned ones lower it. A post is hidden automatically for review once open weight reaches `MODERATION_AUTOHIDE_WEIGHT` (default 3.0), so a few trolls cannot bury a post, but real abuse is hidden fast.
2. **Strike ladder.** The decision form suggests warning, 3 days read-only, 7 days, 30 days, permanent ban, based on the last 180 days. Serious rules (scam, violence, hate, explicit) skip one step.
3. **Read-only mode.** A softer step than suspension: the member can read but cannot post, comment, message, like or connect.
4. **Claim your account.** A suspended or banned member can still sign in, but only sees the decision page: the reason, the end date, and an appeal form with optional evidence image. Max 2 appeals per decision, 24 h apart.
5. **Four-eyes appeals.** The moderator who made a decision cannot judge its appeal (`MODERATION_FOUR_EYES`, default on). If they are the only moderator, they can.
6. **Appeal accepted** = account restored at once, removed posts come back, and the reports are marked *overturned* (reporter credibility drops).
7. **Auto-expiry.** Temporary decisions end by themselves; the member is notified.
8. **Moderators stay anonymous.** Alerts to members come from "ProNet Trust & Safety", never from a person.
9. **Audit log.** Every action is written to an append-only log (read-only even in Django admin).

Staff accounts cannot be sanctioned. Suspended or banned members disappear from feeds, search, suggestions and chat.

Demo (after `python manage.py seed_demo`): `faisal@demo.pronet` is suspended with an appeal waiting, `nadeem@demo.pronet` is permanently banned, `kamran@demo.pronet` has open reports. Moderators: `admin@pronet.test / Admin@12345` and `moderator@pronet.test / Mod@12345`. Members use `Demo@12345`.

## Messaging, privacy and premium alerts (Phase 6)

- **Message requests**: messages from connections land in the *Inbox*. A first message from someone outside your network goes to the *Requests* tab (one message only until accepted). The recipient can **Accept** (then both can chat), **Ignore** (silent) or **Block**. Opening a request never marks it "Seen".
- **Archive**: archive/unarchive any chat (per person); a new message brings it back to the inbox.
- **Auto-reply**: Privacy & messaging page. One reply per conversation per 24 h (`AUTO_REPLY_COOLDOWN_HOURS`), only to connections / accepted chats, labelled "Auto-reply", never answers an auto-reply and stays quiet while you are chatting yourself.
- **Privacy** (`/me/privacy/`): who can message you (everyone / connections / nobody new), profile visible to everyone or connections only, hide from search and suggestions, read receipts (two-way), private profile browsing.
- **Premium alerts**: `window.ProUI` (`toast`, `confirm`, `alert`) replaces the browser's `alert()`/`confirm()`. Any form with `data-confirm="..."` opens the modal; with JS off the form simply submits.
- Settings: `MESSAGE_REQUEST_LIMIT`, `AUTO_REPLY_COOLDOWN_HOURS`.

## Growth tools (Phase 7) - `/growth/`

- **Smart connections**: people scored by shared skills, skills on your goal list (from your Career Gap report), same company, mutual connections, hiring for your skills and location. Each card shows *why*. Used for "People you may know" too.
- **Career Gap Detector**: target role or an open job -> required skills, what you have, what is missing, learning links (skill tests / challenges / projects) and a 30/60/90 plan.
- **AI Interview Simulator**: 5 questions, answers scored 0-100 on communication, technical and problem solving, with tips and a history.
- **GitHub import**: username or repo link -> choose repos -> added to the portfolio (public API, data re-fetched server side; optional `GITHUB_TOKEN` env raises the rate limit).
- **WhatsApp**: click-to-chat links (`wa.me`) on profiles, jobs, share dialog and an invite page. Number + who sees the button are set in Privacy. It does not send messages from the server; that would need the paid WhatsApp Business Cloud API.
- **Free boost**: `BOOST_FREE_PER_MONTH` (3) boosts per user per month, each lasting `BOOST_HOURS` (48). Boosted posts get extra weight in everyone's "For you" feed. Stats: impressions and reach during the boost vs before.
- All AI parts work without a key (rule-based). With `GROQ_API_KEY` / `GEMINI_API_KEY` / `ANTHROPIC_API_KEY` they use the model. No new packages.

## Phase 8: Trust, live skill tests and reputation

- **Live skill verification** (`/proof/`): PHP, Laravel, React, Excel, JavaScript, Python, SQL and more. Each run draws random questions from the bank, shuffles the answer order, and the clock runs on the server (late submit = fail). Leaving the test tab 3 times (`TEST_MAX_SWITCHES`) ends the attempt. Passing gives a verified-skill badge on the profile. 24h cooldown after a fail.
- **Reputation score** (`/trust/`, `/trust/score/<slug>/`): 0-100 from identity and profile (15), live-verified skills (20), colleague-verified experience (25), completed work (15), client feedback (25), minus recent moderation strikes. Nothing that can be paid for (tips, purchases, boosts, wallet) is an input, and a test guards this.
- **Client feedback**: only after a real engagement (completed service, hired applicant, launched team project). One review per engagement, identity-verified reviewers count more, a few reviews cannot max out the score.
- **Colleague verification**: people who worked at the same company with overlapping dates (30+ days) can confirm employment and project contributions. 2 confirmations (`TRUST_MIN_CONFIRMATIONS`) mark an experience as verified.

## Phase 9: Chat dock and animated profile

- **Floating chat dock** (bottom-right on every page, hidden on `/messages/`): launcher with unread badge, conversation list with search, up to 2 mini chat windows (1 on phones) with live send/poll, message-request notice, "open full chat" link. Open windows survive page changes (sessionStorage). Uses the same permission, privacy, block and message-request rules as the full chat. JS: `static/js/dock.js`, endpoints `/messages/dock/` and `/messages/dock/with/<id>/`.
- **Premium profile**: animated gradient banner with floating orbs, rotating avatar ring (green/gold when identity-verified), count-up stats bar (connections, reputation, verified skills, skills), reveal-on-scroll sections, hover effects on experience and skills. Respects `prefers-reduced-motion`. JS: `static/js/profile.js`.

## Phase 10: Suggestions and logos

- **Skill suggestions**: type in the skill box on your profile and get matches from a built-in list of ~300 skills plus the skills other members use (`/me/lookup/skill/`).
- **Company / university suggestions with logo**: in Experience and Education the name field suggests organisations. Logos come online from Wikidata (official logo image, else the website's favicon) and are cached for a day; names already used by other members are suggested too (works offline). The chosen logo is saved on that experience / education and shown on the profile. If a logo cannot load, a letter badge or the normal icon is shown.
- Only logos from allow-listed hosts (Wikimedia, Google favicons, DuckDuckGo icons) are accepted on save. Code: `accounts/lookup.py`, `static/js/suggest.js`, migration `accounts/0009_logos.py`.

## Phase 11 — Rich text editor

Every long-text field (posts, About, experience, company/job/service descriptions, cover letters, group description and rules,
collab project and updates, products, proof projects/challenges, client feedback) now uses a small editor: bold, italic,
underline, heading, bullet/numbered list, quote, link, emoji, clear formatting, live character counter, Ctrl+Enter to submit.

- `core/richtext.py` — allow-list HTML sanitizer (server side, always applied), `to_text()`, `render_rich()` and `RichFormMixin`
  (add `rich_fields = (...)` to a ModelForm). Old plain-text content keeps working (escaped, auto-linked).
- `core/templatetags/richtext.py` — `{{ value|rich }}` for display, `{{ value|plain|truncatechars:80 }}` for previews.
- `static/js/editor.js` — turns `textarea[data-rich]` into the editor. Pasting is always plain text.
- Not rich on purpose: chat and dock messages, comments, page inbox, moderation/appeal forms, AI inputs, interview answers.
- Length limits count visible characters, not HTML tags. No migration is needed.

## Phase 12 — Search, hashtags, mentions

- `/search/` — People tab with filters (company, skill, city/country, open to work, verified), Posts tab (plain-text search, `#tag` searches hashtags), Jobs tab links to job search.
- `#hashtags` become links to `/tags/<tag>/`; "Trending hashtags" (last 7 days) card on Home. `feed/social.py` holds the extraction/linking logic; tags are stored in `PostTag`.
- `@mentions` in the post editor suggest members (connections first). A mention links to the profile and sends a "mentioned you" notification (not to yourself, not across blocks).
- Run `python manage.py migrate` (feed 0006–0007 add search text, tags, mentions and back-fill old posts; notifications 0010).

## Premium v5 design layer
Appended at the end of `static/css/app.css` ("Premium v5"): aurora background, glass top bar with gradient edge, gradient primary buttons, refined cards, pill tabs, avatar rings, softer chips, animated entrance (disabled for reduced-motion). Remove that block to return to the previous look.

## Phase 13 — Attachments and GitHub account

- Post composers (Home, Groups, Company pages) have **Attach**: up to 8 files per post. Photos (jpg, png, gif, webp), videos (mp4, webm, mov, m4v) and documents (PDF, PowerPoint, Word, Excel, txt, csv). Type, size and file content (magic bytes) are checked on the server. Limits in `config/settings.py`: `MAX_IMAGE_MB` 5, `MAX_VIDEO_MB` 60, `MAX_DOC_MB` 25, `MAX_POST_FILES` 8. Files are stored as random names under `media/post_media/` and removed when the post is deleted.
- `/growth/github/account/` links a GitHub account. Without any key it works by putting a code in the GitHub bio ("verify ownership"). Set `GITHUB_CLIENT_ID` and `GITHUB_CLIENT_SECRET` (GitHub OAuth app, callback `http://127.0.0.1:8000/growth/github/oauth/callback/`) to also show **Continue with GitHub**. No GitHub token is stored. A verified account shows a GitHub chip on the profile; one GitHub account can be linked to one member only.
- Run `python manage.py migrate` (feed 0008, growth 0002).

## Phase 14 — Company mentions, polls, all-video upload, reels, unique views
- `@company-slug` in a post mentions a Company page (orange chip); page admins get a notification.
- Polls: "Poll" button in the composer (2–6 options, 1/3/7/14 days). One vote per member, results after voting.
- Videos: mp4/webm/ogv/m4v play directly; mov/avi/mkv/wmv/flv/3gp/mpg/ts and more are converted to mp4 **if ffmpeg is installed** (also gives posters and durations). Without ffmpeg, non-web formats appear as download cards.
- Reels: `/reels/` vertical feed, `/reels/new/` upload (default 90 s / 100 MB, `MAX_REEL_SECONDS`, `MAX_REEL_MB`). Reels are kept out of the normal feed.
- Views: unique per member (author excluded), counted after 2 s of playback.
- Run `python manage.py migrate` (feed 0009, notifications).

## Phase 15 — Hire & Pay (escrow) and Verified Talent
**Hire & Pay** (`/hire/`): client posts a gig, freelancers send proposals, client accepts → contract with milestones.
Client funds a milestone (money moves from the client's wallet into escrow), freelancer submits work, client releases payment
(freelancer receives amount minus `HIRE_FEE_PERCENT`, default 8%). Revision requests, refund by freelancer, disputes
(staff resolves in Django admin → Milestones → actions), automatic release 7 days after delivery
(`python manage.py release_overdue`, run daily). Both sides can rate each other afterwards (feeds Trust & reputation).
**Verified Talent** (`/hire/talent/`): members who passed a skill test and opted in (`/hire/talent/me/`) can be found by skill, score, city,
availability. Contact details unlock for `TALENT_UNLOCK_PRICE` (default PKR 200), once per candidate.
NOTE: the wallet top-up is still DEMO mode. Before real money, connect a licensed payment gateway (JazzCash/Easypaisa/bank/Stripe) in `creator/services.py: topup/payout`.
Run `python manage.py migrate`.

## Autocomplete for cities and skills (everywhere)
Typing in any city/location field (profile, experience, jobs, company pages, people search, Verified Talent) or skill field
(job skills, gig skills, challenge skill, people search, profile skills) shows suggestions. Skill fields that take several values
(job/gig skills) complete the last word after the comma. Cities come from a built-in list (`accounts/cities_list.py`, Pakistan first),
places other members already used, and, if few matches exist, an online Wikidata lookup (cached, silently skipped when offline).
Search-filter fields keep only the city name (e.g. "Karachi") so they also match members who wrote just the city.

## v7 buttons (LinkedIn / Facebook style)
Flat, pill shaped buttons at the end of `static/css/app.css`: `.btn-primary` solid blue, `.btn-outline` blue border that thickens on hover,
`.btn-ghost` soft gray fill, `.btn-danger`, `.btn-wa`, sizes `.btn-sm` / default / `.btn-lg`, flat gray disabled state, visible keyboard focus ring.
Change the whole palette with `--btn-blue`, `--btn-blue-h` and `--btn-gray` at the top of that block. Post actions (Like, Comment, Share) are Facebook style.

## Phase 16 — AJAX everywhere (no full page reloads)

`static/js/ajax.js` (loaded last in `base.html`) turns the site into a smooth single-page-style app without changing any view:

- Same-site links and forms (GET and POST, uploads included) are fetched in the background; only `<main>`, the top bar, the title and the toasts are swapped. Back/forward, scroll position, a thin progress bar and Django messages all work.
- A form that returns to the same page (comment, connect, vote, post...) keeps your scroll position, so it feels like a live update.
- Falls back to a normal page load for: login/logout, language/timezone change, the chat page (`/messages/`), pages with their own inline scripts, downloads and other sites. Add `data-no-ajax` to any link or form to opt out.
- Per-page JS (`app.js`, `editor.js`, `suggest.js`, `media.js`, `profile.js`) registers a re-runnable initialiser in `window.ProInit`; the AJAX layer calls them after every swap. New scripts that need this must do the same, otherwise their page is loaded normally.
- The layer sends the header `X-Pronet-Ajax: 1` (not `X-Requested-With`, which views use for JSON answers).
- A full React front end would need a REST API (DRF) and a rewrite of all templates; it is a separate project.

## Phase 17 — Project showcase, certificates, active freelancers

- **Project showcase** (`proof`): each project has a cover, role, client, date, skills, link, "featured" flag and up to 8 screenshots; profile shows a card grid and every project has its own page `/proof/project/<id>/`.
- **Certificates**: upload an image or PDF, credential ID, expiry (shows "Expired"), verify link; own page `/proof/certificate/<id>/`. Uploads are checked for type, size and real file signature. Both pages follow profile privacy (blocks, restrictions, connections-only).
- **Active freelancer** (`hire.FreelanceProfile`): status at `/hire/freelance/` (available, what you do, hourly rate). A green "Active freelancer" badge shows on the profile.
- **Find projects** `/hire/projects/`: open gigs ranked by skill overlap with your profile. **Freelancers** `/hire/freelancers/`: directory of active freelancers with search and "Invite".
- **Suggestions for finders** (members with open gigs): "Suggested freelancers" on each gig, on My work and in the home sidebar. Notifications: matching freelancers hear about a new gig (≥50% match), finders hear when a matching freelancer becomes available (at most once a day), and invites notify the freelancer.
- Matching uses only the skills members typed (`hire/matching.py`). Run `python manage.py migrate` (proof 0005, hire 0002, notifications 0013).

## Phase 18 — Social-mashup redesign
LinkedIn navbar and profile card, Instagram stories row, rings and double-tap heart, Facebook-style composer and rounded cards, Twitter-style tabs, action bar and sidebar.
Light/dark mode (button in the navbar, remembered in `localStorage` key `pn_theme`) and an Instagram-style bottom navigation bar on phones. No migration needed.
Phase 18b: colours toned down to a professional navy/blue palette (animations unchanged).

## Phase 19 — Facebook-style reactions
Hold (phone) or hover (desktop) the Like button to pick 👍 ❤️ 😂 😮 😢 😡. Clicking a different reaction changes it, clicking the same one (or Like) removes it. Top reactions show next to the count and the likes page shows each person's reaction. Needs `python manage.py migrate` (feed 0010).

## Phase 20 — six unique features
1. **Skill Passport** (`/trust/passport/<slug>/`): verified-only proof page (tests, confirmed jobs, gigs, reviews). Private until the owner turns on the public link; print / save as PDF from the browser.
2. **Pay-per-Result hiring** (`/hire/results/`): employer picks an applicant, the fee (`RESULT_FEE_PERCENT`, default 8% of first monthly salary) is escrowed when the candidate confirms they joined; paid after 30/60/90 days, refunded if the candidate leaves. Run `python manage.py settle_results` daily (also settled lazily on page loads). Disputes resolved in the admin.
3. **WhatsApp-first work jobs** (`/work/`): quick profile with a phone number, trade jobs, wa.me apply links. WhatsApp Cloud API webhook at `/work/wa/webhook/`; set `WHATSAPP_VERIFY_TOKEN`, `WHATSAPP_TOKEN`, `WHATSAPP_PHONE_ID`, `WHATSAPP_APP_SECRET` as environment variables. Workers can message "electrician, Karachi, 5, 40000" to create a profile and "jobs electrician Karachi" to search. Without the tokens the bot cannot send replies.
4. **Mentor marketplace** (`/mentors/`): paid 30-minute sessions in escrow, `MENTOR_FEE_PERCENT` (10%) from the mentor; `python manage.py settle_sessions` daily.
5. **Skill-to-Job gap coach** (`/trust/gap/<job>/`, linked from every job): missing skills with test / mentor / course links.
6. **Voice typing**: mic button + language switch (Urdu / English / Hindi / Arabic) in every text editor (Chrome / Edge / Safari; needs microphone permission).
Run `python manage.py migrate`.

## Phase 21 — Better editor + Articles
- **Editor** (every text box): undo/redo, strikethrough, inline code and code block, focus (full-screen) mode, markdown shortcuts (`# `, `- `, `1. `, `> `), multi-paragraph paste.
- **Article editor** (`data-rich="article"`): big/small headings, divider (`---` + Enter), image upload (button, drag-drop or paste), live word count + reading time, local draft backup and server autosave every 15 s.
- **Articles app** (`/articles/`): write, draft/publish, cover image, topics, table of contents, reading-progress bar, unique views, likes, comments (author can switch them off), share on feed, copy link, report, search/tags/popular/network tabs, "My articles" stats, profile section.
- **Reading list** (`/articles/saved/`): save articles and posts for later (bookmark icon on every post).
- Safety: article HTML is sanitized on the server (images only from our own upload folder, checked by type, size and magic bytes); drafts are private; blocked/suspended authors are hidden.
- Migrations: `articles 0001`, `notifications 0015`.

## Live audio / video (Phase 24)
Go live now or schedule a session at `/live/`. A session can be audio only or video, open to everyone, to the host's connections, or to the members of a group (group admins only; the group page shows a Live strip). People get notifications when a session is scheduled and when it goes live, and can tap "Remind me". Rooms run on ProNet's own WebRTC (no third-party video service): video goes browser to browser, the host and approved speakers send, everyone else watches, with room chat, raise-hand, screen share and remove-person. See LIVE_OWN_SERVER.md for limits and the optional TURN server. Only people who are allowed to join can open a room.
