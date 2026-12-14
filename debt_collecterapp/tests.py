import json
from datetime import datetime
from decimal import Decimal

from django.test import TestCase
from django.utils import timezone

from .models import Debit, Member, PersonalExpense


class MemberManagementTests(TestCase):
    def test_moving_car_animation_is_limited_to_personal_spending_page(self):
        personal_response = self.client.get("/personal-spending/")
        home_response = self.client.get("/")

        self.assertContains(personal_response, 'class="drive-scene"')
        self.assertContains(personal_response, "prefers-reduced-motion: reduce")
        self.assertNotContains(home_response, 'class="drive-scene"')

    def test_unsettled_debit_can_be_edited_from_its_pencil_icon(self):
        hilal = Member.objects.get(name="Hilal")
        umma = Member.objects.get(name="Umma")
        debit = Debit.objects.create(
            member=hilal,
            amount=Decimal("10.00"),
            category="Food",
            note="Original note",
        )

        edit_page = self.client.get("/", {"edit_debit": debit.pk})

        self.assertContains(edit_page, "Edit Debit")
        self.assertContains(edit_page, f'aria-label="Edit debit for {hilal.name}"')
        self.assertContains(edit_page, f'name="debit_id" value="{debit.pk}"')

        response = self.client.post(
            "/",
            {
                "action": "edit_debit",
                "debit_id": debit.pk,
                "member": umma.pk,
                "amount": "25.50",
                "category": "Travel",
                "note": "Updated note",
            },
        )

        self.assertEqual(response.status_code, 302)
        debit.refresh_from_db()
        self.assertEqual(debit.member, umma)
        self.assertEqual(debit.amount, Decimal("25.50"))
        self.assertEqual(debit.category, "Travel")
        self.assertEqual(debit.note, "Updated note")

    def test_personal_expense_entry_has_separate_totals_and_six_month_trend(self):
        member = Member.objects.get(name="Hilal")
        Debit.objects.create(member=member, amount=Decimal("50.00"))

        response = self.client.post(
            "/personal-spending/",
            {
                "amount": "18.75",
                "spent_on": timezone.localdate().isoformat(),
                "category": "Lunch",
                "note": "Work lunch",
            },
        )

        self.assertEqual(response.status_code, 302)
        expense = PersonalExpense.objects.get()
        self.assertEqual(expense.amount, Decimal("18.75"))
        self.assertEqual(expense.category, "Lunch")

        personal_response = self.client.get("/personal-spending/")
        self.assertContains(personal_response, "₹18.75")
        self.assertContains(personal_response, "Work lunch")
        self.assertContains(personal_response, 'role="listitem"', count=6)

        home_response = self.client.get("/")
        self.assertContains(home_response, "₹50.00")
        self.assertNotContains(home_response, "₹68.75")

    def test_personal_expense_can_be_edited_and_invalid_amount_is_rejected(self):
        expense = PersonalExpense.objects.create(
            amount=Decimal("12.00"),
            spent_on=timezone.localdate(),
            category="Food",
        )

        response = self.client.post(
            "/personal-spending/",
            {
                "expense_id": expense.pk,
                "amount": "15.50",
                "spent_on": timezone.localdate().isoformat(),
                "category": "Travel",
                "note": "Bus fare",
            },
        )

        self.assertEqual(response.status_code, 302)
        expense.refresh_from_db()
        self.assertEqual(expense.amount, Decimal("15.50"))
        self.assertEqual(expense.category, "Travel")

        invalid_response = self.client.post(
            "/personal-spending/",
            {
                "amount": "0",
                "spent_on": timezone.localdate().isoformat(),
                "category": "Food",
                "note": "",
            },
        )

        self.assertEqual(invalid_response.status_code, 200)
        self.assertEqual(PersonalExpense.objects.count(), 1)
        self.assertContains(invalid_response, "greater than or equal to 0.01")

    def test_personal_expense_category_is_blank_when_not_provided(self):
        response = self.client.post(
            "/personal-spending/",
            {
                "amount": "8.00",
                "spent_on": timezone.localdate().isoformat(),
                "note": "Coffee",
            },
        )

        self.assertEqual(response.status_code, 302)
        expense = PersonalExpense.objects.get()
        self.assertEqual(expense.category, "")
        page_response = self.client.get("/personal-spending/")
        self.assertNotContains(page_response, '<span class="tag">General</span>')

    def test_dashboard_has_member_eye_and_single_ledger_eye(self):
        member = Member.objects.get(name="Hilal")
        for index in range(6):
            Debit.objects.create(
                member=member,
                amount=Decimal("12.00"),
                note=f"Eye icon test {index}",
            )

        response = self.client.get("/")

        self.assertContains(response, 'class="balance-eye"', count=1)
        self.assertContains(response, 'class="ledger-eye"', count=1)
        self.assertContains(response, "View latest balance transitions for Hilal")
        self.assertContains(response, 'id="all-transactions-button"', count=1)

    def test_dashboard_shows_older_debits_in_same_table_without_repeating_preview(self):
        member = Member.objects.get(name="Hilal")
        for index in range(6):
            Debit.objects.create(
                member=member,
                amount=Decimal("1.00"),
                note=f"Latest purchase {index}",
            )

        response = self.client.get("/")

        self.assertContains(response, 'class="older-debit-row" hidden')
        self.assertContains(response, 'scope="col">Date', count=1)
        self.assertContains(response, "Latest purchase 0", count=1)
        self.assertContains(response, "Latest purchase 5", count=2)

    def test_dashboard_hides_eye_when_only_five_or_fewer_debits_exist(self):
        member = Member.objects.get(name="Hilal")
        for index in range(5):
            Debit.objects.create(
                member=member,
                amount=Decimal("1.00"),
                note=f"Preview purchase {index}",
            )

        response = self.client.get("/")

        self.assertNotContains(response, 'id="all-transactions-button"')
        self.assertNotContains(response, 'class="older-debit-row"')

    def test_mobile_install_files_are_available(self):
        manifest_response = self.client.get("/manifest.webmanifest")
        worker_response = self.client.get("/sw.js")
        manifest = json.loads(manifest_response.content)

        self.assertEqual(manifest_response["Content-Type"], "application/manifest+json")
        self.assertContains(manifest_response, "PaisaCut")
        self.assertEqual(
            [icon["sizes"] for icon in manifest["icons"]],
            ["192x192", "512x512"],
        )
        self.assertEqual(worker_response["Content-Type"], "application/javascript")
        self.assertContains(worker_response, "self.addEventListener")

    def test_dashboard_lists_members_and_allows_adding_another(self):
        response = self.client.get("/")

        self.assertContains(response, "Hilal")
        self.assertContains(response, "Umma")
        self.assertContains(response, "Vappa")

        response = self.client.post(
            "/",
            {"action": "add_member", "name": "Ali"},
            follow=True,
        )

        self.assertTrue(Member.objects.filter(name="Ali").exists())
        self.assertContains(response, "Ali was added to the member list.")
        self.assertContains(response, "Ali")

    def test_duplicate_member_name_is_rejected_case_insensitively(self):
        response = self.client.post(
            "/",
            {"action": "add_member", "name": "hilal"},
            follow=True,
        )

        self.assertEqual(Member.objects.filter(name__iexact="Hilal").count(), 1)
        self.assertContains(response, "Hilal is already on the member list.")

    def test_debit_is_saved_and_displayed_for_selected_member(self):
        member = Member.objects.get(name="Hilal")
        response = self.client.post(
            "/",
            {
                "action": "add_debit",
                "member": member.pk,
                "amount": "12.50",
                "category": "Food",
                "note": "Groceries",
            },
            follow=True,
        )

        debit = Debit.objects.get()
        self.assertEqual(debit.member, member)
        self.assertEqual(debit.amount, Decimal("12.50"))
        self.assertContains(response, "Hilal")
        self.assertContains(response, "Groceries")
        self.assertContains(response, "Total Amount Spent")
        self.assertContains(response, "₹12.50")
        self.assertNotContains(response, "Remaining balance")
        self.assertNotContains(response, "Update balance")

    def test_removing_member_keeps_history_and_hides_them_from_new_debits(self):
        member = Member.objects.get(name="Hilal")
        Debit.objects.create(member=member, amount=Decimal("10.00"))

        response = self.client.post(
            "/",
            {"action": "remove_member", "member_id": member.pk},
            follow=True,
        )

        member.refresh_from_db()
        self.assertFalse(member.is_active)
        self.assertEqual(Debit.objects.filter(member=member).count(), 1)
        self.assertNotIn(member, response.context["members"])
        self.assertContains(response, "Their past transactions are still available.")

    def test_removed_member_can_be_added_back(self):
        member = Member.objects.get(name="Hilal")
        self.client.post(
            "/",
            {"action": "remove_member", "member_id": member.pk},
        )

        response = self.client.post(
            "/",
            {"action": "add_member", "name": "hilal"},
            follow=True,
        )

        member.refresh_from_db()
        self.assertTrue(member.is_active)
        self.assertContains(response, "Hilal was added back to the member list.")

    def test_member_settlement_clears_all_open_debits_and_preserves_history(self):
        hilal = Member.objects.get(name="Hilal")
        umma = Member.objects.get(name="Umma")
        first_debit = Debit.objects.create(
            member=hilal,
            amount=Decimal("25.00"),
            note="Hilal purchase one",
        )
        second_debit = Debit.objects.create(
            member=hilal,
            amount=Decimal("10.00"),
            note="Hilal purchase two",
        )
        other_debit = Debit.objects.create(
            member=umma,
            amount=Decimal("5.00"),
            note="Umma purchase",
        )

        response = self.client.post(
            "/",
            {"action": "settle_member", "member_id": hilal.pk},
            follow=True,
        )

        first_debit.refresh_from_db()
        second_debit.refresh_from_db()
        other_debit.refresh_from_db()
        self.assertTrue(first_debit.is_settled)
        self.assertTrue(second_debit.is_settled)
        self.assertFalse(other_debit.is_settled)
        self.assertContains(response, "All 2 open debits for Hilal were settled in one payment.")
        self.assertContains(response, "Umma purchase")
        self.assertNotContains(response, "Hilal purchase one")
        self.assertNotContains(response, "Hilal purchase two")

        history_response = self.client.get("/history/")
        self.assertContains(history_response, "Hilal purchase one")
        self.assertContains(history_response, "Hilal purchase two")
        self.assertContains(history_response, "Umma purchase")
        self.assertContains(history_response, "Settled")
        self.assertContains(history_response, "Unsettled")

    def test_dashboard_totals_include_only_unsettled_debits(self):
        member = Member.objects.get(name="Hilal")
        Debit.objects.create(member=member, amount=Decimal("7.00"))
        Debit.objects.create(
            member=member,
            amount=Decimal("20.00"),
            is_settled=True,
        )

        response = self.client.get("/")

        self.assertContains(response, "₹7.00")
        self.assertNotContains(response, "₹27.00")

        history_response = self.client.get("/history/")
        self.assertContains(history_response, "₹7.00")
        self.assertContains(history_response, "₹20.00")
        self.assertContains(history_response, "Unsettled")
        self.assertContains(history_response, "Settled")

    def test_history_can_be_filtered_by_month(self):
        member = Member.objects.get(name="Hilal")
        january_debit = Debit.objects.create(
            member=member,
            amount=Decimal("10.00"),
            note="January purchase",
        )
        february_debit = Debit.objects.create(
            member=member,
            amount=Decimal("20.00"),
            note="February purchase",
        )
        january_debit.created_at = timezone.make_aware(datetime(2025, 1, 15, 10, 0))
        february_debit.created_at = timezone.make_aware(datetime(2025, 2, 15, 10, 0))
        Debit.objects.bulk_update([january_debit, february_debit], ["created_at"])

        response = self.client.get("/history/", {"month": "2025-01"})

        self.assertContains(response, "January purchase")
        self.assertNotContains(response, "February purchase")
        self.assertContains(response, "January 2025")

    def test_history_download_exports_only_the_selected_month(self):
        member = Member.objects.get(name="Hilal")
        january_debit = Debit.objects.create(
            member=member,
            amount=Decimal("10.00"),
            note="January purchase",
        )
        february_debit = Debit.objects.create(
            member=member,
            amount=Decimal("20.00"),
            note="February purchase",
        )
        january_debit.created_at = timezone.make_aware(datetime(2025, 1, 15, 10, 0))
        february_debit.created_at = timezone.make_aware(datetime(2025, 2, 15, 10, 0))
        Debit.objects.bulk_update([january_debit, february_debit], ["created_at"])

        response = self.client.get("/history/download/", {"month": "2025-01"})
        content = response.content.decode("utf-8")

        self.assertEqual(response["Content-Type"], "text/csv; charset=utf-8")
        self.assertIn('filename="transaction_history_2025-01.csv"', response["Content-Disposition"])
        self.assertIn("January purchase", content)
        self.assertNotIn("February purchase", content)

    def test_history_pdf_download_returns_a_pdf_for_the_selected_month(self):
        member = Member.objects.get(name="Hilal")
        debit = Debit.objects.create(
            member=member,
            amount=Decimal("10.00"),
            note="January purchase",
        )
        debit.created_at = timezone.make_aware(datetime(2025, 1, 15, 10, 0))
        debit.save(update_fields=["created_at"])

        response = self.client.get("/history/download/pdf/", {"month": "2025-01"})

        self.assertEqual(response["Content-Type"], "application/pdf")
        self.assertIn('filename="transaction_history_2025-01.pdf"', response["Content-Disposition"])
        self.assertTrue(response.content.startswith(b"%PDF-"))
        self.assertIn(b"/Subtype /Image", response.content)
        self.assertIn(b"/ca", response.content)
