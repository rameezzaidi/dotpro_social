import random
from datetime import date, timedelta

from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from accounts.models import Education, Experience, Skill, User
from chat.services import send_message
from feed.models import Comment, Like, Post, PostView
from network.services import connected_ids
from network.models import Connection
from notifications.services import notify

PASSWORD = "Demo@12345"

PEOPLE = [
    ("Ayesha", "Khan", "Senior Python Developer at Skytech Dynamics", "Karachi, Pakistan", ["Python", "Django", "PostgreSQL"]),
    ("Bilal", "Ahmed", "Digital Marketing Lead at DotPro Innovation", "Lahore, Pakistan", ["SEO", "Meta Ads", "Analytics"]),
    ("Sana", "Malik", "HR Manager at Chery Master Auto", "Karachi, Pakistan", ["Recruitment", "Payroll", "HRMS"]),
    ("Hamza", "Siddiqui", "Full Stack Engineer", "Islamabad, Pakistan", ["React", "Node.js", "TypeScript"]),
    ("Fatima", "Raza", "UI/UX Designer", "Karachi, Pakistan", ["Figma", "Design Systems", "Research"]),
    ("Usman", "Tariq", "Data Analyst at Retail Group", "Faisalabad, Pakistan", ["SQL", "Power BI", "Excel"]),
    ("Zainab", "Hussain", "Product Manager", "Dubai, UAE", ["Roadmaps", "Agile", "Stakeholders"]),
    ("Omar", "Farooq", "DevOps Engineer", "Karachi, Pakistan", ["Docker", "AWS", "CI/CD"]),
    ("Hira", "Anwar", "Customer Experience Specialist", "Karachi, Pakistan", ["CRM", "Escalations", "Surveys"]),
    ("Danish", "Qureshi", "Software Architect", "Riyadh, Saudi Arabia", ["System Design", "Python", "Microservices"]),
]
COMPANIES = ["Skytech Dynamics", "DotPro Innovation", "Chery Master Auto", "TechNova", "Orbit Labs", "BlueWave Solutions"]
POSTS = [
    "Aaj ek naya feature release kiya. Team ki mehnat rang laayi! 🚀",
    "Hiring: humein ek enthusiastic Python developer chahiye. Interested log DM karein.",
    "Remote work me productivity ka sab se bara raaz: clear daily priorities.",
    "Customer experience sirf complaints handle karna nahi, trust banana hai.",
    "Ek tip: har sprint ke baad 15 minute ka honest retrospective zaroor karein.",
    "PostgreSQL indexes ne hamari report query 12s se 300ms par la di.",
    "Networking ka matlab sirf connect karna nahi, value dena bhi hai.",
    "Naya certificate complete kiya — seekhne ka safar jari hai.",
]
COMMENTS = ["Great post!", "Bilkul sahi baat.", "Congratulations 👏", "Helpful, shukriya share karne ka.", "Well said!"]


