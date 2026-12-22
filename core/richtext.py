"""Rich text for ProNet: a strict HTML allow-list sanitizer, plain-text helpers and a form mixin.

The editor (static/js/editor.js) produces HTML, but the browser is never trusted: everything is sanitized on the
server before it is saved, and again on output. Old plain-text content (no tags) keeps working everywhere."""
import html as htmllib
import re
from html.parser import HTMLParser

from django import forms
from django.core.exceptions import ValidationError
from django.utils.html import urlize
from django.utils.safestring import mark_safe
from django.utils.translation import gettext_lazy as _

ALLOWED = {"p", "br", "strong", "em", "u", "s", "ul", "ol", "li", "blockquote", "h3", "a", "code", "pre"}
RENAME = {"b": "strong", "i": "em", "strike": "s", "del": "s", "div": "p", "h1": "h3", "h2": "h3", "h4": "h3", "h5": "h3", "h6": "h3"}
DROP_WITH_CONTENT = {"script", "style", "iframe", "object", "embed", "svg", "math", "template", "noscript", "head", "title", "textarea", "select", "button", "form"}
VOID = {"br"}
BLOCKS = {"p", "ul", "ol", "li", "blockquote", "h3", "pre"}
SAFE_HREF = re.compile(r"^(https?://|mailto:|tel:)", re.I)
HTML_HINT = re.compile(r"</?(p|br|strong|em|u|s|b|i|ul|ol|li|blockquote|h[1-6]|a|div|span|code|pre)\b[^>]*>", re.I)
URL_RE = re.compile(r"(https?://[^\s<>\"']+[^\s<>\"'.,;:!?)])")
MAX_NESTING = 12


def is_html(value):
    return bool(value and HTML_HINT.search(value))


ARTICLE_ALLOWED = ALLOWED | {"h2", "hr", "img"}
ARTICLE_BLOCKS = BLOCKS | {"h2"}
ARTICLE_VOID = {"br", "hr", "img"}
IMG_PREFIX = "/media/articles/inline/"          # article images are only allowed when they come from our own upload endpoint


class _Clean(HTMLParser):
    def __init__(self, article=False):
        super().__init__(convert_charrefs=True)
        self.out, self.stack, self.skip = [], [], 0
        self.implicit = False   # an auto-opened <p> around loose top-level inline content
        self.article = article
        self.allowed = ARTICLE_ALLOWED if article else ALLOWED
        self.blocks = ARTICLE_BLOCKS if article else BLOCKS
        self.void = ARTICLE_VOID if article else VOID
        self.rename = {k: v for k, v in RENAME.items() if k != "h2"} | {"h1": "h2"} if article else RENAME

    def _close_implicit(self):
        if self.implicit:
            self.out.append("</p>")
            self.implicit = False

    def _open_implicit(self):
        if not self.stack and not self.implicit:
            self.out.append("<p>")
            self.implicit = True

    def _in_link(self):
        return "a" in self.stack

    def handle_starttag(self, tag, attrs):
        tag = self.rename.get(tag, tag)
        if self.skip or tag in DROP_WITH_CONTENT:
            if tag in DROP_WITH_CONTENT:
                self.skip += 1
            return
        if tag == "span" or tag not in self.allowed:
            return
        if tag in ("hr", "img"):                                          # block-level, no children
            self._close_implicit()
            if self.stack and self.stack[-1] == "p":
                self.out.append("</p>")
                self.stack.pop()
            if self.stack:
                return                                                    # never inside lists, quotes ...
            if tag == "hr":
                self.out.append("<hr>")
            else:
                src = next((v for k, v in attrs if k == "src" and v), "").strip()
                alt = next((v for k, v in attrs if k == "alt" and v), "").strip()[:160]
                if src.startswith(IMG_PREFIX) and ".." not in src and "?" not in src and "#" not in src and len(src) < 200:
                    self.out.append('<img src="%s" alt="%s" loading="lazy">' % (htmllib.escape(src, quote=True), htmllib.escape(alt, quote=True)))
            return
        if tag in self.void:
            self._open_implicit()
            self.out.append("<br>")
            return
        if tag in ("p", "li") and self.stack and self.stack[-1] == tag:  # <li>a<li>b  /  <p>a<p>b
            self.out.append("</%s>" % self.stack.pop())
        if tag in self.blocks:
            self._close_implicit()
            if self.stack and self.stack[-1] == "p":                      # <p><ul> is not valid: close the paragraph first
                self.out.append("</p>")
                self.stack.pop()
        else:
            self._open_implicit()
        if len(self.stack) >= MAX_NESTING:
            return
        if tag == "a":
            href = next((v for k, v in attrs if k == "href" and v), "").strip()
            if not SAFE_HREF.match(href) or self._in_link():
                return
            self.out.append('<a href="%s" target="_blank" rel="noopener nofollow ugc">' % htmllib.escape(href, quote=True))
        else:
            self.out.append("<%s>" % tag)
        self.stack.append(tag)

    def handle_startendtag(self, tag, attrs):
        if self.rename.get(tag, tag) in self.void:
            self.handle_starttag(tag, attrs)

    def handle_endtag(self, tag):
        tag = self.rename.get(tag, tag)
        if tag in DROP_WITH_CONTENT:
            self.skip = max(0, self.skip - 1)
            return
        if self.skip or tag not in self.allowed or tag in self.void or tag not in self.stack:
            return
        while self.stack:
            top = self.stack.pop()
            self.out.append("</%s>" % top)
            if top == tag:
                break

    def handle_data(self, data):
        if self.skip or not data:
            return
        if data.strip() or self.stack or self.implicit:
            self._open_implicit()
        elif not self.stack:
            return
        esc = htmllib.escape(data.replace("\xa0", " "), quote=False)
        if not self._in_link():
            esc = URL_RE.sub(lambda m: '<a href="%s" target="_blank" rel="noopener nofollow ugc">%s</a>' % (m.group(1), m.group(1)), esc)
        self.out.append(esc)

    def result(self):
        self._close_implicit()
        while self.stack:
            self.out.append("</%s>" % self.stack.pop())
        return "".join(self.out)


