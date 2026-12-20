"""Regression tests for the December 2026 system audit fixes.

Each test class maps to an item in docs/system_audit_report.md.
"""
import io
import json
import shutil
import tempfile
from datetime import date, timedelta
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from accounts_wallet.models import Account, Transfer
from budgets.models import Budget
from core.models import AuditLog
from goals.models import FinancialGoal, GoalContribution
from notifications.models import Notification
from transactions.models import Category, Expense, Income

FAST_HASHER = ['django.contrib.auth.hashers.MD5PasswordHasher']
LOCAL_STORAGES = {
    'default': {'BACKEND': 'django.core.files.storage.FileSystemStorage'},
    'staticfiles': {'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage'},
}


def make_png_bytes():
    from PIL import Image
    buffer = io.BytesIO()
    Image.new('RGB', (4, 4), color=(25, 135, 84)).save(buffer, format='PNG')
    return buffer.getvalue()


@override_settings(PASSWORD_HASHERS=FAST_HASHER)
class BaseTwoUserTestCase(TestCase):
    def setUp(self):
        self.alice = User.objects.create_user('alice', 'alice@example.com', 'pass-12345')
        self.bob = User.objects.create_user('bob', 'bob@example.com', 'pass-12345')
        self.client.force_login(self.alice)


class WalletDuplicateNameTests(BaseTwoUserTestCase):
    """IntegrityError at /wallets/add/ (duplicate key on user_id, name)."""

    def post_account(self, name, **extra):
        data = {'name': name, 'account_type': 'bank', 'account_number': '',
                'opening_balance': '1000', 'color': '#198754', 'notes': ''}
        data.update(extra)
        return self.client.post(reverse('account_create'), data)

    def test_duplicate_name_same_user_shows_validation_error(self):
        Account.objects.create(user=self.alice, name='nbm', account_type='bank')
        response = self.post_account('nbm')
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'already have an account named')
        self.assertEqual(Account.objects.filter(user=self.alice, name__iexact='nbm').count(), 1)

    def test_duplicate_name_is_case_insensitive(self):
        Account.objects.create(user=self.alice, name='nbm', account_type='bank')
        response = self.post_account('  NBM ')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(Account.objects.filter(user=self.alice).count(), 1)

    def test_duplicate_of_inactive_account_explains_reactivation(self):
        Account.objects.create(user=self.alice, name='nbm', account_type='bank', is_active=False)
        response = self.post_account('nbm')
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'inactive account named')

    def test_different_users_can_use_the_same_name(self):
        Account.objects.create(user=self.bob, name='nbm', account_type='bank')
        response = self.post_account('nbm')
        self.assertRedirects(response, reverse('account_list'))
        self.assertTrue(Account.objects.filter(user=self.alice, name='nbm').exists())
        self.assertTrue(Account.objects.filter(user=self.bob, name='nbm').exists())

    def test_rename_to_existing_name_is_rejected(self):
        Account.objects.create(user=self.alice, name='nbm', account_type='bank')
        other = Account.objects.create(user=self.alice, name='crdb', account_type='bank')
        response = self.client.post(reverse('account_edit', args=[other.pk]), {
            'name': 'NBM', 'account_type': 'bank', 'account_number': '',
            'opening_balance': '0', 'color': '#198754', 'notes': '',
        })
        self.assertEqual(response.status_code, 200)
        other.refresh_from_db()
        self.assertEqual(other.name, 'crdb')

    def test_editing_an_account_keeping_its_name_is_allowed(self):
        account = Account.objects.create(user=self.alice, name='nbm', account_type='bank')
        response = self.client.post(reverse('account_edit', args=[account.pk]), {
            'name': 'nbm', 'account_type': 'savings', 'account_number': '1234',
            'opening_balance': '0', 'color': '#198754', 'notes': 'updated',
        })
        self.assertRedirects(response, reverse('account_list'))
        account.refresh_from_db()
        self.assertEqual(account.account_type, 'savings')

    def test_legacy_case_variant_duplicates_can_still_be_edited(self):
        first = Account.objects.create(user=self.alice, name='Tigo', account_type='tigo')
        Account.objects.create(user=self.alice, name='tigo', account_type='tigo')
        response = self.client.post(reverse('account_edit', args=[first.pk]), {
            'name': 'Tigo', 'account_type': 'tigo', 'account_number': '',
            'opening_balance': '10', 'color': '#198754', 'notes': 'kept',
        })
        self.assertRedirects(response, reverse('account_list'))
        first.refresh_from_db()
        self.assertEqual(first.notes, 'kept')

    def test_concurrent_duplicate_caught_by_database_is_friendly(self):
        """Simulate the race where two requests both pass form validation."""
        Account.objects.create(user=self.alice, name='nbm', account_type='bank')
        with patch('accounts_wallet.forms.AccountForm.clean_name', lambda form: form.cleaned_data['name']):
            response = self.post_account('nbm')
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'already have an account with this name')
        self.assertEqual(Account.objects.filter(user=self.alice).count(), 1)


