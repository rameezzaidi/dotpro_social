"""AI tools. Har tool: build(user, data) -> (system, prompt, fallback_text)."""
from core.richtext import to_text
from careers.models import Job
from careers.services import match_score
from careers.services import user_skill_names as _skill_set
from proof.services import badges, strength


def user_skill_names(user):
    return sorted(_skill_set(user))


def _profile_text(user):
    exp = "; ".join(f"{e.title} at {e.company}" for e in user.experiences.all()[:5])
    skills = ", ".join(user_skill_names(user)) or "-"
    return f"Name: {user.full_name}\nHeadline: {user.headline or '-'}\nAbout: {to_text(user.about)[:1500] or '-'}\nLocation: {user.location or '-'}\nExperience: {exp or '-'}\nSkills: {skills}"


SYS = "You are a concise, practical career coach on a professional network. Use plain text with short bullet points. No fluff."


def profile_review(user, data):
    score, items = strength(user)
    todo = [label for done, label, _u in items if not done]
    fb = f"Profile strength: {score}/100.\n"
    fb += ("Next steps:\n" + "\n".join(f"- {t}" for t in todo)) if todo else "Your profile is complete. Keep it fresh with new projects and posts."
    return SYS, f"Review this profile and give 5 concrete improvements.\n{_profile_text(user)}", fb


def headline(user, data):
    skills = user_skill_names(user)[:3]
    role = user.headline or "Professional"
    fb = "Headline ideas:\n" + "\n".join([
        f"- {role} | {' · '.join(skills)}" if skills else f"- {role}",
        f"- {role} helping teams deliver results" ,
        f"- {skills[0] if skills else 'Skilled'} specialist | open to new opportunities",
    ])
    return SYS, f"Write 3 strong LinkedIn-style headlines (max 120 chars each).\n{_profile_text(user)}", fb


def about(user, data):
    skills = ", ".join(user_skill_names(user)[:5]) or "my field"
    fb = (f"I'm {user.full_name}, {user.headline or 'a professional'}{' based in ' + user.location if user.location else ''}. "
          f"I work with {skills} and enjoy turning ideas into results people can measure.\n\n"
          "What I bring: clear communication, ownership, and a habit of learning fast.\n"
          "Open to: collaborations, interesting projects and new opportunities. Let's connect!")
    return SYS, f"Rewrite this person's About section in first person, 80-120 words, confident and specific.\n{_profile_text(user)}", fb


def job_match(user, data):
    job = Job.objects.filter(pk=data.get("job") or 0).first()
    if not job:
        return SYS, "", "Select a job first (open a job and press 'Analyze my match')."
    pct, matched, missing = match_score(user, job.skill_list)
    fb = f"Match for '{job.title}': {pct}%.\nYou have: {', '.join(matched) or '-'}\nSkills to build: {', '.join(missing) or 'none, you match all required skills!'}"
    if missing:
        fb += "\nTip: pass a skill test or add a portfolio project for each missing skill."
    return SYS, f"Skill-gap analysis.\nJob: {job.title}. Required: {job.skills}\n{to_text(job.description)[:800]}\nCandidate:\n{_profile_text(user)}\nGive match %, gaps and a 30-day plan.", fb


def cover_letter(user, data):
    job = Job.objects.filter(pk=data.get("job") or 0).select_related("company").first()
    title = job.title if job else (data.get("text") or "the role")
    where = (job.company.name if job and job.company else (job.poster.full_name if job else "your team"))
    skills = ", ".join(user_skill_names(user)[:4]) or "my skills"
    fb = (f"Dear Hiring Team at {where},\n\nI'm excited to apply for {title}. With experience in {skills}, "
          f"I can contribute quickly and take ownership of results.\n\n"
          f"{('In my current role as ' + user.headline + ', ') if user.headline else ''}I focus on delivering reliable, high-quality work and collaborating closely with the team.\n\n"
          f"I'd welcome the chance to discuss how I can help.\n\nBest regards,\n{user.full_name}")
    jd = f"Job: {job.title}\nRequired: {job.skills}\n{to_text(job.description)[:800]}" if job else f"Role: {title}"
    return SYS, f"Write a tailored 150-word cover letter.\n{jd}\nCandidate:\n{_profile_text(user)}", fb


def roadmap(user, data):
    goal = data.get("text") or "my next role"
    skills = user_skill_names(user)
    fb = (f"90-day roadmap to: {goal}\n"
          f"Days 1-30: Audit gaps. Current skills: {', '.join(skills[:5]) or 'none listed'}. Pick 2 target skills and pass the matching skill tests here.\n"
          "Days 31-60: Build 1-2 portfolio projects and publish them on your profile. Ask connections for endorsements.\n"
          "Days 61-90: Join a challenge or collab project, post your learnings weekly, and apply to 5 jobs per week.")
    return SYS, f"Create a realistic 90-day career roadmap toward: {goal}.\nCandidate:\n{_profile_text(user)}", fb


def business_plan(user, data):
    idea = data.get("text") or "my business idea"
    fb = (f"Lean plan for: {idea}\n"
          "- Problem: who exactly has it, and how do they solve it today?\n"
          "- Customer: pick one narrow first segment (10 people you can talk to this week).\n"
          "- Offer: one clear service/product with a price.\n"
          "- Validation: pre-sell to 3 customers before building.\n"
          "- Channels: this network (posts, services listing), referrals.\n"
          "- Team: post it in Collaborate to find a co-founder.\n"
          "- Money: list monthly costs, price and break-even customers.")
    return SYS, f"Write a lean business plan outline (problem, customer, offer, validation, channels, money, first 30 days) for: {idea}", fb


def coach(user, data):
    q = data.get("text") or "How do I grow my career?"
    fb = ("Built-in coach (no API key set) gives general guidance:\n"
          "- Be specific about your target role.\n- Prove skills with projects and tests, not claims.\n"
          "- Build visibility: post weekly and engage with others.\n- Ask for introductions, not just jobs.\n"
          "Set GROQ_API_KEY (free) to get personalised answers to: " + q)
    return SYS, f"Career question: {q}\nCandidate:\n{_profile_text(user)}", fb


TOOLS = {
    "profile_review": ("Profile review", "Get a strength score and exact next steps.", "shield", profile_review, False, False),
    "headline": ("Headline ideas", "Three strong headline options.", "sparkle", headline, False, False),
    "about": ("About rewrite", "A confident first-person About section.", "sparkle", about, False, False),
    "job_match": ("Job match & skill gap", "See your match % and what to learn.", "target", job_match, False, True),
    "cover_letter": ("Cover letter", "A tailored letter for a job.", "briefcase", cover_letter, True, True),
    "roadmap": ("Career roadmap", "A 90-day plan to your next role.", "target", roadmap, True, False),
    "business_plan": ("Business plan", "Turn an idea into a lean plan.", "building", business_plan, True, False),
    "coach": ("Ask the coach", "Any career question.", "sparkle", coach, True, False),
}
