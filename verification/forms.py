from django import forms
from django.utils.translation import gettext_lazy as _

from .models import DOC_TYPES
from .services import MAX_IMAGE_BYTES, IDError, looks_like_image, normalise_id


class StartForm(forms.Form):
    doc_type = forms.ChoiceField(label=_("Document type"), choices=DOC_TYPES, widget=forms.RadioSelect)
    id_number = forms.CharField(label=_("Document number"), max_length=30)
    document = forms.FileField(label=_("Photo of the document"))

    def clean(self):
        data = super().clean()
        dt, num = data.get("doc_type"), data.get("id_number")
        if dt and num:
            try:
                data["number"] = normalise_id(dt, num)
            except IDError as e:
                self.add_error("id_number", _(str(e)))
        f = data.get("document")
        if f:
            head = f.read(16)
            f.seek(0)
            if f.size > MAX_IMAGE_BYTES:
                self.add_error("document", _("The image is too large (maximum 8 MB)."))
            elif not looks_like_image(head):
                self.add_error("document", _("Upload a clear photo of the document (JPG, PNG or WebP)."))
        return data