class UserIsolationTests(BaseTwoUserTestCase):
    def setUp(self):
        super().setUp()
        self.bob_account = Account.objects.create(user=self.bob, name='Bob Bank', account_type='bank',
                                                  opening_balance=Decimal('5000'))
        self.bob_income = Income.objects.create(user=self.bob, amount=Decimal('100'), source='Bob salary',
                                                date=date.today())

    def test_cannot_open_or_modify_another_users_wallet_by_id(self):
        for name in ('account_edit',):
            self.assertEqual(self.client.get(reverse(name, args=[self.bob_account.pk])).status_code, 404)
        for name in ('account_edit', 'account_delete', 'account_activate'):
            self.assertEqual(self.client.post(reverse(name, args=[self.bob_account.pk]), {}).status_code, 404)
        self.bob_account.refresh_from_db()
        self.assertTrue(self.bob_account.is_active)
        self.assertEqual(self.bob_account.name, 'Bob Bank')

    def test_wallet_list_and_dashboard_only_show_own_records(self):
        Account.objects.create(user=self.alice, name='Alice Cash', account_type='cash')
        response = self.client.get(reverse('account_list'))
        self.assertContains(response, 'Alice Cash')
        self.assertNotContains(response, 'Bob Bank')
        response = self.client.get(reverse('dashboard'))
        self.assertNotContains(response, 'Bob salary')

    def test_cannot_record_income_into_another_users_wallet(self):
        response = self.client.post(reverse('income_create'), {
            'amount': '500', 'source': 'Test', 'account': self.bob_account.pk,
            'date': date.today().isoformat(), 'payment_method': 'cash',
        })
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Income.objects.filter(user=self.alice).exists())

    def test_cannot_transfer_from_another_users_wallet(self):
        mine = Account.objects.create(user=self.alice, name='Mine', account_type='cash',
                                      opening_balance=Decimal('100'))
        response = self.client.post(reverse('transfer_create'), {
            'from_account': self.bob_account.pk, 'to_account': mine.pk,
            'amount': '50', 'date': date.today().isoformat(), 'notes': '',
        })
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Transfer.objects.exists())

    def test_api_rejects_another_users_private_category(self):
        bob_category = Category.objects.create(user=self.bob, name='Bob Secret', category_type='both')
        response = self.client.post('/api/income/', {
            'amount': '100', 'source': 'x', 'category': bob_category.pk,
            'date': date.today().isoformat(), 'payment_method': 'cash',
        }, content_type='application/json')
        self.assertEqual(response.status_code, 400)
        self.assertIn('category', response.json())

    def test_api_lists_only_own_income(self):
        Income.objects.create(user=self.alice, amount=Decimal('10'), source='Alice gig', date=date.today())
        data = self.client.get('/api/income/').json()
        sources = [row['source'] for row in data['results']]
        self.assertEqual(sources, ['Alice gig'])


