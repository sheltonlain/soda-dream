from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST

from .forms import SignupForm, VerifyPhoneForm
from .models import format_phone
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
