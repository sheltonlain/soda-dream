from django.contrib import messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.shortcuts import get_object_or_404, redirect
from django.views.decorators.http import require_POST

from accounts.permissions import CUSTOMER_ROLES, role_required

from .models import GiftCard

# Session key holding the code of a card just given away, shown once on the account page.
RELEASED_CODE_SESSION_KEY = "released_gift_card"


@role_required(*CUSTOMER_ROLES)
@require_POST
def add_gift_card(request):
    """Save a gift card to the customer's account by its code (same claim rule as checkout)."""
    account = getattr(request.user, "rewards_account", None)
    if account is None or request.user.needs_phone_verification:
        messages.error(request, "Verify your phone to add a gift card.")
        return redirect("accounts:account")
    try:
        card = GiftCard.find(request.POST.get("code", ""))
        card.claim(account)
    except PermissionDenied:
        messages.error(request, "That gift card belongs to another account. Please ask staff.")
    except ValidationError as e:
        messages.error(request, " ".join(e.messages))
    else:
        messages.success(request, f"Gift card ••••{card.last4} (${card.balance}) was added to your account.")
    return redirect("accounts:account")


@role_required(*CUSTOMER_ROLES)
@require_POST
def give_away_gift_card(request, pk):
    """Release one of the customer's cards so a friend can claim it, then show its full code once."""
    card = get_object_or_404(GiftCard.objects.visible_to(request.user), pk=pk)
    try:
        card.release(request.user.rewards_account)
    except ValidationError as e:
        messages.error(request, " ".join(e.messages))
    else:
        request.session[RELEASED_CODE_SESSION_KEY] = {"code": card.display_code, "balance": str(card.balance)}
    return redirect("accounts:account")
