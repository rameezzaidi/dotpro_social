from django import forms

from core.richtext import RichFormMixin
from django.utils.translation import gettext_lazy as _

from .models import Comment, Post, Story


class PostForm(RichFormMixin, forms.ModelForm):
    rich_fields = ('body',)

    class Meta:
        model = Post
        fields = ["body", "audience"]
        widgets = {"body": forms.Textarea(attrs={"rows": 3, "placeholder": _("Start a post")})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        from django.urls import reverse

        self.fields["audience"].required = False
        self.fields["body"].widget.attrs["data-mentions"] = reverse("feed:mentions")

    def clean(self):
        from . import media

        data = super().clean()
        body = (data.get("body") or "").strip()
        files = self.files.getlist("files") if self.files is not None else []
        self.media_items, errs = media.validate_files([f for f in files if f and f.name])
        for e in errs:
            self.add_error(None, e)
        opts = [o.strip()[:80] for o in self.data.getlist("poll_option") if o and o.strip()] if hasattr(self.data, "getlist") else []
        self.poll_options = []
        if opts:
            if len(opts) < 2:
                self.add_error(None, _("A poll needs at least two options."))
            elif not body:
                self.add_error(None, _("Write your question in the post text to start a poll."))
            elif len({o.lower() for o in opts}) != len(opts):
                self.add_error(None, _("Poll options must be different."))
            else:
                self.poll_options = opts[:6]
        if not body and not self.media_items and not errs and not opts:
            raise forms.ValidationError(_("A post cannot be empty: add text or an attachment."))
        data["body"] = body
        aud = data.get("audience") or "public"
        codes = []
        if aud == "regions":
            from core.tz import countries

            valid = {c for c, _n in countries()}
            raw = self.data.getlist("regions") if hasattr(self.data, "getlist") else []
            codes = sorted({c.strip().upper() for c in raw if c.strip().upper() in valid})[:30]
            if not codes:
                self.add_error(None, _("Choose at least one country for this audience."))
        data["audience"] = aud
        self.region_value = ("," + ",".join(codes) + ",") if codes else ""
        return data

    def save_media(self, post):
        """Save attachments and the poll (if any) of the new post."""
        from datetime import timedelta

        from django.utils import timezone

        from . import media
        from .models import Poll, PollOption

        media.save_media(post, getattr(self, "media_items", []))
        if getattr(self, "poll_options", None):
            try:
                days = min(14, max(1, int(self.data.get("poll_days", 3))))
            except (TypeError, ValueError):
                days = 3
            poll = Poll.objects.create(post=post, ends_at=timezone.now() + timedelta(days=days))
            PollOption.objects.bulk_create([PollOption(poll=poll, text=t, order=i) for i, t in enumerate(self.poll_options)])



class CommentForm(forms.ModelForm):
    class Meta:
        model = Comment
        fields = ["body"]
        widgets = {"body": forms.TextInput(attrs={"placeholder": _("Write a comment...")})}

    def clean_body(self):
        body = self.cleaned_data["body"].strip()
        if not body:
            raise forms.ValidationError(_("A comment cannot be empty."))
        return body


class PostEditForm(RichFormMixin, forms.ModelForm):
    rich_fields = ("body",)

    class Meta:
        model = Post
        fields = ["body"]
        widgets = {"body": forms.Textarea(attrs={"rows": 8})}

    def clean_body(self):
        body = (self.cleaned_data.get("body") or "").strip()
        if not body and not (self.instance.media.exists() or self.instance.image or self.instance.is_repost):
            raise forms.ValidationError(_("A post cannot be empty: add text or an attachment."))
        return body


class StoryForm(forms.ModelForm):
    class Meta:
        model = Story
        fields = ["image", "video", "caption"]
        widgets = {"caption": forms.TextInput(attrs={"placeholder": _("Add a caption (optional)"), "maxlength": 160})}

    def clean(self):
        d = super().clean()
        if not d.get("image") and not d.get("video"):
            raise forms.ValidationError(_("Choose a photo or a short video."))
        if d.get("image") and d.get("video"):
            raise forms.ValidationError(_("Choose either a photo or a video, not both."))
        return d
