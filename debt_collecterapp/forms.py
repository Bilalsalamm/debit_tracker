from decimal import Decimal
import re

from django import forms
from django.db.models import Q

from .models import Debit, Member, PersonalExpense


class InternationalMobileNumberField(forms.CharField):
    def __init__(self, **kwargs):
        kwargs.setdefault("required", False)
        kwargs.setdefault("max_length", 32)
        kwargs.setdefault(
            "widget",
            forms.TextInput(
                attrs={
                    "type": "tel",
                    "placeholder": "10-digit mobile or +country code",
                }
            ),
        )
        super().__init__(**kwargs)

    def to_python(self, value):
        value = super().to_python(value)
        if not value:
            return ""

        number = re.sub(r"[\s()-]", "", value)
        if number.isdigit() and len(number) == 10:
            number = f"+91{number}"
        elif number.isdigit() and len(number) == 12 and number.startswith("91"):
            number = f"+{number}"
        elif number.isdigit() and len(number) == 11 and number.startswith("0"):
            number = f"+91{number[1:]}"

        if not re.fullmatch(r"\+[1-9]\d{7,14}", number):
            raise forms.ValidationError(
                "Enter a valid mobile number, such as 9876543210 or +919876543210."
            )
        return number


class MemberPhoneForm(forms.Form):
    phone_number = InternationalMobileNumberField()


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
