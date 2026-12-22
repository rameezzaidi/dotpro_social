"""Phase 7: smart connections, gap detector, interview simulator, GitHub import, WhatsApp links, free boosts.
Every AI feature works without any API key (rule-based fallback); with GROQ/GEMINI/ANTHROPIC keys the answers get smarter."""
from core.richtext import to_text
import json
import math
import os
import re
import urllib.error
import urllib.parse
import urllib.request
from datetime import timedelta

from django.conf import settings
from django.db.models import Q
from django.utils import timezone
from django.utils.translation import gettext as _

from ai import provider
from careers.models import Job
from careers.services import user_skill_names
from network.services import connected_ids


# =================================================================== WhatsApp (click-to-chat links, no paid API)
def normalize_whatsapp(raw, country=""):
    """-> '+923001234567' or '' (invalid). A leading 0 is read as the user's country (Pakistan = 92)."""
    s = re.sub(r"[\s\-().]", "", raw or "")
    if not s:
        return ""
    if s.startswith("00"):
        s = "+" + s[2:]
    if s.startswith("0") and country.upper() == "PK":
        s = "+92" + s[1:]
    if not s.startswith("+") or not s[1:].isdigit() or not 8 <= len(s) - 1 <= 15:
        return None
    return s


def wa_link(number, text=""):
    digits = re.sub(r"\D", "", number or "")
    if not digits:
        return ""
    q = "?text=" + urllib.parse.quote(text) if text else ""
    return f"https://wa.me/{digits}{q}"


def wa_share_link(text):
    return "https://wa.me/?text=" + urllib.parse.quote(text)


def can_see_whatsapp(viewer, owner):
    if not owner.whatsapp or owner.whatsapp_visibility == "hidden":
        return False
    if viewer.id == owner.id:
        return True
    if owner.whatsapp_visibility == "everyone":
        return True
    return owner.id in connected_ids(viewer)


# =================================================================== Smart connections
def _goal_skills(user):
    """Skills I want: missing skills of my latest gap report + skills of jobs I applied to."""
    goal = set()
    rep = user.gap_reports.first()
    if rep:
        goal |= {s.lower() for s in rep.missing_list}
    return goal


def smart_people(user, limit=12):
    """-> [(person, score, [reasons])]. Relevance to my skills, goals, company, hiring and network. No random strangers."""
    from moderation.services import users_for

    exclude = connected_ids(user) | {user.id}
    from network.models import Connection

    for s, r in Connection.objects.filter(Q(sender=user) | Q(receiver=user)).values_list("sender_id", "receiver_id"):
        exclude |= {s, r}
    cands = list(
        users_for(User_qs(), user).exclude(id__in=exclude).prefetch_related("skills", "experiences").order_by("-date_joined")[:400]
    )
    mine = user_skill_names(user)
    goal = _goal_skills(user)
    my_companies = {e.company_key: e.is_current for e in user.experiences.all() if e.company_key}
    network = connected_ids(user)
    my_open_jobs = [j for j in Job.objects.filter(poster=user, is_open=True)]
    my_job_skills = {s.lower() for j in my_open_jobs for s in j.skill_list}
    hiring = {}  # poster_id -> skills of their open jobs
    for j in Job.objects.filter(is_open=True, poster__in=[c.id for c in cands]).only("poster_id", "skills"):
        hiring.setdefault(j.poster_id, set()).update(s.lower() for s in j.skill_list)
    # friends-of-friends
    fof = {}
    if network:
        for s, r in Connection.objects.filter(status=Connection.ACCEPTED).filter(Q(sender__in=network) | Q(receiver__in=network)).values_list("sender_id", "receiver_id"):
            other = r if s in network else s
            if other not in network and other != user.id:
                fof[other] = fof.get(other, 0) + 1
    out = []
    for c in cands:
        reasons, score = [], 0.0
        names = {s.name.strip().lower(): s.name.strip() for s in c.skills.all()}
        theirs = set(names)
        shared = sorted(mine & theirs)
        if shared:
            score += min(5, len(shared)) * 3
            reasons.append(_("You both know %(s)s") % {"s": ", ".join(names[k] for k in shared[:3])})
        teach = sorted(goal & theirs)
        if teach:
            score += min(3, len(teach)) * 4
            reasons.append(_("Can help you with %(s)s, a skill on your goal list") % {"s": ", ".join(names[k] for k in teach[:3])})
        for e in c.experiences.all():
            if e.company_key and e.company_key in my_companies:
                score += 4 if e.is_current else 2
                reasons.append(_("Works at %(c)s") % {"c": e.company} if e.is_current else _("Worked at %(c)s") % {"c": e.company})
                break
        if c.id in hiring and (mine & hiring[c.id]):
            score += 5
            reasons.append(_("Is hiring for skills you have"))
        if my_job_skills and c.open_to_work and (my_job_skills & theirs):
            score += 4
            reasons.append(_("Open to work and matches your open role"))
        if fof.get(c.id):
            score += min(4, 1.5 * fof[c.id])
            reasons.append(_("%(n)s mutual connections") % {"n": fof[c.id]})
        if user.country and c.country == user.country:
            score += 1
        if user.location and c.location and user.location.split(",")[-1].strip().lower() == c.location.split(",")[-1].strip().lower():
            score += 1.5
            reasons.append(_("Also in %(l)s") % {"l": c.location.split(",")[-1].strip()})
        if c.is_verified:
            score += 1
        if reasons:
            out.append((c, score, reasons))
    out.sort(key=lambda t: (-t[1], -t[0].id))
    return out[:limit]


