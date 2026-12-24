"""Reads an old CV (PDF or Word) and suggests skills to add to the profile. Nothing is stored; the member confirms each skill."""
import io
import re
import zipfile

MAX_BYTES = 4 * 1024 * 1024

# Common skills, matched as whole words in the CV text. Skills other members already added are matched too.
COMMON = """Python Django Flask FastAPI JavaScript TypeScript React Angular Vue Node.js Express PHP Laravel CodeIgniter Java Spring Kotlin Swift Flutter Dart C++ C# .NET ASP.NET
SQL MySQL PostgreSQL MongoDB Redis SQLite Oracle Docker Kubernetes AWS Azure GCP Linux Git GitHub CI/CD Jenkins HTML CSS Bootstrap Tailwind jQuery AJAX REST API GraphQL
Excel Power BI Tableau SAP ERP CRM Salesforce Odoo QuickBooks Tally Photoshop Illustrator Figma Canva SEO Marketing Branding Copywriting Accounting Auditing Taxation Budgeting
Sales Negotiation Leadership Management Communication Teamwork Recruitment Payroll Training Customer Service Project Management Agile Scrum Jira Data Analysis Machine Learning
Statistics Research Teaching Nursing Pharmacy Logistics Procurement Supply Chain Inventory AutoCAD SolidWorks MATLAB Networking Cybersecurity Cloud DevOps Testing Selenium""".split("\n")
COMMON = [w for line in COMMON for w in re.findall(r"\S+(?: (?:Service|Management|Analysis|Learning|Chain))?", line)]


class ImportError_(Exception):
    pass


def text_of(upload):
    name = (upload.name or "").lower()
    raw = upload.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ImportError_("The file is too large (4 MB limit).")
    if name.endswith(".pdf") and raw.startswith(b"%PDF"):
        from pypdf import PdfReader

        try:
            return "\n".join((p.extract_text() or "") for p in PdfReader(io.BytesIO(raw)).pages[:8])
        except Exception:
            raise ImportError_("This PDF could not be read. Scanned (image) PDFs are not supported.")
    if name.endswith(".docx") and raw.startswith(b"PK"):
        try:
            with zipfile.ZipFile(io.BytesIO(raw)) as z:
                if sum(i.file_size for i in z.infolist()) > 30 * 1024 * 1024:
                    raise ImportError_("This file looks damaged.")
                xml = z.read("word/document.xml").decode("utf8", "ignore")
        except (zipfile.BadZipFile, KeyError):
            raise ImportError_("This Word file could not be read.")
        return re.sub(r"<[^>]+>", " ", xml.replace("</w:p>", "\n"))
    raise ImportError_("Upload a PDF or a .docx Word file.")


def suggest_skills(text, have, extra_known=()):
    """Skills found in the text that the member does not have yet (order of appearance, max 30)."""
    low = text.lower()
    have = {h.lower() for h in have}
    found = []
    for cand in list(COMMON) + list(extra_known):
        c = cand.strip()
        if not c or len(c) > 40 or c.lower() in have or c in found:
            continue
        if re.search(r"(?<![A-Za-z0-9+#])" + re.escape(c.lower()) + r"(?![A-Za-z0-9+#])", low):
            found.append(c)
    return found[:30]