class WalletBalanceTests(BaseTwoUserTestCase):
    def test_income_and_expense_linked_to_wallet_update_balance(self):
        wallet = Account.objects.create(user=self.alice, name='M-Pesa', account_type='mpesa',
                                        opening_balance=Decimal('1000.00'))
        self.client.post(reverse('income_create'), {
            'amount': '250.50', 'source': 'Client', 'account': wallet.pk,
            'date': date.today().isoformat(), 'payment_method': 'mpesa',
        })
        self.client.post(reverse('expense_create'), {
            'amount': '100.25', 'description': 'Lunch', 'account': wallet.pk,
            'date': date.today().isoformat(), 'payment_method': 'mpesa',
        })
        self.assertEqual(Account.objects.get(pk=wallet.pk).current_balance, Decimal('1150.25'))
        annotated = Account.objects.filter(pk=wallet.pk).with_current_balance().get()
        self.assertEqual(annotated.current_balance, Decimal('1150.25'))

    def test_inactive_wallet_excluded_from_totals_but_history_kept(self):
        active = Account.objects.create(user=self.alice, name='A', opening_balance=Decimal('100'))
        inactive = Account.objects.create(user=self.alice, name='B', opening_balance=Decimal('900'))
        Expense.objects.create(user=self.alice, amount=Decimal('50'), description='x',
                               date=date.today(), account=inactive)
        self.client.post(reverse('account_delete', args=[inactive.pk]))
        response = self.client.get(reverse('account_list'))
        self.assertEqual(response.context['total_balance'], Decimal('100'))
        self.assertTrue(Expense.objects.filter(account=inactive).exists())

        from analytics.services import FinancialAnalyticsService
        net = FinancialAnalyticsService(self.alice).get_net_worth()
        self.assertEqual(net['liquid_assets'], 100.0)

    def test_inactive_wallet_not_offered_for_new_transactions(self):
        Account.objects.create(user=self.alice, name='Closed', is_active=False)
        response = self.client.get(reverse('expense_create'))
        self.assertNotContains(response, '>Closed<')


class FilterInputHardeningTests(BaseTwoUserTestCase):
    def test_malformed_filters_do_not_cause_server_errors(self):
        bad = {'category': 'abc', 'date_from': '2026-13-45', 'date_to': 'yesterday',
               'amount_min': 'lots', 'amount_max': 'NaN', 'sort': 'DROP'}
        for name in ('income_list', 'expense_list', 'transaction_list'):
            self.assertEqual(self.client.get(reverse(name), bad).status_code, 200, name)

    def test_api_rejects_bad_dates_with_400(self):
        self.assertEqual(self.client.get('/api/income/?date_from=not-a-date').status_code, 400)

    def test_trends_api_handles_bad_months(self):
        self.assertEqual(self.client.get('/analytics/api/trends/?months=abc').status_code, 200)

    def test_analytics_api_returns_401_json_when_logged_out(self):
        self.client.logout()
        response = self.client.get('/analytics/api/summary/')
        self.assertEqual(response.status_code, 401)


@override_settings(STORAGES=LOCAL_STORAGES)
class ProfilePhotoTests(BaseTwoUserTestCase):
    def setUp(self):
        super().setUp()
        self.media_root = tempfile.mkdtemp()
        self.media_override = override_settings(MEDIA_ROOT=self.media_root)
        self.media_override.enable()

    def tearDown(self):
        self.media_override.disable()
        shutil.rmtree(self.media_root, ignore_errors=True)
        super().tearDown()

    def profile_data(self, **extra):
        data = {'full_name': 'Alice Doe', 'phone_number': '+255700000000',
                'preferred_currency': 'TZS', 'timezone': 'Africa/Dar_es_Salaam',
                'monthly_income_target': '0', 'monthly_savings_target': '0'}
        data.update(extra)
        return data

    def test_valid_photo_is_saved_with_safe_random_name(self):
        photo = SimpleUploadedFile('../../my holiday.png', make_png_bytes(), content_type='image/png')
        response = self.client.post(reverse('profile'), self.profile_data(profile_photo=photo))
        self.assertRedirects(response, reverse('profile'))
        self.alice.profile.refresh_from_db()
        name = self.alice.profile.profile_photo.name
        self.assertTrue(name.startswith(f'profile_photos/{self.alice.pk}/'), name)
        self.assertTrue(name.endswith('.png'))
        self.assertNotIn('holiday', name)
        self.assertTrue(self.alice.profile.profile_photo.storage.exists(name))

    def test_non_image_disguised_as_png_is_rejected_with_visible_error(self):
        fake = SimpleUploadedFile('evil.png', b'#!/bin/sh\necho hacked', content_type='image/png')
        response = self.client.post(reverse('profile'), self.profile_data(profile_photo=fake))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'invalid-feedback')
        self.alice.profile.refresh_from_db()
        self.assertFalse(self.alice.profile.profile_photo)

    def test_oversized_photo_is_rejected(self):
        big = SimpleUploadedFile('big.png', make_png_bytes(), content_type='image/png')
        with override_settings(MAX_UPLOAD_SIZE=10):
            response = self.client.post(reverse('profile'), self.profile_data(profile_photo=big))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '5MB')

    @override_settings(STORAGES={
        'default': {'BACKEND': 'core.storage.UnconfiguredStorage'},
        'staticfiles': {'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage'},
    })
    def test_missing_storage_keeps_other_profile_changes(self):
        photo = SimpleUploadedFile('me.png', make_png_bytes(), content_type='image/png')
        response = self.client.post(reverse('profile'), self.profile_data(profile_photo=photo), follow=True)
        self.assertContains(response, 'photo could not be uploaded')
        self.alice.profile.refresh_from_db()
        self.assertEqual(self.alice.profile.full_name, 'Alice Doe')
        self.assertFalse(self.alice.profile.profile_photo)