def User_qs():
    from accounts.models import User

    return User.objects.filter(is_active=True, is_staff=False)


# =================================================================== AI helpers
def _json_from(text):
    if not text:
        return None
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        return None
    try:
        return json.loads(m.group(0))
    except ValueError:
        return None


SYS = "You are a precise career assistant. Answer ONLY with valid JSON, no markdown, no commentary."


# =================================================================== Career Gap Detector
ROLE_SKILLS = {
    ("python", "django", "backend"): ["Python", "Django", "REST APIs", "SQL", "Git", "Docker", "Testing"],
    ("frontend", "react", "web developer", "front-end", "front end"): ["JavaScript", "React", "HTML", "CSS", "TypeScript", "Git", "Responsive design"],
    ("full stack", "fullstack", "full-stack"): ["JavaScript", "React", "Node.js", "SQL", "REST APIs", "Git", "Docker"],
    ("data analyst", "business analyst", "analytics"): ["SQL", "Excel", "Power BI", "Python", "Data visualization", "Statistics"],
    ("data scientist", "machine learning", "ml engineer", "ai engineer"): ["Python", "Machine learning", "Statistics", "SQL", "Pandas", "Deep learning"],
    ("devops", "sre", "cloud engineer"): ["Linux", "Docker", "Kubernetes", "CI/CD", "AWS", "Terraform", "Git"],
    ("mobile", "android", "ios", "flutter", "react native"): ["React Native", "JavaScript", "REST APIs", "Git", "UI design", "Testing"],
    ("project manager", "product manager", "scrum"): ["Project management", "Agile", "Communication", "Stakeholder management", "Jira", "Risk management"],
    ("digital marketing", "seo", "social media", "marketer"): ["SEO", "Social media marketing", "Google Analytics", "Content writing", "Email marketing", "Paid ads"],
    ("graphic", "ui", "ux", "designer"): ["Figma", "UI design", "UX research", "Typography", "Prototyping", "Adobe Photoshop"],
    ("accountant", "finance", "accounts"): ["Accounting", "Excel", "Taxation", "Financial reporting", "QuickBooks", "Auditing"],
    ("hr", "human resource", "recruiter"): ["Recruitment", "Communication", "HR policies", "Payroll", "Employee relations", "HRIS"],
    ("sales", "business development"): ["Sales", "Negotiation", "CRM", "Communication", "Lead generation", "Presentation"],
    ("customer", "support", "cx", "experience"): ["Communication", "Customer service", "CRM", "Problem solving", "Reporting", "Excel"],
}
LEARN_TIPS = {
    "python": "Build 2 small projects (a CLI tool and a web API).", "sql": "Practise joins and aggregations on a real dataset.",
    "react": "Rebuild a small app (todo, dashboard) with hooks.", "docker": "Containerise one of your own projects.",
    "excel": "Learn pivot tables, XLOOKUP and charts on real data.", "git": "Use branches and pull requests on a personal repo.",
}


