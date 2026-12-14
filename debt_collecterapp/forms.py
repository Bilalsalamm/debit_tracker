from decimal import Decimal

from django import forms
from django.db.models import Q

from .models import Debit, Member, PersonalExpense


class DebitForm(forms.ModelForm):
    amount = forms.DecimalField(
        label="Amount (₹)",
        max_digits=10,
        decimal_places=2,
        min_value=Decimal("0.01"),
        widget=forms.NumberInput(attrs={"step": "0.01", "min": "0.01", "placeholder": "0.00"}),
    )

    class Meta:
        model = Debit
        fields = ["member", "amount", "category", "note"]
        widgets = {
            "category": forms.TextInput(attrs={"placeholder": "e.g. Groceries"}),
            "note": forms.TextInput(attrs={"placeholder": "Optional details"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["member"].empty_label = "Choose a member"
        self.fields["member"].queryset = Member.objects.filter(is_active=True)
        if self.instance.pk and not self.instance.member.is_active:
            self.fields["member"].queryset = Member.objects.filter(
                Q(is_active=True) | Q(pk=self.instance.member_id)
            ).order_by("name")


class PersonalExpenseForm(forms.ModelForm):
    amount = forms.DecimalField(
        label="Amount (₹)",
        max_digits=10,
        decimal_places=2,
        min_value=Decimal("0.01"),
        widget=forms.NumberInput(attrs={"step": "0.01", "min": "0.01"}),
    )

    class Meta:
        model = PersonalExpense
        fields = ["amount", "spent_on", "category", "note"]
        widgets = {
            "spent_on": forms.DateInput(attrs={"type": "date"}),
            "category": forms.TextInput(attrs={"placeholder": "e.g. Food"}),
            "note": forms.TextInput(attrs={"placeholder": "Optional details"}),
        }
