from django import forms

from core.richtext import RichFormMixin

from .models import CollabProject, JoinRequest


class ProjectForm(RichFormMixin, forms.ModelForm):
    rich_fields = ('description',)

    class Meta:
        model = CollabProject
        fields = ["title", "pitch", "description", "stage", "looking_for", "is_open"]
        widgets = {"description": forms.Textarea(attrs={"rows": 6})}


class JoinForm(RichFormMixin, forms.ModelForm):
    rich_fields = ('message',)

    class Meta:
        model = JoinRequest
        fields = ["message"]
        widgets = {"message": forms.Textarea(attrs={"rows": 3})}
