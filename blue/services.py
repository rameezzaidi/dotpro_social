"""WhatsApp-first blue-collar jobs: phone helpers and the message bot (pure functions, so they are easy to test)."""
import hashlib
import hmac
import json
import re
import urllib.request

from django.conf import settings
from django.db.models import Q

from .models import TRADE_LABEL, BlueJob, BlueProfile

ALIASES = {
    "driver": ["driver", "ڈرائیور", "drivar"], "electrician": ["electrician", "bijli", "الیکٹریشن"], "plumber": ["plumber", "پلمبر"],
    "cook": ["cook", "chef", "baawarchi", "bawarchi", "باورچی"], "guard": ["guard", "security", "chowkidar", "گارڈ"], "mason": ["mason", "mistri", "راج مستری"],
    "carpenter": ["carpenter", "barhai", "بڑھئی"], "painter": ["painter", "rang", "پینٹر"], "welder": ["welder", "ویلڈر"], "ac_tech": ["ac", "ac technician", "ac tech"],
    "mechanic": ["mechanic", "مکینک"], "tailor": ["tailor", "darzi", "درزی"], "rider": ["rider", "delivery", "ڈیلیوری"], "helper": ["helper", "labour", "labor", "mazdoor", "مزدور"],
    "cleaner": ["cleaner", "maid", "safai", "صفائی"], "office_boy": ["office boy", "peon"], "salesman": ["salesman", "sales", "shop"],
}


def clean_phone(raw):
    """Pakistan-friendly: 0300-1234567 / +92 300 1234567 / 923001234567 -> 923001234567."""
    d = re.sub(r"\D", "", raw or "")
    if d.startswith("00"):
        d = d[2:]
    if d.startswith("0"):
        d = "92" + d[1:]
    return d


def phone_ok(d):
    return 10 <= len(d) <= 15


def guess_trade(text):
    t = (text or "").strip().lower()
    for key, words in ALIASES.items():
        if any(w == t or w in t.split() or (len(w) > 3 and w in t) for w in words):
            return key
    return "other" if t else ""


def wa_text_for_job(profile_like, job):
    who = "%s (%s, %s" % (profile_like["name"], TRADE_LABEL.get(profile_like["trade"], ""), profile_like["city"])
    who += ", %s yrs)" % profile_like["years"] if profile_like.get("years") else ")"
    return "Assalam o Alaikum, I saw your job '%s' on ProNet. I am %s. Is it still open?" % (job.title, who)


HELP = ("Welcome to ProNet Work! Send your details like this:\n"
        "work, city, years, monthly pay\n"
        "Example: electrician, Karachi, 5, 40000\n\n"
        "To see jobs send: jobs electrician Karachi")


def _fmt_jobs(qs):
    rows = list(qs[:3])
    if not rows:
        return "No open jobs found right now. We will keep your profile for employers."
    out = []
    for j in rows:
        pay = "PKR %s" % j.salary_min if j.salary_min else ""
        out.append("%s - %s %s\nWhatsApp: +%s" % (j.title, j.city, pay, j.phone))
    return "\n\n".join(out)


def handle_incoming(phone, name, text):
    """-> reply text. Creates / updates a BlueProfile from 'work, city, years, pay' or answers 'jobs <work> <city>'."""
    phone = clean_phone(phone)
    text = (text or "").strip()
    low = text.lower()
    if not text or low in ("hi", "hello", "salam", "assalam o alaikum", "help", "start", "menu"):
        return HELP
    if low.startswith("jobs") or low.startswith("job "):
        words = low.split()[1:]
        trade = next((guess_trade(w) for w in words if guess_trade(w) not in ("", "other")), "")
        qs = BlueJob.objects.filter(is_open=True)
        if trade:
            qs = qs.filter(trade=trade)
        city = " ".join(w for w in words if guess_trade(w) in ("", "other"))
        if city:
            qs = qs.filter(city__icontains=city)
        return _fmt_jobs(qs)
    parts = [p.strip() for p in re.split(r"[,\n،]", text) if p.strip()]
    if len(parts) >= 2:
        trade = guess_trade(parts[0])
        city = parts[1][:60]
        nums = [int(re.sub(r"\D", "", p)) for p in parts[2:] if re.sub(r"\D", "", p)]
        years = nums[0] if nums and nums[0] < 60 else 0
        pay = next((n for n in nums[1:] if n >= 3000), None) or (nums[0] if nums and nums[0] >= 3000 else None)
        if trade and city and phone_ok(phone):
            BlueProfile.objects.update_or_create(phone=phone, defaults={"name": (name or "Worker")[:80], "trade": trade, "city": city, "years": years, "expected_salary": pay, "available": True, "source": "whatsapp"})
            return "Thank you %s! Your profile is saved as %s in %s. Employers can now contact you. Send 'jobs %s' to see openings." % (name or "", TRADE_LABEL.get(trade, trade), city, trade)
    return HELP


# ------------------------------------------------------------------ WhatsApp Cloud API plumbing
def signature_ok(raw_body, header):
    secret = getattr(settings, "WHATSAPP_APP_SECRET", "")
    if not secret:
        return True        # no secret configured: accept (development). In production set WHATSAPP_APP_SECRET.
    want = "sha256=" + hmac.new(secret.encode(), raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(want, header or "")


def extract_messages(payload):
    out = []
    for entry in payload.get("entry", []):
        for ch in entry.get("changes", []):
            v = ch.get("value", {})
            names = {c.get("wa_id"): (c.get("profile") or {}).get("name", "") for c in v.get("contacts", [])}
            for m in v.get("messages", []):
                if m.get("type") == "text":
                    out.append((m.get("from", ""), names.get(m.get("from"), ""), (m.get("text") or {}).get("body", "")))
    return out


def send_whatsapp(to, text):
    token, pid = getattr(settings, "WHATSAPP_TOKEN", ""), getattr(settings, "WHATSAPP_PHONE_ID", "")
    if not (token and pid):
        return False
    req = urllib.request.Request("https://graph.facebook.com/v19.0/%s/messages" % pid, method="POST",
                                 data=json.dumps({"messaging_product": "whatsapp", "to": to, "type": "text", "text": {"body": text[:1500]}}).encode(),
                                 headers={"Authorization": "Bearer " + token, "Content-Type": "application/json"})
    try:
        urllib.request.urlopen(req, timeout=8)
        return True
    except Exception:
        return False
