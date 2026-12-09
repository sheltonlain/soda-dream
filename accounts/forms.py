from django import forms
from django.contrib.auth.forms import UserCreationForm
from django.core.exceptions import ValidationError

from .models import RewardsAccount, User, normalize_phone


class SignupForm(UserCreationForm):
    """Name, email, password, and phone. The email doubles as the login username."""

    first_name = forms.CharField(max_length=150)
    last_name = forms.CharField(max_length=150)
    email = forms.EmailField()
    phone = forms.CharField(max_length=20)

    class Meta:
        model = User
        fields = ("first_name", "last_name", "email", "phone")

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if User.objects.filter(username__iexact=email).exists() or User.objects.filter(email__iexact=email).exists():
            raise ValidationError("An account with this email already exists. Try logging in.")
        return email

    def clean_phone(self):
        phone = normalize_phone(self.cleaned_data["phone"])
        # The verify service is the real guard; this just gives an early, friendly message.
        if RewardsAccount.objects.filter(phone=phone, user__isnull=False).exists():
            raise ValidationError(
                "This phone number already belongs to an online account. Please ask staff for help.",
                code="phone_taken",
            )
        return phone

    def save(self, commit=True):
        user = super().save(commit=False)
        user.username = self.cleaned_data["email"]
        user.role = User.Role.CUSTOMER
        if commit:
            user.save()
        return user


class VerifyPhoneForm(forms.Form):
    code = forms.RegexField(
        regex=r"^\d{6}$",
        error_messages={"invalid": "Enter the 6-digit code."},
        widget=forms.TextInput(attrs={"inputmode": "numeric", "autocomplete": "one-time-code", "maxlength": 6}),
    )
