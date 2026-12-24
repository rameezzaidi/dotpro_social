"""CV builder: gathers a member's profile into one structure, then draws it as a PDF (reportlab) or shows it as HTML."""
import io
import re
from dataclasses import dataclass, field

from django.utils.translation import gettext as _

from core.richtext import to_text

TEMPLATES = ("modern", "classic", "minimal")
ACCENTS = {"blue": "#2563eb", "navy": "#1e3a8a", "teal": "#0f766e", "green": "#15803d", "purple": "#6d28d9", "red": "#b91c1c", "black": "#111827"}
SECTIONS = ("summary", "experience", "education", "skills", "projects", "certifications", "extras")


@dataclass
class Options:
    template: str = "modern"
    accent: str = "blue"
    photo: bool = True
    sections: tuple = SECTIONS
    headline: str = ""
    summary: str = ""
    contact_email: bool = True
    contact_phone: bool = True
    target_role: str = ""
    desired_location: str = ""
    languages: str = ""
    achievements: str = ""
    interests: str = ""

    @classmethod
    def from_profile(cls, p):
        secs = tuple(x for x in p.section_list() if x in SECTIONS)
        return cls(p.template if p.template in TEMPLATES else "modern", p.accent if p.accent in ACCENTS else "blue", p.show_photo, secs,
                   p.headline, p.summary, p.show_email, p.show_phone, p.target_role, p.desired_location, p.languages, p.achievements, p.interests)

    @classmethod
    def from_request(cls, data, profile=None):
        if profile is not None and not data.get("go"):
            return cls.from_profile(profile)
        g = data.get
        tpl = g("template") if g("template") in TEMPLATES else "modern"
        acc = g("accent") if g("accent") in ACCENTS else "blue"
        if data.get("go"):   # form was submitted: unticked boxes mean "off"
            secs = tuple(s for s in SECTIONS if data.get("s_" + s))
            photo, em, ph = bool(data.get("photo")), bool(data.get("c_email")), bool(data.get("c_phone"))
        else:
            secs, photo, em, ph = SECTIONS, True, True, True
        t = lambda k, n: (g(k) or "").strip()[:n]
        return cls(tpl, acc, photo, secs, t("headline", 140), t("summary", 1500), em, ph, t("target_role", 100), t("desired_location", 100),
                   t("languages", 200), t("achievements", 1200), t("interests", 200))

    def save_to(self, profile):
        profile.template, profile.accent, profile.sections = self.template, self.accent, ",".join(self.sections)
        profile.show_photo, profile.show_email, profile.show_phone = self.photo, self.contact_email, self.contact_phone
        profile.headline, profile.summary = self.headline, self.summary
        profile.target_role, profile.desired_location = self.target_role, self.desired_location
        profile.languages, profile.achievements, profile.interests = self.languages, self.achievements, self.interests

    def has(self, s):
        return s in self.sections

    @property
    def color(self):
        return ACCENTS[self.accent]


def _my(d):
    return d.strftime("%b %Y") if d else ""


def _span(a, b, current=False):
    if not a:
        return ""
    return f"{_my(a)} - {_('Present') if current or not b else _my(b)}"


def collect(user, opt):
    """Plain dict of everything the CV shows."""
    exp = [{"title": e.title, "company": e.company, "location": e.location, "period": _span(e.start_date, e.end_date, e.is_current),
            "text": to_text(e.description)} for e in user.experiences.all()]
    edu = []
    for e in user.educations.all():
        yrs = " - ".join(str(x) for x in (e.start_year, e.end_year) if x)
        edu.append({"school": e.school, "degree": ", ".join(x for x in (e.degree, e.field_of_study) if x), "period": yrs})
    projects = []
    try:
        for p in user.projects.all()[:6]:
            projects.append({"title": p.title, "role": p.role, "text": to_text(p.description)[:400], "url": p.url, "skills": ", ".join(p.skill_list())})
    except Exception:
        pass
    certs = []
    try:
        for c in user.certifications.all()[:8]:
            certs.append({"name": c.name, "issuer": c.issuer, "date": _my(c.issued)})
    except Exception:
        pass
    contact = []
    if opt.contact_email and user.email:
        contact.append(user.email)
    if opt.contact_phone and getattr(user, "whatsapp", ""):
        contact.append(user.whatsapp)
    if user.location:
        contact.append(user.location)
    if user.website:
        contact.append(user.website)
    return {
        "name": user.full_name,
        "headline": opt.headline or user.headline or "",
        "summary": opt.summary or to_text(user.about)[:1500],
        "contact": contact,
        "experience": exp, "education": edu, "projects": projects, "certifications": certs,
        "skills": [s.name for s in user.skills.all()],
        "avatar": user.avatar if (opt.photo and user.avatar) else None,
        "languages": opt.languages, "achievements": opt.achievements, "interests": opt.interests,
        "has_extras": bool(opt.languages or opt.achievements or opt.interests),
    }


def _hex(c):
    from reportlab.lib.colors import HexColor

    return HexColor(c)