@override_settings(STORAGES={
    'default': {'BACKEND': 'core.storage.UnconfiguredStorage'},
    'staticfiles': {'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage'},
})
class ReceiptStorageUnavailableTests(BaseTwoUserTestCase):
    def test_expense_with_receipt_shows_storage_message_not_500(self):
        receipt = SimpleUploadedFile('r.png', make_png_bytes(), content_type='image/png')
        response = self.client.post(reverse('expense_create'), {
            'amount': '100', 'description': 'Taxi', 'date': date.today().isoformat(),
            'payment_method': 'cash', 'receipt': receipt,
        })
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'storage is not')
        self.assertFalse(Expense.objects.exists())


class AuthSecurityTests(BaseTwoUserTestCase):
    def setUp(self):
        super().setUp()
        self.client.logout()

    def test_login_ignores_external_next_url(self):
        response = self.client.post(reverse('login') + '?next=https://evil.example.com/',
                                    {'username': 'alice', 'password': 'pass-12345'})
        self.assertRedirects(response, reverse('dashboard'), fetch_redirect_response=False)

    def test_login_follows_local_next_url(self):
        response = self.client.post(reverse('login') + '?next=/budgets/',
                                    {'username': 'alice', 'password': 'pass-12345'})
        self.assertRedirects(response, '/budgets/', fetch_redirect_response=False)

    def test_language_switch_ignores_external_referer(self):
        response = self.client.get(reverse('switch_language') + '?lang=sw',
                                   HTTP_REFERER='https://evil.example.com/')
        self.assertEqual(response.status_code, 302)
        self.assertFalse(response['Location'].startswith('http'))

    def test_spoofed_forwarded_for_header_does_not_break_login(self):
        response = self.client.post(reverse('login'), {'username': 'alice', 'password': 'pass-12345'},
                                    HTTP_X_FORWARDED_FOR='not-an-ip, 1.2.3.4')
        self.assertEqual(response.status_code, 302)
        self.assertTrue(AuditLog.objects.filter(user=self.alice, action='LOGIN').exists())

    def test_error_messages_render_with_bootstrap_danger_style(self):
        self.client.force_login(self.alice)
        response = self.client.post(reverse('reports_import'), {}, follow=True)
        self.assertContains(response, 'alert-danger')

    def test_multiple_registrations_get_distinct_ids(self):
        for name in ('carol', 'dave'):
            self.client.post(reverse('register'), {
                'username': name, 'email': f'{name}@example.com', 'full_name': name.title(),
                'password1': 'Str0ng-pass-123', 'password2': 'Str0ng-pass-123',
            })
        ids = list(User.objects.filter(username__in=['carol', 'dave']).values_list('pk', flat=True))
        self.assertEqual(len(set(ids)), 2)
        for user in User.objects.filter(username__in=['carol', 'dave']):
            self.assertEqual(user.profile.user_id, user.pk)


