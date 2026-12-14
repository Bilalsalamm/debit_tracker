from django.db import models
from django.utils import timezone


class Member(models.Model):
    name = models.CharField(max_length=50, unique=True)
    phone_number = models.CharField(max_length=16, blank=True)
    is_active = models.BooleanField(default=True)

    def __str__(self):
        return self.name


class Account(models.Model):
    balance = models.DecimalField(max_digits=12, decimal_places=2, default=0)

    def __str__(self):
        return f"Balance: {self.balance}"


class Debit(models.Model):
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    is_settled = models.BooleanField(default=False)
    member = models.ForeignKey(
        Member,
        on_delete=models.PROTECT,
        related_name="debits",
    )
    category = models.CharField(max_length=50, default="General", blank=True)
    note = models.CharField(max_length=200, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.member} - {self.amount}"


class PersonalExpense(models.Model):
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    spent_on = models.DateField(default=timezone.localdate)
    category = models.CharField(max_length=50, blank=True)
    note = models.CharField(max_length=200, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-spent_on", "-pk"]

    def __str__(self):
        return f"{self.category or 'Personal expense'} - {self.amount}"