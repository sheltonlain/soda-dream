from django.shortcuts import render

from accounts.permissions import STAFF_ROLES, role_required


@role_required(*STAFF_ROLES)
def staff_board(request):
    """Staff live board. Placeholder until Phase 10."""
    return render(request, "orders/staff_board.html")
