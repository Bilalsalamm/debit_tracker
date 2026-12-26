import csv
from datetime import date
from decimal import Decimal
from io import BytesIO
from itertools import groupby
from pathlib import Path
from urllib.parse import quote
from xml.sax.saxutils import escape

from django.http import HttpResponse, HttpResponseBadRequest
from django.contrib import messages
from django.db.models import Count, Q, Sum
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.dateparse import parse_date
from django.utils import timezone
from django.utils.text import slugify
from django.utils.timezone import localtime
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import LongTable, Paragraph, SimpleDocTemplate, TableStyle

from .forms import DebitForm, MemberPhoneForm, PersonalExpenseForm
from .models import Debit, Member, PersonalExpense


def _history_debits(month, member_id=""):
    debits = Debit.objects.select_related("member").order_by("-created_at")
    if month:
        parsed_month = parse_date(f"{month}-01")
        if parsed_month is None or parsed_month.strftime("%Y-%m") != month:
            return None
        debits = debits.filter(
            created_at__year=parsed_month.year,
            created_at__month=parsed_month.month,
        )

    if member_id:
        try:
            member_id = int(member_id)
        except ValueError:
            return None
        selected_member = Member.objects.filter(pk=member_id).first()
        if selected_member is None:
            return None
        debits = debits.filter(member=selected_member)

    return debits


def _group_debits_by_day(debits, preview_limit=5):
    groups = []
    index = 0
    for day, day_debits in groupby(
        debits,
        key=lambda debit: localtime(debit.created_at).date(),
    ):
        items = []
        for debit in day_debits:
            is_older = index >= preview_limit
            items.append({"debit": debit, "is_older": is_older})
            index += 1
        groups.append(
            {
                "date": day,
                "items": items,
                "is_older": all(item["is_older"] for item in items),
            }
        )
    return groups, max(0, index - preview_limit)