def sanitize(value, article=False):
    """Allow-listed HTML (or '' when there is no visible text). Plain text is converted to paragraphs.
    article=True also allows <h2>, <hr> and <img> (images only from our own article upload folder)."""
    value = value or ""
    if not is_html(value):
        value = "".join("<p>%s</p>" % htmllib.escape(p).replace("\n", "<br>") for p in re.split(r"\n\s*\n", value.strip()) if p.strip())
    parser = _Clean(article=article)
    parser.feed(value)
    parser.close()
    out = parser.result()
    out = re.sub(r"<(p|li|blockquote|h2|h3)>(\s|<br>)*</\1>", "", out)        # empty blocks
    out = re.sub(r"(<br>){3,}", "<br><br>", out).strip()
    if article and "<img" in out and not to_text(out).strip():
        return out
    return out if to_text(out).strip() else ""


def to_text(value):
    """Readable plain text (for previews, search, AI prompts, length checks)."""
    value = value or ""
    if not is_html(value):
        return value
    t = re.sub(r"<\s*br\s*/?>", "\n", value, flags=re.I)
    t = re.sub(r"</\s*(p|li|blockquote|h[1-6]|pre|div|ul|ol)\s*>", "\n", t, flags=re.I)
    t = re.sub(r"<[^>]+>", "", t)
    t = htmllib.unescape(t)
    return re.sub(r"\n{3,}", "\n\n", t).strip()


def render_rich(value):
    """Safe HTML for templates. Plain text (old content) is escaped, auto-linked and given line breaks."""
    value = value or ""
    if is_html(value):
        return mark_safe(sanitize(value))
    return mark_safe(urlize(htmllib.escape(value), nofollow=True).replace("\n", "<br>")) if value else ""


# ------------------------------------------------------------------ forms
class RichFormMixin:
    """List textarea fields in `rich_fields`: they get the editor, and their value is sanitized on the server.
    max_length then counts visible characters, not HTML tags."""

    rich_fields = ()

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name in self.rich_fields:
            field = self.fields.get(name)
            if field is None:
                continue
            limit = getattr(field, "max_length", None)
            field.max_length = None
            field.validators = [v for v in field.validators if v.__class__.__name__ != "MaxLengthValidator"]
            field.widget.attrs.pop("maxlength", None)
            field.widget.attrs["data-rich"] = "1"
            if limit:
                field.widget.attrs["data-max"] = str(limit)
            orig = field.to_python

            def to_python(value, _orig=orig, _limit=limit, _label=field.label):
                value = _orig(value)
                if not value:
                    return value
                if len(value) > (_limit or 100000) * 10 + 2000:
                    raise ValidationError(_("This text is too long."))
                clean = sanitize(value)
                if _limit and len(to_text(clean)) > _limit:
                    raise ValidationError(_("Please keep this under %(n)s characters.") % {"n": _limit})
                return clean

            field.to_python = to_python