class Command(BaseCommand):
    help = "Demo users, profiles, connections, posts aur comments banata hai (dobara chalane par purana demo data reset ho jata hai)."

    @transaction.atomic
    def handle(self, *args, **opts):
        random.seed(7)
        User.objects.filter(email__endswith="@demo.pronet").delete()
        users = []
        for i, (fn, ln, headline, loc, skills) in enumerate(PEOPLE):
            u = User.objects.create_user(
                email=f"{fn.lower()}@demo.pronet", password=PASSWORD, first_name=fn, last_name=ln,
                headline=headline, location=loc, open_to_work=(i % 4 == 0),
                about=f"{fn} ek passionate professional hain jo {skills[0]} aur {skills[1]} me kaam karte hain. Nayi cheezein seekhna aur teams ke saath grow karna pasand hai.",
            )
            for s in skills:
                Skill.objects.create(user=u, name=s)
            Experience.objects.create(
                user=u, title=headline.split(" at ")[0], company=headline.split(" at ")[1] if " at " in headline else random.choice(COMPANIES),
                location=loc, start_date=date(2022, 1, 1) + timedelta(days=i * 20), is_current=True,
                description="Team ke saath products deliver karna, quality aur customer satisfaction par focus.",
            )
            Experience.objects.create(
                user=u, title="Associate", company=random.choice(COMPANIES), location=loc,
                start_date=date(2018, 6, 1), end_date=date(2021, 12, 1),
            )
            Education.objects.create(user=u, school="Dadabhoy Institute of Higher Education", degree="BS", field_of_study="Computer Science", start_year=2013, end_year=2017)
            users.append(u)

        # connections: har user agle 2-3 users se connected, kuch pending
        for i, u in enumerate(users):
            for j in (1, 2, 3):
                v = users[(i + j) % len(users)]
                if Connection.objects.filter(sender=u, receiver=v).exists() or Connection.objects.filter(sender=v, receiver=u).exists():
                    continue
                st = Connection.PENDING if j == 3 and i % 2 == 0 else Connection.ACCEPTED
                Connection.objects.create(sender=u, receiver=v, status=st)
                if st == Connection.PENDING:
                    notify(v, u, "connection_request")

        now = timezone.now()
        for n, text in enumerate(POSTS * 2):
            author = users[n % len(users)]
            p = Post.objects.create(author=author, body=text)
            Post.objects.filter(pk=p.pk).update(created=now - timedelta(hours=n * 5 + 1))
            for liker in random.sample(users, k=random.randint(1, 5)):
                if liker != author:
                    Like.objects.get_or_create(user=liker, post=p)
                    notify(author, liker, "like", post=p)
            for commenter in random.sample(users, k=random.randint(0, 2)):
                if commenter != author:
                    Comment.objects.create(post=p, author=commenter, body=random.choice(COMMENTS))
                    notify(author, commenter, "comment", post=p)

        # impressions / reach (demo analytics): har post ko kuch users ne dekha, pichhle 14 din me
        for post in Post.objects.filter(author__in=users):
            viewers = [u for u in users if u.id != post.author_id]
            for v in random.sample(viewers, k=random.randint(3, len(viewers))):
                for _ in range(random.randint(1, 3)):
                    pv = PostView.objects.create(post=post, viewer=v)
                    PostView.objects.filter(pk=pv.pk).update(created=max(post.created, now - timedelta(days=random.randint(0, 13), hours=random.randint(0, 23))))

        # reposts + demo chats
        by_email = {u.email: u for u in users}
        first_post = Post.objects.filter(author=by_email["ayesha@demo.pronet"]).first()
        if first_post:
            for who in ("bilal", "sana"):
                Post.objects.create(author=by_email[f"{who}@demo.pronet"], body="Zaroor parhein 👇", is_repost=True, shared_from=first_post)
        a = by_email["ayesha@demo.pronet"]
        for other in users:
            if other.id in connected_ids(a):
                send_message(other, a, "Assalam o Alaikum! Kaisi hain aap?")
                send_message(a, other, "Walaikum assalam, alhamdulillah. Aap sunao!")
                send_message(other, a, "Ek post share ki hai, zaroor dekhna.", post=Post.objects.filter(author=other).first())
                break

        self.seed_phase3(users, by_email)
        self.seed_phase4(users, by_email)

        if not User.objects.filter(email="admin@pronet.test").exists():
            User.objects.create_superuser(email="admin@pronet.test", password="Admin@12345", first_name="Site", last_name="Admin")
        if not User.objects.filter(email="moderator@pronet.test").exists():  # a second moderator, so appeals can be judged by someone else
            User.objects.create_user(email="moderator@pronet.test", password="Mod@12345", first_name="Mona", last_name="Moderator", is_staff=True)
        self.seed_phase5(by_email)
        self.stdout.write(self.style.SUCCESS(
            f"Demo ready: {len(users)} users (ayesha@demo.pronet ... password {PASSWORD}). Admin: admin@pronet.test / Admin@12345"
        ))

    def seed_phase5(self, by_email):
        """Moderation demo: open reports, a suspended member with a pending appeal, a permanently banned member, a block."""
        from moderation import services as mod
        from moderation.models import UserBlock

        admin = User.objects.get(email="admin@pronet.test")
        moderator = User.objects.get(email="moderator@pronet.test")
        sana, bilal, zainab, hamza = (by_email[f"{n}@demo.pronet"] for n in ("sana", "bilal", "zainab", "hamza"))

        def person(first, last, headline):
            return User.objects.create_user(email=f"{first.lower()}@demo.pronet", password=PASSWORD, first_name=first, last_name=last, headline=headline, location="Karachi, Pakistan")

        kamran = person("Kamran", "Spam", "Growth Hacker")
        faisal = person("Faisal", "Rehan", "Recruiter")
        nadeem = person("Nadeem", "Fraud", "Investment Advisor")

        # 1) open reports: one spam post (two reports, not yet auto-hidden) and one profile
        spam = Post.objects.create(author=kamran, body="Buy 10,000 followers for just Rs 500! DM me now, limited offer 🚀🚀 www.cheap-followers.example")
        mod.create_report(sana, "post", spam, "spam", "Same message sent to me in DM too.")
        mod.create_report(hamza, "post", spam, "spam")
        mod.create_report(bilal, "user", kamran, "fake", "Profile photo is a stock image.")
        # 2) suspended for 3 days, appeal waiting for a *different* moderator than the one who decided
        job = Post.objects.create(author=faisal, body="Urgent hiring! Send Rs 2,000 registration fee to apply. Guaranteed placement.")
        rep, _err = mod.create_report(zainab, "post", job, "scam")
        mod.decide_report(rep, admin, "suspend", "scam", "Posted a job offer that asks applicants for a registration fee.", days=3, note="Looks like an advance-fee scam", remove_content=True)
        s = faisal.sanctions.get()
        mod.create_appeal(faisal, s, "The fee was for a real, government-approved training course that I advertised on behalf of an institute. I can share the registration letter if needed.")
        # 3) permanently banned member (can sign in and claim the account back)
        mod.apply_sanction(nadeem, "ban", "scam", "Collected money for an investment scheme that does not exist. Several members reported losing money.", moderator, note="3 independent reports")
        # 4) a block
        UserBlock.objects.get_or_create(blocker=hamza, blocked=kamran)

    def seed_phase4(self, users, by_email):
        """Pages ka analytics/inbox, groups aur profile views ka demo data."""
        from accounts.models import ProfileView
        from careers.models import Company
        from community.models import FollowEvent, Group, GroupMember, PageMessage, PageThread, PageVisit

        now = timezone.now()
        ay, bi, sa = by_email["ayesha@demo.pronet"], by_email["bilal@demo.pronet"], by_email["sana@demo.pronet"]
        for page in Company.objects.all()[:3]:
            for u in random.sample(users, min(7, len(users))):
                if u.id == page.owner_id:
                    continue
                for _ in range(random.randint(1, 3)):
                    v = PageVisit.objects.create(company=page, viewer=u)
                    PageVisit.objects.filter(pk=v.pk).update(created=now - timedelta(days=random.randint(0, 13), hours=random.randint(0, 20)))
                page.followers.add(u)
                ev = FollowEvent.objects.create(company=page, user=u, followed=True)
                FollowEvent.objects.filter(pk=ev.pk).update(created=now - timedelta(days=random.randint(0, 13)))
            talker = next((u for u in users if u.id != page.owner_id), None)
            if talker:
                t = PageThread.objects.create(company=page, user=talker, admin_unread=True)
                PageMessage.objects.create(thread=t, sender=talker, body="Assalam o Alaikum, aap ki services ki details bhej dein?")
        # groups
        specs = [
            ("Python Developers Pakistan", "public", "Python, Django aur data wale professionals ka group.", ay, [bi, sa]),
            ("Hiring Managers Circle", "private", "Sirf approved members. Hiring tips aur referrals.", bi, [ay]),
        ]
        for name, privacy, desc, owner, joiners in specs:
            g = Group.objects.create(name=name, privacy=privacy, description=desc, creator=owner)
            GroupMember.objects.create(group=g, user=owner, role="admin")
            for j in joiners:
                GroupMember.objects.create(group=g, user=j)
            Post.objects.create(author=owner, group=g, body=f"Welcome to {name}! Apna intro yahan likhein.")
            if joiners:
                Post.objects.create(author=joiners[0], group=g, body="Kya koi remote Django role ke baare me jaanta hai?")
        # pending request on the private group
        GroupMember.objects.create(group=Group.objects.get(name="Hiring Managers Circle"), user=sa, status="pending")
        for who in ("bilal", "zainab"):  # demo: two already-verified members so the badge is visible
            User.objects.filter(email=f"{who}@demo.pronet").update(is_verified=True)
        # profile views for ayesha
        for u in [bi, sa] + users[3:6]:
            if u.id != ay.id:
                pv = ProfileView.objects.create(viewer=u, profile=ay)
                ProfileView.objects.filter(pk=pv.pk).update(created=now - timedelta(days=random.randint(0, 6), hours=random.randint(0, 20)))
                notify(ay, u, "profile_view", link=u.get_absolute_url())

    def seed_phase3(self, users, by_email):
        from careers.models import Application, Company, Job, Service, ServiceRequest
        from collab.models import CollabProject, JoinRequest, Member, Task, Update
        from creator import services as wallet
        from creator.models import Product
        from proof.models import Assessment, Attempt, Certification, Challenge, Project, Question, Submission
        from proof.seed import seed as seed_tests

        seed_tests(Assessment, Question)
        u = {x.first_name.lower(): x for x in users}
        comps = [
            (u["ayesha"], "Nexora Labs", "Software", "Building tools that scale", "Karachi, Pakistan"),
            (u["bilal"], "BrightPath Digital", "Marketing", "Growth marketing for SMEs", "Lahore, Pakistan"),
            (u["sana"], "Orbit Logistics", "Logistics", "Faster deliveries, smarter routes", "Islamabad, Pakistan"),
        ]
        companies = []
        for owner, name, ind, tag, loc in comps:
            c = Company.objects.create(owner=owner, name=name, industry=ind, tagline=tag, location=loc,
                                       about=f"{name} ek growing team hai. Hum talented logon ko hire karte hain aur clients ke saath long-term kaam karte hain.")
            c.followers.add(*random.sample(users, 3))
            companies.append(c)
        jobs_data = [
            (companies[0], "Python Developer", "full_time", "hybrid", "Karachi", "Python, SQL, Django", "Build and maintain backend services and APIs."),
            (companies[0], "Data Analyst", "full_time", "onsite", "Karachi", "SQL, Excel, Python", "Turn business data into dashboards and insights."),
            (companies[1], "Digital Marketing Executive", "full_time", "remote", "Remote", "Digital Marketing, SEO, Analytics", "Plan and run paid and organic campaigns."),
            (companies[1], "Freelance Content Writer", "freelance", "remote", "Remote", "Content Writing, SEO", "Write blog posts for B2B clients."),
            (companies[2], "Project Coordinator", "contract", "onsite", "Islamabad", "Project Management, Communication", "Coordinate shipments and vendors across teams."),
            (None, "UI/UX Designer (Project)", "freelance", "remote", "Remote", "Figma, UI Design", "Redesign a mobile app onboarding flow."),
        ]
        jobs = []
        for i, (c, title, kind, wp, loc, sk, desc) in enumerate(jobs_data):
            j = Job.objects.create(poster=(c.owner if c else u["danish"]), company=c, title=title, kind=kind, workplace=wp,
                                   location=loc, skills=sk, description=desc, budget_min=60000 + i * 10000, budget_max=120000 + i * 15000)
            jobs.append(j)
        for j in jobs[:4]:
            for ap in random.sample([x for x in users if x.id != j.poster_id], 3):
                Application.objects.create(job=j, applicant=ap, cover_letter="Main is role ke liye interested hoon aur kaam jaldi seekh leta hoon.", status=random.choice(["applied", "shortlisted", "interviewing"]))
        services = [
            (u["hamza"], "Website development (Django)", "Development", 25000, "Python, Django, Web Design"),
            (u["fatima"], "Social media management", "Marketing", 15000, "Digital Marketing, Content Writing"),
            (u["omar"], "Brand identity design", "Design", 20000, "Figma, UI Design"),
        ]
        for prov, title, cat, price, sk in services:
            sv = Service.objects.create(provider=prov, title=title, category=cat, price_from=price, skills=sk, delivery_days=7,
                                        description="Professional, on-time delivery with unlimited small revisions. Message karein, scope discuss karte hain.")
        ServiceRequest.objects.create(service=Service.objects.first(), client=u["hira"], message="Hamari company ki website chahiye, kitna time lagega?", budget=30000)
        # portfolio, certifications, test results
        for x in users[:6]:
            Project.objects.create(user=x, title="Client dashboard", description="Built a reporting dashboard used by a 20-person team.", url="https://example.com/demo", skills="Python, SQL")
            Certification.objects.create(user=x, name="Professional Certificate", issuer="Coursera", issued=date(2024, 5, 1))
        py, sq = Assessment.objects.get(slug="python"), Assessment.objects.get(slug="sql")
        for x, a, sc in [(u["ayesha"], py, 100), (u["ayesha"], sq, 83), (u["bilal"], py, 83), (u["hamza"], py, 100)]:
            Attempt.objects.create(user=x, assessment=a, score=sc, passed=sc >= 70)
        ch = Challenge.objects.create(creator=u["ayesha"], title="Build a REST API for a todo app", skill_name="Python", reward="Interview at Nexora Labs",
                                      brief="Create a small REST API (Django or FastAPI) with CRUD, auth and tests. Share repo link.")
        Submission.objects.create(challenge=ch, user=u["hamza"], link="https://github.com/example/todo-api", notes="Includes tests.", status="approved", feedback="Clean code, nice work!")
        Submission.objects.create(challenge=ch, user=u["danish"], link="https://github.com/example/todo", notes="First try")
        # endorsements
        from proof.models import Endorsement
        a = u["ayesha"]
        for sk in a.skills.all()[:2]:
            for e in connected_ids(a):
                Endorsement.objects.get_or_create(skill=sk, endorser_id=e)
        # company page posts + skill-related posts (For you feed)
        from feed.models import Post
        Post.objects.create(author=companies[0].owner, company=companies[0], body="We are hiring a Python developer in Karachi! Django, SQL and clean code matter to us. Apply on ProNet.")
        Post.objects.create(author=companies[1].owner, company=companies[1], body="New blog: 7 SEO and Digital Marketing mistakes SMEs make in 2026.")
        Post.objects.create(author=u["hamza"], body="Tip of the day: use select_related in Django to avoid N+1 queries. #python #django")
        Post.objects.create(author=u["fatima"], body="Our SQL window functions cheat-sheet saved me hours of reporting work this week.")
        Post.objects.create(author=u["omar"], body="Figma auto-layout finally clicked for me. UI Design gets so much faster.")
        Post.objects.create(author=u["hira"], body="Agile retrospectives: keep them short, specific and blameless. Project Management basics that always work.")
        for cmp in companies:
            cmp.followers.add(u["ayesha"])
        # collab
        cp = CollabProject.objects.create(owner=u["usman"], title="Karachi Food Delivery Startup", pitch="Hyper-local delivery for home chefs", stage="idea",
                                          looking_for="Flutter Developer, Marketing Lead", description="Home chefs ko customers se jorna. MVP 8 weeks me launch karna hai.")
        Member.objects.create(project=cp, user=u["usman"], role="Founder")
        Member.objects.create(project=cp, user=u["zainab"], role="Designer")
        Task.objects.create(project=cp, title="Customer interviews (10)", column="doing", assignee=u["usman"])
        Task.objects.create(project=cp, title="Wireframes", column="todo")
        Task.objects.create(project=cp, title="Pick company name", column="done")
        Update.objects.create(project=cp, author=u["usman"], body="Week 1: 6 interviews complete. Chefs ko payments ki fikr hai.")
        JoinRequest.objects.create(project=cp, user=u["omar"], message="Main Flutter me 3 saal ka experience rakhta hoon.")
        # creator economy
        for x in (u["ayesha"], u["bilal"], u["sana"], u["hamza"]):
            wallet.topup(x, 2000)
        pr = Product.objects.create(seller=u["ayesha"], title="Python Interview Prep Guide", kind="ebook", price=500,
                                    summary="60 most asked Python questions with answers.",
                                    content="1. What is a decorator?\n2. Difference between list and tuple...\n(Full guide content here.)")
        Product.objects.create(seller=u["bilal"], title="SEO Checklist Template", kind="template", price=0, summary="A free 40-point SEO audit checklist.", content="1. Check title tags\n2. Check meta descriptions...")
        wallet.buy(u["bilal"], pr)
        wallet.send_tip(u["sana"], u["ayesha"], 100)