class BudgetThresholdTests(BaseTwoUserTestCase):
    def make_budget(self, spent):
        category = Category.objects.create(user=self.alice, name='Food', category_type='expense')
        budget = Budget.objects.create(user=self.alice, category=category, amount=Decimal('1000'),
                                       period='monthly', start_date=date.today().replace(day=1))
        if spent:
            Expense.objects.create(user=self.alice, amount=Decimal(spent), description='x',
                                   category=category, date=date.today())
        return budget

    def test_below_80_percent_is_ok(self):
        budget = self.make_budget('799.99')
        self.assertFalse(budget.is_warning)
        self.assertEqual(budget.status_class, 'success')

    def test_80_percent_triggers_warning(self):
        budget = self.make_budget('800')
        self.assertTrue(budget.is_warning)
        self.assertEqual(budget.status_class, 'warning')

    def test_exactly_100_percent_is_warning_not_ok(self):
        budget = self.make_budget('1000')
        self.assertTrue(budget.is_warning)
        self.assertFalse(budget.is_exceeded)
        self.assertEqual(budget.status_class, 'warning')

    def test_above_100_percent_is_exceeded(self):
        budget = self.make_budget('1350')
        self.assertTrue(budget.is_exceeded)
        self.assertEqual(budget.status_class, 'danger')
        self.assertEqual(budget.percentage_used, 100)
        self.assertEqual(budget.actual_percentage_used, 135)


class NotificationDedupeTests(BaseTwoUserTestCase):
    def test_budget_exceeded_alert_repeats_in_a_new_month(self):
        from notifications.services import send_budget_alerts
        category = Category.objects.create(user=self.alice, name='Food', category_type='expense')
        Budget.objects.create(user=self.alice, category=category, amount=Decimal('100'),
                              period='monthly', start_date=date.today().replace(day=1))
        Expense.objects.create(user=self.alice, amount=Decimal('150'), description='x',
                               category=category, date=date.today())
        old = Notification.objects.create(user=self.alice, notification_type='budget_exceeded',
                                          title='Budget Exceeded: Food', message='old')
        Notification.objects.filter(pk=old.pk).update(created_at=timezone.now() - timedelta(days=40))
        send_budget_alerts(self.alice)
        self.assertEqual(Notification.objects.filter(notification_type='budget_exceeded').count(), 2)
        send_budget_alerts(self.alice)  # same month again: no duplicate
        self.assertEqual(Notification.objects.filter(notification_type='budget_exceeded').count(), 2)

    def test_goal_milestone_not_suppressed_by_amount_digits(self):
        from notifications.services import check_goal_milestones
        goal = FinancialGoal.objects.create(user=self.alice, name='Car', target_amount=Decimal('1000000'),
                                            current_amount=Decimal('260000'))
        Notification.objects.create(user=self.alice, notification_type='goal_milestone',
                                    title='Goal Milestone: Car', message='Saved TSh 250,000 so far')
        check_goal_milestones(self.alice)
        self.assertTrue(Notification.objects.filter(message__contains='reached 25% of your').exists())
        self.assertIsNotNone(goal)


class GoalContributionApiTests(BaseTwoUserTestCase):
    def test_updating_and_deleting_contribution_adjusts_goal(self):
        goal = FinancialGoal.objects.create(user=self.alice, name='Fund', target_amount=Decimal('1000'))
        created = self.client.post('/api/goal-contributions/', {
            'goal': goal.pk, 'amount': '100', 'date': date.today().isoformat(),
        }, content_type='application/json')
        self.assertEqual(created.status_code, 201, created.content)
        contribution_id = created.json()['id']
        goal.refresh_from_db()
        self.assertEqual(goal.current_amount, Decimal('100'))

        self.client.patch(f'/api/goal-contributions/{contribution_id}/', {'amount': '250'},
                          content_type='application/json')
        goal.refresh_from_db()
        self.assertEqual(goal.current_amount, Decimal('250'))

        self.client.delete(f'/api/goal-contributions/{contribution_id}/')
        goal.refresh_from_db()
        self.assertEqual(goal.current_amount, Decimal('0'))

    def test_cannot_contribute_to_another_users_goal(self):
        bob_goal = FinancialGoal.objects.create(user=self.bob, name='Bob', target_amount=Decimal('10'))
        response = self.client.post('/api/goal-contributions/', {
            'goal': bob_goal.pk, 'amount': '5', 'date': date.today().isoformat(),
        }, content_type='application/json')
        self.assertEqual(response.status_code, 400)
        self.assertFalse(GoalContribution.objects.exists())

    def test_contribute_action_rejects_bad_date(self):
        goal = FinancialGoal.objects.create(user=self.alice, name='Fund', target_amount=Decimal('1000'))
        response = self.client.post(f'/api/goals/{goal.pk}/contribute/', {'amount': '10', 'date': 'soon'},
                                    content_type='application/json')
        self.assertEqual(response.status_code, 400)


