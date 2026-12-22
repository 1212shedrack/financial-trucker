"""Render every page for a signed-in user with realistic data.

Catches broken templates, bad URL names and server errors on every screen.
"""
from datetime import date, timedelta
from decimal import Decimal

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.urls import reverse

from accounts_wallet.models import Account, Transfer
from budgets.models import Budget
from debts.models import Debt, DebtRepayment
from goals.models import FinancialGoal, GoalContribution
from notifications.models import Notification
from transactions.models import Category, Expense, Income, RecurringTransaction


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class AllPagesRenderTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user('smoke', 'smoke@example.com', 'pass-12345')
        today = date.today()
        food = Category.objects.create(user=cls.user, name='Food & <b>Drinks</b>', category_type='expense')
        salary = Category.objects.create(user=cls.user, name='Salary', category_type='income')
        cash = Account.objects.create(user=cls.user, name='Cash', account_type='cash', opening_balance=Decimal('50000'))
        bank = Account.objects.create(user=cls.user, name='NBC', account_type='bank', opening_balance=Decimal('900000'))
        Account.objects.create(user=cls.user, name='Old wallet', account_type='other', is_active=False)
        cls.income = Income.objects.create(user=cls.user, amount=Decimal('1200000'), source='Employer </script>',
                                           category=salary, account=bank, date=today)
        cls.expense = Expense.objects.create(user=cls.user, amount=Decimal('45000'), description='Groceries',
                                             category=food, account=cash, date=today)
        Transfer.objects.create(user=cls.user, from_account=bank, to_account=cash, amount=Decimal('10000'), date=today)
        cls.budget = Budget.objects.create(user=cls.user, category=food, amount=Decimal('40000'),
                                           period='monthly', start_date=today.replace(day=1))
        cls.goal = FinancialGoal.objects.create(user=cls.user, name='Emergency fund',
                                                target_amount=Decimal('1000000'), target_date=today + timedelta(days=200))
        GoalContribution.objects.create(goal=cls.goal, amount=Decimal('100000'), date=today)
        cls.debt = Debt.objects.create(user=cls.user, name='SACCO loan', principal_amount=Decimal('500000'),
                                       start_date=today - timedelta(days=30), due_date=today + timedelta(days=60))
        DebtRepayment.objects.create(debt=cls.debt, amount=Decimal('50000'), date=today)
        cls.recurring = RecurringTransaction.objects.create(
            user=cls.user, title='Rent', amount=Decimal('300000'), transaction_type='expense',
            frequency='monthly', start_date=today, next_due_date=today + timedelta(days=2))
        cls.category = food
        cls.account = cash
        Notification.objects.create(user=cls.user, title='Hello', message='World')

    def setUp(self):
        self.client.force_login(self.user)

    def test_every_page_returns_200(self):
        pages = [
            reverse('dashboard'), reverse('profile'), reverse('change_password'),
            reverse('account_list'), reverse('account_create'), reverse('account_edit', args=[self.account.pk]),
            reverse('transfer_list'), reverse('transfer_create'),
            reverse('transaction_list'), reverse('income_list'), reverse('income_create'),
            reverse('income_detail', args=[self.income.pk]), reverse('income_edit', args=[self.income.pk]),
            reverse('income_delete', args=[self.income.pk]),
            reverse('expense_list'), reverse('expense_create'),
            reverse('expense_detail', args=[self.expense.pk]), reverse('expense_edit', args=[self.expense.pk]),
            reverse('expense_delete', args=[self.expense.pk]),
            reverse('category_list'), reverse('category_create'), reverse('category_edit', args=[self.category.pk]),
            reverse('recurring_list'), reverse('recurring_create'), reverse('recurring_edit', args=[self.recurring.pk]),
            reverse('budget_list'), reverse('budget_create'), reverse('budget_detail', args=[self.budget.pk]),
            reverse('budget_edit', args=[self.budget.pk]),
            reverse('goal_list'), reverse('goal_create'), reverse('goal_detail', args=[self.goal.pk]),
            reverse('goal_edit', args=[self.goal.pk]),
            reverse('debt_list'), reverse('debt_create'), reverse('debt_detail', args=[self.debt.pk]),
            reverse('debt_edit', args=[self.debt.pk]),
            reverse('analytics_dashboard'), reverse('net_worth'), reverse('health_score'),
            reverse('financial_calendar'), reverse('notification_list'),
            reverse('reports_dashboard'), reverse('reports_import'), reverse('backup_restore'),
        ]
        for url in pages:
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 200)

    def test_dashboard_period_filters_render(self):
        for params in ({'period': 'today'}, {'period': 'week'}, {'period': 'year'},
                       {'period': 'custom', 'start_date': '2026-01-01', 'end_date': '2026-12-31'},
                       {'type': 'income'}, {'type': 'expense'}, {'period': 'custom', 'start_date': 'bad'}):
            with self.subTest(params=params):
                self.assertEqual(self.client.get(reverse('dashboard'), params).status_code, 200)

    def test_exports_download(self):
        for name in ('export_csv', 'export_excel', 'export_pdf', 'backup_export'):
            with self.subTest(name=name):
                response = self.client.get(reverse(name))
                self.assertEqual(response.status_code, 200)
                self.assertIn('attachment', response['Content-Disposition'])

    def test_user_text_is_escaped_in_analytics_scripts(self):
        response = self.client.get(reverse('analytics_dashboard'))
        self.assertNotContains(response, 'Employer </script>')
        self.assertNotContains(response, '<b>Drinks</b>')

    def test_wallet_field_is_offered_on_transaction_forms(self):
        response = self.client.get(reverse('expense_create'))
        self.assertContains(response, 'name="account"')
        self.assertContains(response, 'NBC')
        self.assertNotContains(response, 'Old wallet')

    def test_public_pages_render_for_visitors(self):
        self.client.logout()
        for url in (reverse('landing'), reverse('login'), reverse('register'), reverse('password_reset')):
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 200)
        self.assertEqual(self.client.get(reverse('dashboard')).status_code, 302)
