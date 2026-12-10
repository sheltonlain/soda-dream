from .models import User


def rewards(request):
    """The customer's points balance, for the navbar Rewards button (verified customers only)."""
    user = getattr(request, "user", None)
    if user is None or not user.is_authenticated or user.role != User.Role.CUSTOMER:
        return {}
    account = getattr(user, "rewards_account", None)
    if account is None:
        return {}
    return {"points_balance": account.points_balance}
