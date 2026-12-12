from decimal import Decimal

from django.test import TestCase

from .models import Debit, Member


class MemberManagementTests(TestCase):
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
