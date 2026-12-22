from django.db.models import Q
from rest_framework import serializers
from accounts_wallet.models import Account
from transactions.models import Category, Income, Expense, RecurringTransaction
from budgets.models import Budget
from goals.models import FinancialGoal, GoalContribution
from notifications.models import Notification


def _request_user(serializer):
    request = serializer.context.get('request')
    user = getattr(request, 'user', None)
    return user if user is not None and user.is_authenticated else None


class UserScopedFieldsMixin:
    """Limit related-object choices to records the requesting user may use.

    Without this, a client could submit the primary key of another user's
    private category, wallet or goal and link it to their own records (and
    read its name back through fields such as category_name).
    """

    def get_fields(self):
        fields = super().get_fields()
        user = _request_user(self)
        if 'category' in fields and hasattr(fields['category'], 'queryset'):
            fields['category'].queryset = (
                Category.objects.filter(Q(user=user) | Q(is_default=True))
                if user else Category.objects.none()
            )
        if 'account' in fields and hasattr(fields['account'], 'queryset'):
            fields['account'].queryset = (
                Account.objects.filter(user=user, is_active=True)
                if user else Account.objects.none()
            )
        if 'goal' in fields and hasattr(fields['goal'], 'queryset'):
            fields['goal'].queryset = (
                FinancialGoal.objects.filter(user=user)
                if user else FinancialGoal.objects.none()
            )
        return fields


class CategorySerializer(serializers.ModelSerializer):
    class Meta:
        model = Category
        fields = ['id', 'name', 'category_type', 'icon', 'color', 'is_default']
        read_only_fields = ['id', 'is_default']


class IncomeSerializer(UserScopedFieldsMixin, serializers.ModelSerializer):
    category_name = serializers.CharField(source='category.name', read_only=True, default='')
    payment_method_display = serializers.CharField(source='get_payment_method_display', read_only=True)

    class Meta:
        model = Income
        fields = ['id', 'amount', 'source', 'category', 'category_name', 'account', 'date',
                  'payment_method', 'payment_method_display', 'description', 'notes',
                  'created_at', 'updated_at']
        read_only_fields = ['id', 'created_at', 'updated_at']

    def validate_amount(self, value):
        if value <= 0:
            raise serializers.ValidationError('Amount must be greater than zero.')
        return value


class ExpenseSerializer(UserScopedFieldsMixin, serializers.ModelSerializer):
    category_name = serializers.CharField(source='category.name', read_only=True, default='')
    payment_method_display = serializers.CharField(source='get_payment_method_display', read_only=True)

    class Meta:
        model = Expense
        fields = ['id', 'amount', 'description', 'category', 'category_name', 'account', 'date',
                  'time', 'payment_method', 'payment_method_display', 'notes',
                  'created_at', 'updated_at']
        read_only_fields = ['id', 'created_at', 'updated_at']

    def validate_amount(self, value):
        if value <= 0:
            raise serializers.ValidationError('Amount must be greater than zero.')
        return value


class RecurringTransactionSerializer(UserScopedFieldsMixin, serializers.ModelSerializer):
    category_name = serializers.CharField(source='category.name', read_only=True, default='')

    class Meta:
        model = RecurringTransaction
        fields = ['id', 'title', 'amount', 'transaction_type', 'category', 'category_name',
                  'payment_method', 'frequency', 'start_date', 'next_due_date',
                  'end_date', 'active', 'notes', 'created_at']
        read_only_fields = ['id', 'created_at']


class BudgetSerializer(UserScopedFieldsMixin, serializers.ModelSerializer):
    category_name = serializers.CharField(source='category.name', read_only=True)
    spent_amount = serializers.DecimalField(max_digits=15, decimal_places=2, read_only=True)
    remaining_amount = serializers.DecimalField(max_digits=15, decimal_places=2, read_only=True)
    percentage_used = serializers.IntegerField(read_only=True)
    is_warning = serializers.BooleanField(read_only=True)
    is_exceeded = serializers.BooleanField(read_only=True)

    class Meta:
        model = Budget
        fields = ['id', 'category', 'category_name', 'amount', 'period',
                  'start_date', 'end_date', 'notes', 'spent_amount',
                  'remaining_amount', 'percentage_used', 'is_warning', 'is_exceeded',
                  'created_at']
        read_only_fields = ['id', 'created_at']


class GoalContributionSerializer(UserScopedFieldsMixin, serializers.ModelSerializer):
    class Meta:
        model = GoalContribution
        fields = ['id', 'goal', 'amount', 'date', 'notes', 'created_at']
        read_only_fields = ['id', 'created_at']

    def validate_amount(self, value):
        if value <= 0:
            raise serializers.ValidationError('Contribution must be greater than zero.')
        return value


class FinancialGoalSerializer(serializers.ModelSerializer):
    remaining_amount = serializers.DecimalField(max_digits=15, decimal_places=2, read_only=True)
    percentage_completed = serializers.IntegerField(read_only=True)
    days_remaining = serializers.IntegerField(read_only=True)

    class Meta:
        model = FinancialGoal
        fields = ['id', 'name', 'description', 'target_amount', 'current_amount',
                  'target_date', 'category', 'is_completed', 'remaining_amount',
                  'percentage_completed', 'days_remaining', 'created_at', 'updated_at']
        read_only_fields = ['id', 'current_amount', 'is_completed', 'created_at', 'updated_at']


class NotificationSerializer(serializers.ModelSerializer):
    class Meta:
        model = Notification
        fields = ['id', 'notification_type', 'title', 'message', 'is_read', 'created_at']
        read_only_fields = ['id', 'created_at']
