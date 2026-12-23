from django import forms

from core.richtext import RichFormMixin

from .models import Product


class ProductForm(RichFormMixin, forms.ModelForm):
    rich_fields = ('content',)

    class Meta:
        model = Product
        fields = ["title", "kind", "summary", "content", "price", "is_active"]
        widgets = {"content": forms.Textarea(attrs={"rows": 10})}


class AmountForm(forms.Form):
    amount = forms.DecimalField(min_value=1, max_digits=9, decimal_places=2)


class PayoutForm(forms.Form):
    amount = forms.DecimalField(min_value=1, max_digits=12, decimal_places=2)
    method = forms.CharField(max_length=60, label="Payout method (Bank / JazzCash / Easypaisa)")
    account = forms.CharField(max_length=120, label="Account title / number")


class ManualPaymentForm(forms.Form):
    amount = forms.DecimalField(min_value=1, max_digits=9, decimal_places=2)
    method = forms.CharField(max_length=60, label="Method (EasyPaisa / JazzCash / Bank)")
    reference = forms.CharField(max_length=120, label="Transaction ID / reference")
    proof = forms.ImageField(label="Screenshot of the payment")

    def clean_proof(self):
        f = self.cleaned_data["proof"]
        if f.size > 4 * 1024 * 1024:
            raise forms.ValidationError("Screenshot must be under 4 MB.")
        return f