class ImportAndBackupTests(BaseTwoUserTestCase):
    def test_bad_row_does_not_abort_whole_import(self):
        from reports.services import ReportService
        rows = [
            {'date': '2026-01-01', 'description': 'A', 'amount': '10', 'type': 'income',
             'category': '', 'payment_method': 'cash', 'notes': ''},
            {'date': '2026-01-02', 'description': 'B', 'amount': 'not-a-number', 'type': 'expense',
             'category': '', 'payment_method': 'cash', 'notes': ''},
            {'date': '2026-01-03', 'description': 'C', 'amount': '30', 'type': 'expense',
             'category': '', 'payment_method': 'cash', 'notes': ''},
        ]
        result = ReportService(self.alice).import_transactions(rows)
        self.assertEqual((result['imported'], result['skipped']), (2, 1))

    def test_csv_validation_flags_overlong_description(self):
        from reports.services import ReportService
        csv_text = 'date,description,amount,type\n2026-01-01,' + ('x' * 400) + ',10,expense\n'
        result = ReportService(self.alice).validate_import_csv(io.BytesIO(csv_text.encode()))
        self.assertEqual(len(result['valid_rows']), 0)
        self.assertEqual(len(result['invalid_rows']), 1)

    def test_backup_round_trip_keeps_category_and_wallet(self):
        category = Category.objects.create(user=self.alice, name='Rent', category_type='expense')
        wallet = Account.objects.create(user=self.alice, name='CRDB', account_type='bank')
        Expense.objects.create(user=self.alice, amount=Decimal('300'), description='March rent',
                               category=category, account=wallet, date=date(2026, 3, 1))
        Budget.objects.create(user=self.alice, category=category, amount=Decimal('500'),
                              period='monthly', start_date=date(2026, 3, 1))
        backup = self.client.get(reverse('backup_export')).content

        self.client.force_login(self.bob)
        upload = SimpleUploadedFile('backup.json', backup, content_type='application/json')
        response = self.client.post(reverse('backup_restore'), {'backup_file': upload})
        self.assertEqual(response.status_code, 302)
        restored = Expense.objects.get(user=self.bob, description='March rent')
        self.assertEqual(restored.category.name, 'Rent')
        self.assertEqual(restored.category.user, self.bob)
        self.assertEqual(restored.account.name, 'CRDB')
        self.assertEqual(restored.account.user, self.bob)
        self.assertTrue(Budget.objects.filter(user=self.bob, category__name='Rent').exists())
        # Alice's data untouched
        self.assertEqual(Expense.objects.filter(user=self.alice).count(), 1)

    def test_invalid_backup_file_shows_friendly_error(self):
        upload = SimpleUploadedFile('backup.json', b'{not json', content_type='application/json')
        response = self.client.post(reverse('backup_restore'), {'backup_file': upload})
        self.assertContains(response, 'not a valid PFAMS backup')


@override_settings(PASSWORD_HASHERS=FAST_HASHER)
class LandingPageTests(TestCase):
    def test_landing_page_renders_features_and_working_links(self):
        response = self.client.get(reverse('landing'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Wallets and accounts')
        self.assertContains(response, f'href="{reverse("register")}"')
        self.assertContains(response, f'href="{reverse("login")}"')
        for path in (reverse('register'), reverse('login')):
            self.assertEqual(self.client.get(path).status_code, 200)


class StorageDiagnosticsTests(TestCase):
    def test_check_storage_command_names_missing_variables_without_values(self):
        from django.core.management import call_command
        out = io.StringIO()
        with override_settings(
            STORAGES={'default': {'BACKEND': 'core.storage.UnconfiguredStorage'},
                      'staticfiles': {'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage'}},
            USE_SUPABASE_STORAGE=True,
            SUPABASE_STORAGE_MISSING_SETTINGS=['SUPABASE_S3_REGION'],
        ):
            call_command('check_storage', stdout=out)
        self.assertIn('SUPABASE_S3_REGION', out.getvalue())
        self.assertIn('PROBLEM', out.getvalue())