def required_for(target, job=None):
    if job and job.skill_list:
        return list(job.skill_list)
    t = (target or "").lower()
    for keys, skills in ROLE_SKILLS.items():
        if any(k in t for k in keys):
            return list(skills)
    return []


def gap_analyze(user, target, job=None):
    """-> dict(required, matched, missing, percent, plan, used_api)"""
    required = required_for(target, job)
    used = False
    mine = user_skill_names(user)
    plan_hint = ""
    if provider.api_enabled():
        ctx = f"Target role: {target}\n" + (f"Job description: {to_text(job.description)[:900]}\nRequired: {job.skills}\n" if job else "")
        prompt = (f"{ctx}Candidate skills: {', '.join(sorted(mine)) or 'none'}. Headline: {user.headline or '-'}.\n"
                  'Return JSON {"required":["max 10 concrete skills needed for the role"],"plan":"short 30/60/90 day plan, plain text"}')
        data = _json_from(provider.complete(SYS, prompt, 700))
        if data and isinstance(data.get("required"), list) and data["required"]:
            required = [str(s).strip()[:40] for s in data["required"] if str(s).strip()][:10]
            plan_hint = str(data.get("plan") or "")[:1500]
            used = True
    if not required:
        return {"required": [], "matched": [], "missing": [], "percent": 0, "plan": "", "used_api": False}
    matched = [r for r in required if r.lower() in mine]
    missing = [r for r in required if r.lower() not in mine]
    percent = round(len(matched) * 100 / len(required))
    plan = plan_hint or gap_plan(target, missing)
    return {"required": required, "matched": matched, "missing": missing, "percent": percent, "plan": plan, "used_api": used}


def gap_plan(target, missing):
    if not missing:
        return _("You already cover the core skills for %(t)s. Next: add 1-2 portfolio projects and ask for endorsements.") % {"t": target}
    lines = [_("30/60/90-day plan for %(t)s:") % {"t": target}]
    chunks = [missing[:2], missing[2:4], missing[4:]]
    for label, chunk in zip(("Days 1-30", "Days 31-60", "Days 61-90"), chunks):
        if chunk:
            tips = " ".join(LEARN_TIPS.get(s.lower(), "") for s in chunk).strip()
            lines.append(f"{label}: " + _("learn %(s)s.") % {"s": ", ".join(chunk)} + (" " + tips if tips else ""))
    lines.append(_("Prove each new skill: pass its skill test here and add one portfolio project."))
    return "\n".join(lines)


def learning_links(missing):
    """For every missing skill: a matching skill test / open challenge on ProNet, if one exists."""
    from proof.models import Assessment, Challenge

    out = []
    for s in missing:
        test = Assessment.objects.filter(is_active=True, skill_name__iexact=s).first()
        ch = Challenge.objects.filter(is_open=True, skill_name__iexact=s).first()
        out.append({"skill": s, "test": test, "challenge": ch, "tip": LEARN_TIPS.get(s.lower(), "")})
    return out


# =================================================================== Interview simulator
BEHAVIOURAL = [
    ("Tell me about yourself and why you are interested in this role.", "general"),
    ("Describe a difficult problem you solved at work. What was your approach and the result?", "problem"),
    ("Tell me about a time you disagreed with a teammate or manager. How did you handle it?", "general"),
    ("Describe a deadline you almost missed. What did you do?", "problem"),
    ("Where do you want to be in two years, and how will this role help?", "general"),
]
TECH_TEMPLATES = [
    "Explain how you have used {s} in a real project, and one trade-off you made.",
    "What are common mistakes people make with {s}, and how do you avoid them?",
    "How would you test or measure the quality of your work with {s}?",
]


