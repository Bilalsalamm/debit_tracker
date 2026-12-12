from decimal import Decimal
from django.contrib import messages
from django.db.models import Sum
from django.shortcuts import get_object_or_404, redirect, render
from .models import Debit, Member


def home(request):
    if request.method == "POST":
        action = request.POST.get("action")

        if action == "settle_member":
            member = get_object_or_404(Member, pk=request.POST.get("member_id"))
            settled_count = Debit.objects.filter(
                member=member,
                is_settled=False,
            ).update(is_settled=True)
            if settled_count:
                messages.success(
                    request,
                    f"All {settled_count} open debits for {member.name} were settled in one payment.",
                )
            else:
                messages.info(request, f"{member.name} has no open debits to settle.")
            return redirect("home")

        if action == "add_member":
            name = request.POST.get("name", "").strip()
            if not name:
                messages.error(request, "Enter a name to add a family member.")
            elif len(name) > 50:
                messages.error(request, "Member names must be 50 characters or fewer.")
            else:
                member = Member.objects.filter(name__iexact=name).first()
                if member and member.is_active:
                    messages.error(request, f"{member.name} is already on the member list.")
                elif member:
                    member.is_active = True
                    member.save(update_fields=["is_active"])
                    messages.success(request, f"{member.name} was added back to the member list.")
                else:
                    Member.objects.create(name=name)
                    messages.success(request, f"{name} was added to the member list.")
            return redirect("home")

        if action == "remove_member":
            member = get_object_or_404(
                Member,
                pk=request.POST.get("member_id"),
                is_active=True,
            )
            member.is_active = False
            member.save(update_fields=["is_active"])
            messages.success(
                request,
                f"{member.name} was removed. Their past transactions are still available.",
            )
            return redirect("home")

        if action == "add_debit":
            amount = Decimal(request.POST.get("amount", "0"))
            member = Member.objects.get(pk=request.POST.get("member"))
            category = request.POST.get("category") or "General"
            note = request.POST.get("note", "")

            Debit.objects.create(
                amount=amount,
                member=member,
                category=category,
                note=note,
            )
            return redirect("home")

    debits = Debit.objects.filter(is_settled=False).select_related("member").order_by("-created_at")
    total_spent = debits.aggregate(total=Sum("amount"))["total"] or Decimal("0.00")
    member_totals = (
        debits.values("member_id", "member__name")
        .annotate(total=Sum("amount"))
        .order_by("member__name")
    )

    context = {
        "debits": debits,
        "total_spent": total_spent,
        "member_totals": member_totals,
        "members": Member.objects.filter(is_active=True).order_by("name"),
    }
    return render(request, "home.html", context)


def transaction_history(request):
    debits = Debit.objects.select_related("member").order_by("-created_at")
    return render(request, "history.html", {"debits": debits})