def home(request):
    debit_to_edit = None
    debit_form = DebitForm()

    if request.method == "POST":
        action = request.POST.get("action")

        if action == "settle_member":
            member = get_object_or_404(Member, pk=request.POST.get("member_id"))
            open_debits = Debit.objects.filter(
                member=member,
                is_settled=False,
            )
            settled_total = open_debits.aggregate(total=Sum("amount"))["total"] or Decimal("0.00")
            settled_count = open_debits.update(is_settled=True)
            if settled_count:
                messages.success(
                    request,
                    f"All {settled_count} open debits for {member.name} were settled in one payment.",
                )
                if member.phone_number:
                    sms_body = (
                        f"Hi {member.name},\n\n"
                        f"Your outstanding balance of ₹{settled_total:,.2f} "
                        "has been successfully settled.\n\n"
                        "Thank you for being a valued member of PaisaCut. "
                        "We truly appreciate your trust and association.\n\n"
                        "Best regards,\n"
                        "Team PaisaCut\n\n"
                        "This is an automatically generated notification. "
                        "Please do not reply to this message."
                    )
                    request.session["settlement_sms"] = {
                        "member_name": member.name,
                        "amount": f"{settled_total:.2f}",
                        "href": (
                            f"sms:{quote(member.phone_number, safe='+')}"
                            f"?body={quote(sms_body, safe='')}"
                        ),
                    }
                else:
                    request.session.pop("settlement_sms", None)
                    messages.info(
                        request,
                        f"Add a mobile number for {member.name} in Family Members to enable SMS.",
                    )
            else:
                messages.info(request, f"{member.name} has no open debits to settle.")
            return redirect("home")

        if action == "add_member":
            name = request.POST.get("name", "").strip()
            phone_form = MemberPhoneForm(request.POST)
            if not name:
                messages.error(request, "Enter a name to add a family member.")
            elif len(name) > 50:
                messages.error(request, "Member names must be 50 characters or fewer.")
            elif not phone_form.is_valid():
                messages.error(request, phone_form.errors["phone_number"][0])
            else:
                phone_number = phone_form.cleaned_data["phone_number"]
                member = Member.objects.filter(name__iexact=name).first()
                if member and member.is_active:
                    messages.error(request, f"{member.name} is already on the member list.")
                elif member:
                    member.is_active = True
                    update_fields = ["is_active"]
                    if phone_number:
                        member.phone_number = phone_number
                        update_fields.append("phone_number")
                    member.save(update_fields=update_fields)
                    messages.success(request, f"{member.name} was added back to the member list.")
                else:
                    Member.objects.create(name=name, phone_number=phone_number)
                    messages.success(request, f"{name} was added to the member list.")
            return redirect("home")

        if action == "update_member_phone":
            member = get_object_or_404(
                Member,
                pk=request.POST.get("member_id"),
                is_active=True,
            )
            phone_form = MemberPhoneForm(request.POST)
            if phone_form.is_valid():
                member.phone_number = phone_form.cleaned_data["phone_number"]
                member.save(update_fields=["phone_number"])
                if member.phone_number:
                    messages.success(request, f"SMS number saved for {member.name}.")
                else:
                    messages.success(request, f"SMS number removed for {member.name}.")
            else:
                messages.error(request, phone_form.errors["phone_number"][0])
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

        if action == "edit_debit":
            debit_to_edit = get_object_or_404(
                Debit,
                pk=request.POST.get("debit_id"),
                is_settled=False,
            )
            debit_form = DebitForm(request.POST, instance=debit_to_edit)
            if debit_form.is_valid():
                debit_form.save()
                messages.success(request, "Debit updated.")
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
    else:
        edit_id = request.GET.get("edit_debit")
        if edit_id:
            debit_to_edit = get_object_or_404(
                Debit,
                pk=edit_id,
                is_settled=False,
            )
            debit_form = DebitForm(instance=debit_to_edit)

    settlement_sms = request.session.pop("settlement_sms", None)
    all_debits = Debit.objects.select_related("member").order_by("-created_at", "-pk")
    open_debits = all_debits.filter(is_settled=False)
    settled_debits = all_debits.filter(is_settled=True)
    debit_counts = all_debits.aggregate(
        total=Count("pk"),
        open=Count("pk", filter=Q(is_settled=False)),
        settled=Count("pk", filter=Q(is_settled=True)),
    )
    total_spent = open_debits.aggregate(total=Sum("amount"))["total"] or Decimal("0.00")
    member_totals = (
        open_debits.values("member_id", "member__name")
        .annotate(total=Sum("amount"))
        .order_by("member__name")
    )
    member_balances = []
    for item in member_totals:
        member_balances.append(
            {
                **item,
                "transactions": list(
                    open_debits.filter(member_id=item["member_id"])[:5]
                ),
            }
        )

    selected_status = request.GET.get("status", "unsettled")
    if selected_status not in {"all", "unsettled", "settled"}:
        selected_status = "unsettled"
    status_debits = {
        "all": all_debits,
        "unsettled": open_debits,
        "settled": settled_debits,
    }[selected_status]
    filtered_debits = list(status_debits)
    transaction_groups, older_debit_count = _group_debits_by_day(filtered_debits)

    context = {
        "transaction_groups": transaction_groups,
        "transaction_count": len(filtered_debits),
        "all_debit_count": debit_counts["total"],
        "open_debit_count": debit_counts["open"],
        "settled_debit_count": debit_counts["settled"],
        "older_debit_count": older_debit_count,
        "selected_status": selected_status,
        "total_spent": total_spent,
        "member_totals": member_totals,
        "member_balances": member_balances,
        "members": Member.objects.filter(is_active=True).order_by("name"),
        "debit_to_edit": debit_to_edit,
        "debit_form": debit_form,
        "settlement_sms": settlement_sms,
    }
    return render(request, "home.html", context)


def manifest(request):
    return HttpResponse(
        """{
  "name": "PaisaCut - Family Debit Tracker",
  "short_name": "PaisaCut",
  "description": "Track and settle family debits.",
  "start_url": "/",
  "scope": "/",
  "display": "standalone",
  "background_color": "#0c0f14",
  "theme_color": "#f59e0b",
  "icons": [
    {
      "src": "/static/pwa-192.png",
      "sizes": "192x192",
      "type": "image/png",
      "purpose": "any"
    },
    {
      "src": "/static/pwa-512.png",
      "sizes": "512x512",
      "type": "image/png",
      "purpose": "any"
    }
  ]
}""",
        content_type="application/manifest+json",
    )


def service_worker(request):
    return HttpResponse(
        """const CACHE_NAME = "paisacut-v1";
const APP_SHELL = ["/", "/history/"];

self.addEventListener("install", event => {
  event.waitUntil(caches.open(CACHE_NAME).then(cache => cache.addAll(APP_SHELL)));
  self.skipWaiting();
});

self.addEventListener("activate", event => {
  event.waitUntil(
    caches.keys().then(keys =>
      Promise.all(keys.filter(key => key !== CACHE_NAME).map(key => caches.delete(key)))
    )
  );
  self.clients.claim();
});

self.addEventListener("fetch", event => {
  if (event.request.method !== "GET") return;
  event.respondWith(
    fetch(event.request)
      .then(response => {
        const copy = response.clone();
        caches.open(CACHE_NAME).then(cache => cache.put(event.request, copy));
        return response;
      })
      .catch(() => caches.match(event.request))
  );
});""",
        content_type="application/javascript",
    )