def make_questions(user, role, job=None, n=5):
    skills = (list(job.skill_list) if job else []) or [s for s in required_for(role)] or sorted(user_skill_names(user))
    qs = []
    if provider.api_enabled():
        prompt = (f"Role: {role}. Skills: {', '.join(skills[:8])}. Write {n} interview questions: 1 intro, 2 technical, 2 problem-solving/behavioural. "
                  'Return JSON {"questions":[{"q":"...","category":"general|technical|problem"}]}')
        data = _json_from(provider.complete(SYS, prompt, 600))
        if data and isinstance(data.get("questions"), list):
            qs = [(str(x.get("q"))[:300], x.get("category") if x.get("category") in ("general", "technical", "problem") else "general")
                  for x in data["questions"] if isinstance(x, dict) and x.get("q")][:n]
    if len(qs) < n:  # rule-based questions
        qs = [BEHAVIOURAL[0]]
        for i, s in enumerate(skills[:2] or ["your main tool"]):
            qs.append((TECH_TEMPLATES[i % 3].format(s=s), "technical"))
        for q in BEHAVIOURAL[1:]:
            if len(qs) < n:
                qs.append(q)
    return qs[:n], provider.api_enabled()


STRUCTURE = ("first", "then", "because", "so that", "therefore", "result", "situation", "task", "action", "for example", "for instance", "as a result", "in the end", "finally")
REASON = ("because", "trade-off", "tradeoff", "alternative", "instead", "if ", "otherwise", "measure", "test", "priorit", "root cause", "risk", "decid", "compare", "so that")
FILLER = ("um ", "uh ", "basically", "you know", "kind of", "sort of", "like,")


def clamp(v, lo=0, hi=100):
    return max(lo, min(hi, int(round(v))))


