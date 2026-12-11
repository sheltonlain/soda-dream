from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.shortcuts import redirect, render
from django.views.decorators.http import require_GET, require_POST

from menu.models import RewardItem
from payments.models import GiftCard
from payments.views import RELEASED_CODE_SESSION_KEY

from .forms import SignupForm, VerifyPhoneForm
from .models import PointsTransaction, format_phone
from .permissions import CUSTOMER_ROLES, role_required
from .services import PhoneVerificationError, resend_wait_seconds, send_phone_code, verify_phone

SIMULATED_SMS_NOTE = "SMS is simulated: the code is printed in the server console."


def signup(request):
    if request.user.is_authenticated:
        return redirect("menu:index")
    form = SignupForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        login(request, user)
        send_phone_code(user)
        messages.info(request, f"We sent a 6-digit code to {format_phone(user.phone)}. {SIMULATED_SMS_NOTE}")
        return redirect("accounts:verify_phone")
    phone_taken = form.has_error("phone", code="phone_taken")
    return render(request, "accounts/signup.html", {"form": form, "phone_taken": phone_taken})


@login_required
def verify_phone_view(request):
    user = request.user
    if user.is_phone_verified:
        return redirect("menu:index")
    form = VerifyPhoneForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        try:
            account = verify_phone(user, form.cleaned_data["code"])
        except PhoneVerificationError as e:
            form.add_error("code", str(e))
        else:
            points = f" You have {account.points_balance} points." if account.points_balance else ""
            messages.success(request, f"Phone verified and linked to your rewards account.{points}")
            return redirect("menu:index")
    context = {
        "form": form,
        "phone": format_phone(user.phone),
        "resend_wait": resend_wait_seconds(user),
        "has_code": bool(user.phone_code_hash),
    }
    return render(request, "accounts/verify_phone.html", context)


@login_required
@require_POST
def resend_code(request):
    if request.user.is_phone_verified:
        return redirect("menu:index")
    try:
        send_phone_code(request.user)
    except PhoneVerificationError as e:
        messages.error(request, str(e))
    else:
        messages.info(request, f"New code sent to {format_phone(request.user.phone)}. {SIMULATED_SMS_NOTE}")
    return redirect("accounts:verify_phone")


HISTORY_PER_PAGE = 20


@role_required(*CUSTOMER_ROLES)
@require_GET
def rewards(request):
    """Points balance, the rewards it can buy (and progress toward the rest), and the points history."""
    account = getattr(request.user, "rewards_account", None)
    balance = account.points_balance if account else 0
    rewards = [
        {
            "item": reward,
            "affordable": reward.points_needed(balance) == 0,
            "needed": reward.points_needed(balance),
            "percent": reward.progress_percent(balance),
        }
        for reward in RewardItem.objects.active().prefetch_related("eligible_categories").select_related("size")
    ]
    history = PointsTransaction.objects.visible_to(request.user).select_related("order")
    page_obj = Paginator(history, HISTORY_PER_PAGE).get_page(request.GET.get("page"))
    return render(
        request,
        "accounts/rewards.html",
        {"account": account, "balance": balance, "rewards": rewards, "page_obj": page_obj},
    )


@role_required(*CUSTOMER_ROLES)
@require_GET
def account(request):
    """Profile and the gift card wallet. A card just given away shows its full code here once."""
    gift_cards = GiftCard.objects.visible_to(request.user).usable().prefetch_related("transactions")
    context = {
        "phone": format_phone(request.user.phone) if request.user.phone else "",
        "has_rewards_account": getattr(request.user, "rewards_account", None) is not None,
        "gift_cards": gift_cards,
        "released_card": request.session.pop(RELEASED_CODE_SESSION_KEY, None),
    }
    return render(request, "accounts/account.html", context)