def personal_spending(request):
    expense_to_edit = None
    if request.method == "POST":
        expense_id = request.POST.get("expense_id")
        if expense_id:
            expense_to_edit = get_object_or_404(PersonalExpense, pk=expense_id)
        form = PersonalExpenseForm(request.POST, instance=expense_to_edit)
        if form.is_valid():
            expense = form.save()
            action = "updated" if expense_to_edit else "added"
            messages.success(request, f"Personal expense {action}.")
            return redirect("personal_spending")
    else:
        expense_id = request.GET.get("edit")
        if expense_id:
            expense_to_edit = get_object_or_404(PersonalExpense, pk=expense_id)
        form = PersonalExpenseForm(instance=expense_to_edit)

    today = timezone.localdate()
    months = []
    for offset in range(5, -1, -1):
        month_index = today.year * 12 + today.month - 1 - offset
        year, zero_based_month = divmod(month_index, 12)
        months.append(date(year, zero_based_month + 1, 1))

    totals_by_month = {
        (row["spent_on__year"], row["spent_on__month"]): row["total"]
        for row in PersonalExpense.objects.filter(spent_on__gte=months[0])
        .values("spent_on__year", "spent_on__month")
        .annotate(total=Sum("amount"))
    }
    trend = [
        {
            "month": month,
            "total": totals_by_month.get((month.year, month.month), Decimal("0.00")),
        }
        for month in months
    ]
    max_month_total = max((item["total"] for item in trend), default=Decimal("0.00"))
    for item in trend:
        item["percentage"] = (
            int(item["total"] * 100 / max_month_total)
            if max_month_total
            else 0
        )

    return render(
        request,
        "personal_spending.html",
        {
            "form": form,
            "expense_to_edit": expense_to_edit,
            "expenses": PersonalExpense.objects.all(),
            "trend": trend,
            "current_month_total": totals_by_month.get(
                (today.year, today.month),
                Decimal("0.00"),
            ),
            "six_month_total": sum(
                (item["total"] for item in trend),
                Decimal("0.00"),
            ),
        },
    )


def transaction_history(request):
    selected_month = request.GET.get("month", "")
    selected_member_id = request.GET.get("member", "")
    debits = _history_debits(selected_month, selected_member_id)
    if debits is None:
        return HttpResponseBadRequest("Invalid month or member.")

    months = Debit.objects.dates("created_at", "month", order="DESC")
    selected_member = (
        Member.objects.filter(pk=int(selected_member_id)).first()
        if selected_member_id
        else None
    )
    return render(
        request,
        "history.html",
        {
            "debits": debits,
            "months": months,
            "selected_month": selected_month,
            "members": Member.objects.order_by("name"),
            "selected_member": selected_member,
        },
    )


def download_history(request):
    selected_month = request.GET.get("month", "")
    selected_member_id = request.GET.get("member", "")
    debits = _history_debits(selected_month, selected_member_id)
    if debits is None:
        return HttpResponseBadRequest("Invalid month or member.")

    response = HttpResponse(content_type="text/csv; charset=utf-8")
    selected_member = (
        Member.objects.filter(pk=int(selected_member_id)).first()
        if selected_member_id
        else None
    )
    member_filename = ""
    if selected_member:
        member_slug = slugify(selected_member.name) or f"member_{selected_member.pk}"
        member_filename = f"_{member_slug}"
    filename = f"transaction_history{member_filename}_{selected_month or 'all_months'}.csv"
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    writer = csv.writer(response)
    writer.writerow(["Date", "Member", "Category", "Note", "Amount", "Status"])
    for debit in debits:
        writer.writerow(
            [
                localtime(debit.created_at).strftime("%Y-%m-%d %H:%M"),
                debit.member.name,
                debit.category,
                debit.note,
                debit.amount,
                "Settled" if debit.is_settled else "Unsettled",
            ]
        )
    return response