def evaluate_heuristic(question, category, answer, skills):
    a = (answer or "").strip()
    low = a.lower()
    words = re.findall(r"\w+", a)
    n = len(words)
    sentences = max(1, len(re.findall(r"[.!?]+", a)) or 1)
    avg = n / sentences
    structure = sum(1 for k in STRUCTURE if k in low)
    reason = sum(1 for k in REASON if k in low)
    nums = len(re.findall(r"\d+", a))
    kw = [s for s in skills if s.lower() in low]
    fillers = sum(low.count(f) for f in FILLER)
    # communication: right length, readable sentences, structure, few fillers
    length_pts = 40 if 45 <= n <= 220 else 25 if 25 <= n < 45 or 220 < n <= 320 else 10 if n >= 10 else 0
    comm = length_pts + min(25, structure * 6) + (20 if 8 <= avg <= 28 else 8) - fillers * 4 + (10 if a[:1].isupper() else 0)
    tech = 20 + min(40, len(kw) * 14) + min(20, nums * 6) + min(20, n // 12)
    if category == "general":
        tech = 35 + min(30, n // 6) + min(20, nums * 5)
    prob = 15 + min(45, reason * 11) + min(20, structure * 4) + (10 if nums else 0) + min(10, n // 30)
    scores = (clamp(comm), clamp(tech), clamp(prob))
    tips = []
    if n < 45:
        tips.append(_("Too short. Aim for 60-150 words: situation, what you did, and the result."))
    if n > 250:
        tips.append(_("Too long. Keep it focused, lead with the answer."))
    if structure < 2:
        tips.append(_("Add structure: use Situation, Action, Result (STAR) or First/Then/Finally."))
    if category == "technical" and not kw:
        tips.append(_("Name the exact tools or concepts you used (%(s)s).") % {"s": ", ".join(skills[:3]) or _("your stack")})
    if not nums:
        tips.append(_("Add a number: time saved, users, percentage, team size."))
    if reason < 2 and category != "general":
        tips.append(_("Explain why you chose that approach and what the alternative was."))
    if fillers:
        tips.append(_("Cut filler words (basically, you know, kind of)."))
    if not tips:
        tips.append(_("Strong answer. Keep this structure and add one concrete number."))
    return scores, "\n".join("- " + t for t in tips)


def evaluate_answer(user, role, question, category, answer, skills):
    """-> (comm, tech, prob, feedback, used_api)"""
    if provider.api_enabled() and len((answer or "").split()) >= 5:
        prompt = (f"Role: {role}\nQuestion: {question}\nCandidate answer: {answer[:1800]}\n"
                  'Score 0-100 each and give 3 short bullet tips. JSON: {"communication":0,"technical":0,"problem_solving":0,"feedback":"- tip\\n- tip\\n- tip"}')
        d = _json_from(provider.complete(SYS, prompt, 500))
        try:
            if d:
                return clamp(d["communication"]), clamp(d["technical"]), clamp(d["problem_solving"]), str(d.get("feedback") or "")[:1200], True
        except (KeyError, TypeError, ValueError):
            pass
    (c, t, p), fb = evaluate_heuristic(question, category, answer, skills)
    return c, t, p, fb, False


def finish_session(session):
    ans = [a for a in session.answers.all() if a.answered]
    if not ans:
        return
    k = len(ans)
    session.communication = round(sum(a.communication for a in ans) / k)
    session.technical = round(sum(a.technical for a in ans) / k)
    session.problem_solving = round(sum(a.problem_solving for a in ans) / k)
    session.overall = round((session.communication + session.technical + session.problem_solving) / 3)
    weakest = min((("communication", session.communication), ("technical", session.technical), ("problem solving", session.problem_solving)), key=lambda t: t[1])
    level = _("Excellent") if session.overall >= 80 else _("Good") if session.overall >= 65 else _("Needs practice")
    session.summary = _("%(l)s. Your weakest area is %(w)s (%(s)s/100). Practise again and focus on it.") % {"l": level, "w": weakest[0], "s": weakest[1]}
    session.finished = True
    session.save()


# =================================================================== GitHub import (public API, optional token)
GH_USER = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})$")
GH_REPO = re.compile(r"^[A-Za-z0-9._-]{1,100}$")


class GithubError(Exception):
    pass


def _gh_get(path):
    req = urllib.request.Request("https://api.github.com" + path, headers={"Accept": "application/vnd.github+json", "User-Agent": "ProNet/1.0"})
    tok = os.environ.get("GITHUB_TOKEN")
    if tok:
        req.add_header("Authorization", "Bearer " + tok)
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        if e.code == 404:
            raise GithubError(_("GitHub user or repository not found."))
        if e.code in (403, 429):
            raise GithubError(_("GitHub rate limit reached. Try again later."))
        raise GithubError(_("GitHub is not reachable right now."))
    except Exception:
        raise GithubError(_("GitHub is not reachable right now."))


def parse_github(text):
    """'user', 'https://github.com/user', 'user/repo' or a repo URL -> (owner, repo|None). Raises GithubError."""
    t = (text or "").strip().rstrip("/")
    t = re.sub(r"^https?://(www\.)?github\.com/", "", t, flags=re.I)
    t = re.sub(r"\.git$", "", t)
    parts = [p for p in t.split("/") if p]
    if not parts or len(parts) > 3 or not GH_USER.match(parts[0]) or (len(parts) >= 2 and not GH_REPO.match(parts[1])):
        raise GithubError(_("Enter a GitHub username or repository link."))
    return parts[0], (parts[1] if len(parts) >= 2 else None)


def repo_summary(d):
    topics = [t for t in (d.get("topics") or [])][:4]
    skills = ", ".join(([d["language"]] if d.get("language") else []) + topics)[:200]
    desc = (d.get("description") or "").strip()
    extra = f"\u2605 {d.get('stargazers_count', 0)} stars · {d.get('forks_count', 0)} forks"
    return {
        "full_name": d["full_name"], "title": d["name"][:140], "description": (desc + ("\n" if desc else "") + extra)[:2000],
        "url": d["html_url"], "skills": skills, "stars": d.get("stargazers_count", 0), "language": d.get("language") or "",
    }


def list_repos(owner):
    data = _gh_get(f"/users/{owner}/repos?per_page=60&sort=updated&type=owner")
    repos = [repo_summary(d) for d in data if not d.get("fork") and not d.get("archived")]
    return sorted(repos, key=lambda r: -r["stars"])[:30]


def get_repo(owner, repo):
    return repo_summary(_gh_get(f"/repos/{owner}/{repo}"))


def import_repos(user, names):
    """names = ['owner/repo', ...] -> number created. Data is re-fetched from GitHub, nothing from the form is trusted."""
    from proof.models import Project

    made = 0
    for full in names[:10]:
        try:
            owner, repo = parse_github(full)
            if not repo:
                continue
            info = get_repo(owner, repo)
        except GithubError:
            continue
        if Project.objects.filter(user=user, url=info["url"]).exists():
            continue
        Project.objects.create(user=user, title=info["title"], description=info["description"], url=info["url"], skills=info["skills"])
        made += 1
    return made


# =================================================================== Free post boost
def month_start():
    n = timezone.localtime()
    return n.replace(day=1, hour=0, minute=0, second=0, microsecond=0)


def boosts_left(user):
    from .models import Boost

    used = Boost.objects.filter(user=user, starts__gte=month_start()).count()
    return max(0, settings.BOOST_FREE_PER_MONTH - used)


def boost_error(user, post):
    """None if the post may be boosted now, else a translated reason."""
    from .models import Boost

    if post.author_id != user.id:
        return _("You can only boost your own posts.")
    if post.mod_state:
        return _("This post cannot be boosted.")
    if post.group_id and post.group.privacy != "public":
        return _("Posts in private groups cannot be boosted.")
    if post.is_repost and not post.body:
        return _("Add your own words before boosting a plain repost.")
    if user.restriction:
        return _("Your account is restricted right now.")
    if post.created < timezone.now() - timedelta(days=settings.BOOST_MAX_POST_AGE_DAYS):
        return _("Only posts from the last %(d)s days can be boosted.") % {"d": settings.BOOST_MAX_POST_AGE_DAYS}
    now = timezone.now()
    if Boost.objects.filter(post=post, ends__gt=now).exists():
        return _("This post is already boosted.")
    if boosts_left(user) <= 0:
        return _("You have used all %(n)s free boosts this month.") % {"n": settings.BOOST_FREE_PER_MONTH}
    return None


def start_boost(user, post):
    from .models import Boost

    err = boost_error(user, post)
    if err:
        return None, err
    return Boost.objects.create(post=post, user=user, ends=Boost.default_end()), None


def active_boost_ids():
    from .models import Boost

    now = timezone.now()
    return set(Boost.objects.filter(starts__lte=now, ends__gt=now).values_list("post_id", flat=True))


def boost_stats(boost):
    """Impressions/reach during the boost vs the same span before it."""
    from django.db.models import Count

    from feed.models import PostView

    span = boost.ends - boost.starts
    end = min(boost.ends, timezone.now())
    during = PostView.objects.filter(post=boost.post, created__gte=boost.starts, created__lt=end)
    before = PostView.objects.filter(post=boost.post, created__gte=boost.starts - span, created__lt=boost.starts)
    return {
        "imp": during.count(), "reach": during.values("viewer").distinct().count(),
        "imp_before": before.count(), "reach_before": before.values("viewer").distinct().count(),
    }


# ------------------------------------------------------------------ GitHub account link
def gh_oauth_enabled():
    return bool(os.environ.get("GITHUB_CLIENT_ID") and os.environ.get("GITHUB_CLIENT_SECRET"))


def _apply_profile(acc, d):
    acc.login = d.get("login", acc.login)[:40]
    acc.github_id = d.get("id") or acc.github_id
    acc.name = (d.get("name") or "")[:120]
    acc.avatar_url = (d.get("avatar_url") or "")[:300]
    acc.html_url = (d.get("html_url") or "https://github.com/" + acc.login)[:200]
    acc.public_repos = d.get("public_repos") or 0
    acc.followers = d.get("followers") or 0


def _repo_stats(acc):
    """Total stars and top languages over the member's own public repos (best effort)."""
    try:
        repos = _gh_get("/users/%s/repos?per_page=100&sort=pushed&type=owner" % acc.login)
    except GithubError:
        return
    acc.stars = sum(r.get("stargazers_count", 0) for r in repos if not r.get("fork"))
    langs = {}
    for r in repos:
        if r.get("language") and not r.get("fork"):
            langs[r["language"]] = langs.get(r["language"], 0) + 1
    acc.top_languages = ", ".join(k for k, _v in sorted(langs.items(), key=lambda kv: -kv[1])[:4])[:160]


def refresh_github(acc):
    _apply_profile(acc, _gh_get("/users/" + acc.login))
    _repo_stats(acc)
    acc.synced = timezone.now()
    acc.save()
    return acc


def start_code_link(user, text):
    """Step 1: remember the username and give a code to paste into the GitHub bio. Raises GithubError."""
    import secrets

    from .models import GithubAccount

    owner, repo = parse_github(text)
    d = _gh_get("/users/" + owner)
    if d.get("type") and d["type"] != "User":
        raise GithubError(_("Please enter a personal GitHub account, not an organization."))
    taken = GithubAccount.objects.filter(verified=True, github_id=d.get("id")).exclude(user=user).exists()
    if taken:
        raise GithubError(_("This GitHub account is already linked to another member."))
    acc, _c = GithubAccount.objects.get_or_create(user=user, defaults={"login": owner})
    if acc.login.lower() != owner.lower() or not acc.verify_code:
        acc.verified, acc.method = False, ""
        acc.verify_code = "pronet-" + secrets.token_hex(4)
    _apply_profile(acc, d)
    acc.save()
    return acc


def verify_code_link(acc):
    """Step 2: the code must be in the public GitHub bio right now."""
    d = _gh_get("/users/" + acc.login)
    if not acc.verify_code or acc.verify_code not in (d.get("bio") or ""):
        raise GithubError(_("The code was not found in your GitHub bio yet. Save it on GitHub and try again."))
    from .models import GithubAccount

    if GithubAccount.objects.filter(verified=True, github_id=d.get("id")).exclude(pk=acc.pk).exists():
        raise GithubError(_("This GitHub account is already linked to another member."))
    _apply_profile(acc, d)
    acc.verified, acc.method = True, "code"
    _repo_stats(acc)
    acc.synced = timezone.now()
    acc.save()
    return acc


def oauth_exchange(code, redirect_uri):
    """GitHub sign-in: swap the code for a short-lived token, read who the user is, forget the token."""
    data = urllib.parse.urlencode({"client_id": os.environ["GITHUB_CLIENT_ID"], "client_secret": os.environ["GITHUB_CLIENT_SECRET"], "code": code, "redirect_uri": redirect_uri}).encode()
    req = urllib.request.Request("https://github.com/login/oauth/access_token", data=data, headers={"Accept": "application/json", "User-Agent": "ProNet/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            tok = json.loads(r.read().decode()).get("access_token")
        if not tok:
            raise GithubError(_("GitHub sign-in was not completed."))
        req2 = urllib.request.Request("https://api.github.com/user", headers={"Authorization": "Bearer " + tok, "Accept": "application/vnd.github+json", "User-Agent": "ProNet/1.0"})
        with urllib.request.urlopen(req2, timeout=15) as r:
            return json.loads(r.read().decode())
    except GithubError:
        raise
    except Exception:
        raise GithubError(_("GitHub is not reachable right now."))


def link_from_oauth(user, d):
    from .models import GithubAccount

    if GithubAccount.objects.filter(verified=True, github_id=d.get("id")).exclude(user=user).exists():
        raise GithubError(_("This GitHub account is already linked to another member."))
    acc, _c = GithubAccount.objects.get_or_create(user=user, defaults={"login": d.get("login", "")})
    _apply_profile(acc, d)
    acc.verified, acc.method, acc.verify_code = True, "oauth", ""
    _repo_stats(acc)
    acc.synced = timezone.now()
    acc.save()
    return acc