def _esc(t):
    return (t or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


_NONLATIN = re.compile(r"[^\u0000-\u024F\u2010-\u2027\u20A0-\u20CF]")


def _safe(t):
    """Built-in PDF fonts are Latin only; swap other scripts for '?' instead of drawing black boxes."""
    return _NONLATIN.sub("?", t or "")


def build_pdf(data, opt):
    from reportlab.lib.enums import TA_LEFT
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import HRFlowable, Image, KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    acc = _hex(opt.color)
    grey = _hex("#475569")
    ink = _hex("#0f172a")
    tpl = opt.template
    font, bold = ("Times-Roman", "Times-Bold") if tpl == "classic" else ("Helvetica", "Helvetica-Bold")
    P = lambda name, **kw: ParagraphStyle(name, fontName=kw.pop("fontName", font), alignment=TA_LEFT, textColor=kw.pop("textColor", ink), **kw)
    s_name = P("n", fontName=bold, fontSize=24 if tpl != "minimal" else 20, leading=28, textColor=acc if tpl == "modern" else ink)
    s_head = P("h", fontSize=11.5, leading=15, textColor=grey)
    s_cont = P("c", fontSize=9, leading=12, textColor=grey)
    s_sec = P("s", fontName=bold, fontSize=11 if tpl != "minimal" else 10, leading=14, textColor=acc, spaceBefore=10, spaceAfter=3)
    s_t = P("t", fontName=bold, fontSize=10.5, leading=13)
    s_sub = P("u", fontSize=9.5, leading=12, textColor=grey)
    s_txt = P("x", fontSize=9.5, leading=13)

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=16 * mm, bottomMargin=16 * mm,
                            title=_safe(data["name"]) + " - CV", author=_safe(data["name"]))
    W = A4[0] - 36 * mm
    out = []

    # header
    left = [Paragraph(_esc(_safe(data["name"])), s_name)]
    if data["headline"]:
        left.append(Paragraph(_esc(_safe(data["headline"])), s_head))
    if data["contact"]:
        left.append(Spacer(1, 3))
        left.append(Paragraph(_esc(_safe("  |  ".join(data["contact"]))), s_cont))
    img = None
    if data["avatar"]:
        try:
            with data["avatar"].open("rb") as fh:
                raw = fh.read()
            img = Image(io.BytesIO(raw), width=26 * mm, height=26 * mm)
            img.hAlign = "RIGHT"
        except Exception:
            img = None
    if img is not None:
        t = Table([[left, img]], colWidths=[W - 30 * mm, 30 * mm])
        t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0)]))
        out.append(t)
    else:
        out.extend(left)
    out.append(Spacer(1, 4))
    out.append(HRFlowable(width="100%", thickness=2 if tpl == "modern" else 0.8, color=acc if tpl != "minimal" else _hex("#cbd5e1"), spaceAfter=2))

    def section(title):
        label = _safe(title).upper() if tpl != "classic" else _safe(title)
        out.append(Paragraph(_esc(label), s_sec))
        if tpl == "classic":
            out.append(HRFlowable(width="100%", thickness=0.5, color=grey, spaceAfter=3))

    if opt.has("summary") and data["summary"]:
        section(_("Summary"))
        out.append(Paragraph(_esc(_safe(data["summary"])).replace("\n", "<br/>"), s_txt))
    if opt.has("experience") and data["experience"]:
        section(_("Experience"))
        for e in data["experience"]:
            block = [Paragraph(_esc(_safe(f"{e['title']} - {e['company']}")), s_t),
                     Paragraph(_esc(_safe(" | ".join(x for x in (e["period"], e["location"]) if x))), s_sub)]
            if e["text"]:
                block.append(Paragraph(_esc(_safe(e["text"])).replace("\n", "<br/>"), s_txt))
            block.append(Spacer(1, 5))
            out.append(KeepTogether(block))
    if opt.has("education") and data["education"]:
        section(_("Education"))
        for e in data["education"]:
            out.append(KeepTogether([Paragraph(_esc(_safe(e["school"])), s_t),
                                     Paragraph(_esc(_safe(" | ".join(x for x in (e["degree"], e["period"]) if x))), s_sub), Spacer(1, 4)]))
    if opt.has("skills") and data["skills"]:
        section(_("Skills"))
        out.append(Paragraph(_esc(_safe("  •  ".join(data["skills"]))), s_txt))
    if opt.has("projects") and data["projects"]:
        section(_("Projects"))
        for p in data["projects"]:
            block = [Paragraph(_esc(_safe(p["title"] + (f" - {p['role']}" if p["role"] else ""))), s_t)]
            if p["text"]:
                block.append(Paragraph(_esc(_safe(p["text"])), s_txt))
            meta = " | ".join(x for x in (p["skills"], p["url"]) if x)
            if meta:
                block.append(Paragraph(_esc(_safe(meta)), s_sub))
            block.append(Spacer(1, 5))
            out.append(KeepTogether(block))
    if opt.has("extras") and data["has_extras"]:
        section(_("Additional information"))
        for label, val in ((_("Languages"), data["languages"]), (_("Interests"), data["interests"])):
            if val:
                out.append(Paragraph(f"<b>{_esc(_safe(label))}:</b> {_esc(_safe(val))}", s_txt))
        if data["achievements"]:
            out.append(Paragraph(f"<b>{_esc(_safe(_('Achievements')))}:</b>", s_txt))
            out.append(Paragraph(_esc(_safe(data["achievements"])).replace("\n", "<br/>"), s_txt))
    if opt.has("certifications") and data["certifications"]:
        section(_("Certifications"))
        for c in data["certifications"]:
            out.append(Paragraph(_esc(_safe(" - ".join(x for x in (c["name"], c["issuer"], c["date"]) if x))), s_txt))
    doc.build(out)
    return buf.getvalue()
