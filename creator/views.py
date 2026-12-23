from django.conf import settings
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.csrf import csrf_exempt
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from feed.models import Post
from notifications.services import notify

from . import services
from . import payments
from .forms import AmountForm, ManualPaymentForm, PayoutForm, ProductForm
from .models import Product, Purchase

User = get_user_model()


@login_required
def hub(request):
    w = services.wallet_for(request.user)
    ctx = {
        "wallet": w, "earn": services.earnings(request.user), "fee": services.fee_percent(),
        "products": request.user.products.all(), "txs": w.transactions.all()[:15],
        "payouts": request.user.payouts.all()[:5], "tips": request.user.tips_received.select_related("sender")[:8],
        "purchases": request.user.purchases.select_related("product", "product__seller")[:8],
        "payout_form": PayoutForm(), "topup_form": AmountForm(),
        "demo_topup": payments.demo_topup_allowed(), "stripe_on": payments.stripe_enabled(), "manual_methods": payments.manual_methods(),
        "manual_form": ManualPaymentForm(), "art_donations": request.user.article_donations_received.filter(status="paid").select_related("article", "donor")[:8], "orders": request.user.payment_orders.all()[:6],
    }
    return render(request, "creator/hub.html", ctx)


@login_required
@require_POST
def topup(request):
    f = AmountForm(request.POST)
    if f.is_valid():
        if payments.stripe_enabled() and request.POST.get("gateway") == "stripe":
            try:
                base = request.build_absolute_uri("/")[:-1]
                url = payments.create_stripe_checkout(request.user, f.cleaned_data["amount"], base + reverse("creator:pay_return") + "?ok=1", base + reverse("creator:pay_return"))
                return redirect(url)
            except services.WalletError as e:
                messages.error(request, str(e))
                return redirect("creator:hub")
        if not payments.demo_topup_allowed():
            messages.error(request, _("Please choose a payment method to add money."))
            return redirect("creator:hub")
        try:
            services.topup(request.user, f.cleaned_data["amount"])
            messages.success(request, _("Demo credit added to your wallet."))
        except services.WalletError as e:
            messages.error(request, str(e))
    return redirect("creator:hub")


@login_required
@require_POST
def payout(request):
    f = PayoutForm(request.POST)
    if f.is_valid():
        try:
            services.request_payout(request.user, f.cleaned_data["amount"], f.cleaned_data["method"], f.cleaned_data["account"])
            messages.success(request, _("Payout requested. It will be processed manually."))
        except services.WalletError as e:
            messages.error(request, str(e))
    else:
        messages.error(request, _("Please check the payout form."))
    return redirect("creator:hub")


@login_required
def store(request):
    q = request.GET.get("q", "").strip()
    qs = Product.objects.filter(is_active=True).select_related("seller")
    if q:
        qs = qs.filter(title__icontains=q) | qs.filter(summary__icontains=q)
    owned = set(Purchase.objects.filter(buyer=request.user).values_list("product_id", flat=True))
    return render(request, "creator/store.html", {"items": qs[:60], "owned": owned, "q": q})


@login_required
def product_form(request, pk=None):
    obj = get_object_or_404(Product, pk=pk, seller=request.user) if pk else None
    form = ProductForm(request.POST or None, instance=obj)
    if request.method == "POST" and form.is_valid():
        p = form.save(commit=False)
        p.seller = request.user
        p.save()
        messages.success(request, _("Saved."))
        return redirect(p)
    return render(request, "careers/form.html", {"form": form, "title": _("Edit product") if obj else _("Publish a product"), "back": "creator:hub", "icon": "book"})


@login_required
def product_detail(request, pk):
    p = get_object_or_404(Product.objects.select_related("seller"), pk=pk)
    is_owner = p.seller_id == request.user.id
    owned = is_owner or Purchase.objects.filter(product=p, buyer=request.user).exists()
    if not p.is_active and not is_owner:
        owned = False
    return render(request, "creator/product.html", {"p": p, "owned": owned, "is_owner": is_owner, "balance": services.wallet_for(request.user).balance})


@login_required
@require_POST
def product_buy(request, pk):
    p = get_object_or_404(Product, pk=pk, is_active=True)
    try:
        purchase = services.buy(request.user, p)
        if purchase:
            notify(p.seller, request.user, "purchase", link=p.get_absolute_url())
            messages.success(request, _("Unlocked! Enjoy the content."))
    except services.WalletError as e:
        messages.error(request, _("Not enough balance. Top up your wallet first.") if "Insufficient" in str(e) else str(e))
        return redirect("creator:hub") if "Insufficient" in str(e) else redirect(p)
    return redirect(p)


@login_required
@require_POST
def tip(request, user_id):
    target = get_object_or_404(User, pk=user_id, is_active=True)
    post = Post.objects.filter(pk=request.POST.get("post") or 0).first()
    f = AmountForm(request.POST)
    nxt = request.POST.get("next") or target.get_absolute_url()
    if not nxt.startswith("/"):
        nxt = target.get_absolute_url()
    if f.is_valid():
        try:
            services.send_tip(request.user, target, f.cleaned_data["amount"], post)
            notify(target, request.user, "tip", post=post)
            messages.success(request, _("Tip sent. Thank you for supporting creators!"))
        except services.WalletError as e:
            messages.error(request, _("Not enough balance. Top up your wallet first.") if "Insufficient" in str(e) else str(e))
    return redirect(nxt)


@login_required
def pay_return(request):
    if request.GET.get("ok"):
        messages.success(request, _("Thanks! Your wallet is credited as soon as the payment is confirmed (usually a few seconds)."))
    else:
        messages.info(request, _("Payment cancelled. You were not charged."))
    return redirect("creator:hub")


@login_required
@require_POST
def pay_manual(request):
    if not payments.manual_methods():
        messages.error(request, _("Manual payments are not enabled."))
        return redirect("creator:hub")
    f = ManualPaymentForm(request.POST, request.FILES)
    if f.is_valid():
        try:
            payments.submit_manual(request.user, f.cleaned_data["amount"], f.cleaned_data["method"], f.cleaned_data["reference"], f.cleaned_data["proof"])
        except (payments.ManualPaymentError, services.WalletError) as e:
            messages.error(request, _(str(e)))
        else:
            messages.success(request, _("Payment proof received. We will credit your wallet after checking it."))
    else:
        messages.error(request, _("Please check the payment form (amount, reference and a screenshot under 4 MB)."))
    return redirect("creator:hub")


@csrf_exempt
@require_POST
def stripe_webhook(request):
    import json

    if not payments.verify_stripe_signature(request.body, request.META.get("HTTP_STRIPE_SIGNATURE", ""), settings.STRIPE_WEBHOOK_SECRET):
        return HttpResponse(status=400)
    try:
        event = json.loads(request.body)
    except ValueError:
        return HttpResponse(status=400)
    payments.handle_stripe_event(event)
    return HttpResponse(status=200)