def download_history_pdf(request):
    selected_month = request.GET.get("month", "")
    selected_member_id = request.GET.get("member", "")
    debits = _history_debits(selected_month, selected_member_id)
    if debits is None:
        return HttpResponseBadRequest("Invalid month or member.")

    buffer = BytesIO()
    page_size = landscape(A4)
    page_width, page_height = page_size
    page_margin = 15 * mm
    month_label = (
        parse_date(f"{selected_month}-01").strftime("%B %Y")
        if selected_month
        else "All months"
    )
    selected_member = (
        Member.objects.filter(pk=int(selected_member_id)).first()
        if selected_member_id
        else None
    )
    member_filename = ""
    if selected_member:
        member_slug = slugify(selected_member.name) or f"member_{selected_member.pk}"
        member_filename = f"_{member_slug}"
    debit_count = debits.count()
    total_amount = debits.aggregate(total=Sum("amount"))["total"] or Decimal("0.00")
    document = SimpleDocTemplate(
        buffer,
        pagesize=page_size,
        rightMargin=page_margin,
        leftMargin=page_margin,
        topMargin=42 * mm,
        bottomMargin=18 * mm,
    )
    logo_path = Path(__file__).resolve().parent / "static" / "logo.png"

    def draw_page_chrome(canvas, pdf_document):
        canvas.saveState()
        logo_size = 145 * mm
        canvas.setFillAlpha(0.055)
        canvas.drawImage(
            str(logo_path),
            (page_width - logo_size) / 2,
            (page_height - logo_size) / 2,
            width=logo_size,
            height=logo_size,
            preserveAspectRatio=True,
            anchor="c",
            mask="auto",
        )
        canvas.setFillAlpha(1)
        canvas.drawImage(
            str(logo_path),
            page_margin,
            page_height - 26 * mm,
            width=14 * mm,
            height=14 * mm,
            preserveAspectRatio=True,
            anchor="c",
            mask="auto",
        )
        canvas.setFillColor(colors.HexColor("#d97706"))
        canvas.setFont("Helvetica-Bold", 9)
        canvas.drawString(page_margin + 19 * mm, page_height - 14 * mm, "PAISACUT")
        canvas.setFillColor(colors.HexColor("#0f172a"))
        canvas.setFont("Helvetica-Bold", 17)
        canvas.drawString(
            page_margin + 19 * mm,
            page_height - 25 * mm,
            "Transaction History",
        )
        canvas.setFillColor(colors.HexColor("#475569"))
        canvas.setFont("Helvetica-Bold", 10)
        canvas.drawRightString(page_width - page_margin, page_height - 24 * mm, month_label)
        canvas.setStrokeColor(colors.HexColor("#cbd5e1"))
        canvas.setLineWidth(0.7)
        canvas.line(
            page_margin,
            page_height - 32 * mm,
            page_width - page_margin,
            page_height - 32 * mm,
        )
        canvas.setFillColor(colors.HexColor("#64748b"))
        canvas.setFont("Helvetica", 8)
        canvas.drawString(
            page_margin,
            page_height - 38 * mm,
            f"{debit_count} transactions  |  Total INR {total_amount:,.2f}",
        )
        canvas.setStrokeColor(colors.HexColor("#e2e8f0"))
        canvas.line(page_margin, 12 * mm, page_width - page_margin, 12 * mm)
        canvas.setFillColor(colors.HexColor("#64748b"))
        canvas.setFont("Helvetica", 8)
        canvas.drawString(page_margin, 7 * mm, "PaisaCut")
        canvas.drawRightString(
            page_width - page_margin,
            7 * mm,
            f"Page {pdf_document.page}",
        )
        canvas.restoreState()

    styles = getSampleStyleSheet()
    cell_style = ParagraphStyle(
        "HistoryCell",
        parent=styles["BodyText"],
        fontName="Helvetica",
        fontSize=8,
        leading=10,
    )
    header_style = ParagraphStyle(
        "HistoryHeader",
        parent=cell_style,
        textColor=colors.white,
        fontName="Helvetica-Bold",
        fontSize=8.5,
    )
    rows = [
        [
            Paragraph(label, header_style)
            for label in ("Date", "Member", "Category", "Note", "Amount (INR)", "Status")
        ]
    ]
    for debit in debits:
        rows.append(
            [
                Paragraph(escape(localtime(debit.created_at).strftime("%Y-%m-%d %H:%M")), cell_style),
                Paragraph(escape(debit.member.name), cell_style),
                Paragraph(escape(debit.category), cell_style),
                Paragraph(escape(debit.note), cell_style),
                Paragraph(escape(str(debit.amount)), cell_style),
                Paragraph("Settled" if debit.is_settled else "Unsettled", cell_style),
            ]
        )

    table = LongTable(
        rows,
        colWidths=(33 * mm, 38 * mm, 33 * mm, 105 * mm, 30 * mm, 28 * mm),
        repeatRows=1,
    )
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1a2130")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("LINEBELOW", (0, 0), (-1, 0), 0.8, colors.HexColor("#1a2130")),
                ("LINEBELOW", (0, 1), (-1, -1), 0.35, colors.HexColor("#dbe3ec")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("ALIGN", (4, 1), (4, -1), "RIGHT"),
                ("ALIGN", (5, 1), (5, -1), "CENTER"),
                ("LEFTPADDING", (0, 0), (-1, -1), 8),
                ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                ("TOPPADDING", (0, 0), (-1, -1), 7),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
            ]
        )
    )
    document.build(
        [table],
        onFirstPage=draw_page_chrome,
        onLaterPages=draw_page_chrome,
    )

    filename = f"transaction_history{member_filename}_{selected_month or 'all_months'}.pdf"
    response = HttpResponse(buffer.getvalue(), content_type="application/pdf")
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    return response