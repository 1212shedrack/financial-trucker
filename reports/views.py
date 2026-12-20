import json
from datetime import date

from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.http import HttpResponse
from django.shortcuts import render, redirect
from django.utils import timezone
from django.views import View

from core.views import log_action
from .services import ReportService


class ReportsDashboardView(LoginRequiredMixin, View):
    template_name = 'reports/dashboard.html'

    def get(self, request):
        today = timezone.now().date()
        return render(request, self.template_name, {
            'today': today,
            'this_month_start': today.replace(day=1),
        })


class ExportCSVView(LoginRequiredMixin, View):
    def get(self, request):
        date_from = request.GET.get('date_from')
        date_to = request.GET.get('date_to')
        report_type = request.GET.get('type', 'all')
        try:
            df = date.fromisoformat(date_from) if date_from else None
            dt = date.fromisoformat(date_to) if date_to else None
        except ValueError:
            df = dt = None

        service = ReportService(request.user, df, dt)
        csv_bytes = service.generate_csv(report_type)
        log_action(request.user, 'EXPORT', f'Exported CSV report ({report_type})', request)
        response = HttpResponse(csv_bytes, content_type='text/csv; charset=utf-8-sig')
        response['Content-Disposition'] = f'attachment; filename="pfams_report_{timezone.now().strftime("%Y%m%d")}.csv"'
        return response


class ExportExcelView(LoginRequiredMixin, View):
    def get(self, request):
        date_from = request.GET.get('date_from')
        date_to = request.GET.get('date_to')
        report_type = request.GET.get('type', 'all')
        try:
            df = date.fromisoformat(date_from) if date_from else None
            dt = date.fromisoformat(date_to) if date_to else None
        except ValueError:
            df = dt = None

        service = ReportService(request.user, df, dt)
        excel_bytes = service.generate_excel(report_type)
        log_action(request.user, 'EXPORT', f'Exported Excel report ({report_type})', request)
        response = HttpResponse(
            excel_bytes,
            content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
        )
        response['Content-Disposition'] = f'attachment; filename="pfams_report_{timezone.now().strftime("%Y%m%d")}.xlsx"'
        return response


class ExportPDFView(LoginRequiredMixin, View):
    def get(self, request):
        date_from = request.GET.get('date_from')
        date_to = request.GET.get('date_to')
        report_type = request.GET.get('type', 'all')
        try:
            df = date.fromisoformat(date_from) if date_from else None
            dt = date.fromisoformat(date_to) if date_to else None
        except ValueError:
            df = dt = None

        service = ReportService(request.user, df, dt)
        pdf_bytes = service.generate_pdf(report_type)
        log_action(request.user, 'EXPORT', f'Exported PDF report ({report_type})', request)
        response = HttpResponse(pdf_bytes, content_type='application/pdf')
        response['Content-Disposition'] = f'attachment; filename="pfams_report_{timezone.now().strftime("%Y%m%d")}.pdf"'
        return response


class ImportCSVView(LoginRequiredMixin, View):
    template_name = 'reports/import.html'

    def get(self, request):
        return render(request, self.template_name)

    def post(self, request):
        csv_file = request.FILES.get('csv_file')
        if not csv_file:
            messages.error(request, 'Please select a CSV file.')
            return render(request, self.template_name)
        if not csv_file.name.lower().endswith('.csv'):
            messages.error(request, 'Please upload a valid CSV file.')
            return render(request, self.template_name)
        if csv_file.size > 5 * 1024 * 1024:
            messages.error(request, 'File too large. Maximum 5MB.')
            return render(request, self.template_name)

        service = ReportService(request.user)
        result = service.validate_import_csv(csv_file)
        request.session['import_valid_rows'] = result['valid_rows']

        # Separate duplicates from clean rows for template display
        duplicate_rows = [r for r in result['valid_rows'] if r.get('is_duplicate')]
        clean_rows = [r for r in result['valid_rows'] if not r.get('is_duplicate')]

        return render(request, 'reports/import_preview.html', {
            'valid_rows': result['valid_rows'],   # all valid (for session count)
            'clean_rows': clean_rows,             # new records to be imported
            'duplicate_rows': duplicate_rows,     # existing records to be skipped
            'invalid_rows': result['invalid_rows'],
            'errors': result['errors'],
        })


class ImportConfirmView(LoginRequiredMixin, View):
    def post(self, request):
        valid_rows = request.session.get('import_valid_rows', [])
        if not valid_rows:
            messages.error(request, 'No valid rows to import. Please re-upload.')
            return redirect('reports_import')

        service = ReportService(request.user)
        result = service.import_transactions(valid_rows)
        del request.session['import_valid_rows']
        log_action(request.user, 'IMPORT', f'Imported {result["imported"]} transactions ({result["duplicates"]} duplicates skipped)', request)
        messages.success(
            request,
            f'Successfully imported {result["imported"]} transaction(s). '
            f'{result["duplicates"]} duplicate(s) skipped. '
            f'{result["skipped"]} error(s).'
        )
        return redirect('transaction_list')


class BackupExportView(LoginRequiredMixin, View):
    def get(self, request):
        user = request.user
        from transactions.models import Income, Expense, Category, RecurringTransaction
        from budgets.models import Budget
        from goals.models import FinancialGoal
        from accounts_wallet.models import Account, Transfer
        from debts.models import Debt
        from django.db.models import F

        backup_data = {
            'version': '1.1',
            'exported_at': str(timezone.now()),
            'user': user.username,
            'categories': list(Category.objects.filter(user=user).values('name', 'category_type', 'icon', 'color')),
            # All accounts (inactive ones too, so a restore keeps their history).
            'accounts': list(Account.objects.filter(user=user).values('name', 'account_type', 'account_number', 'opening_balance', 'color', 'notes', 'is_active')),
            'incomes': list(Income.objects.filter(user=user).annotate(category_name=F('category__name'), account_name=F('account__name')).values('amount', 'source', 'date', 'payment_method', 'description', 'notes', 'category_name', 'account_name')),
            'expenses': list(Expense.objects.filter(user=user).annotate(category_name=F('category__name'), account_name=F('account__name')).values('amount', 'description', 'date', 'time', 'payment_method', 'notes', 'category_name', 'account_name')),
            'budgets': list(Budget.objects.filter(user=user).annotate(category_name=F('category__name')).values('amount', 'period', 'start_date', 'end_date', 'notes', 'category_name', 'created_at')),
            'goals': list(FinancialGoal.objects.filter(user=user).values('name', 'description', 'target_amount', 'current_amount', 'target_date', 'is_completed')),
            'debts': list(Debt.objects.filter(user=user).values('debt_type', 'name', 'description', 'principal_amount', 'start_date', 'due_date', 'status')),
            'transfers': list(Transfer.objects.filter(user=user).values('amount', 'date', 'notes')),
        }

        log_action(request.user, 'BACKUP_EXPORT', 'Exported full JSON system backup', request)
        response = HttpResponse(json.dumps(backup_data, indent=2, default=str), content_type='application/json')
        filename = f"pfams_backup_{user.username}_{timezone.now().strftime('%Y%m%d_%H%M%S')}.json"
        response['Content-Disposition'] = f'attachment; filename="{filename}"'
        return response


class BackupRestoreView(LoginRequiredMixin, View):
    template_name = 'reports/backup_restore.html'

    def get(self, request):
        return render(request, self.template_name)

    def post(self, request):
        backup_file = request.FILES.get('backup_file')
        if not backup_file or not backup_file.name.lower().endswith('.json'):
            messages.error(request, 'Please upload a valid JSON backup file.')
            return render(request, self.template_name)

        if backup_file.size > 10 * 1024 * 1024:
            messages.error(request, 'Backup file too large. Maximum 10 MB.')
            return render(request, self.template_name)
        try:
            content = json.loads(backup_file.read().decode('utf-8'))
            if 'version' not in content or 'categories' not in content:
                raise ValueError('Invalid backup schema structure')
        except Exception:
            messages.error(request, 'The file is not a valid PFAMS backup (JSON could not be read).')
            return render(request, self.template_name)

        from django.db import transaction as db_transaction
        from transactions.models import Income, Expense, Category
        from accounts_wallet.models import Account, Transfer
        from budgets.models import Budget
        from debts.models import Debt, DebtRepayment
        from goals.models import FinancialGoal
        from django.db.models import Q
        user = request.user

        restored_counts = {
            'categories': 0, 'incomes': 0, 'expenses': 0,
            'goals': 0, 'debts': 0, 'accounts': 0, 'budgets': 0,
            'duplicates_skipped': 0,
        }

        try:
            with db_transaction.atomic():
                # 1. Categories — get or create, track name→object map
                cat_map = {}
                for cat_data in content.get('categories', []):
                    # filter().first() rather than get_or_create(): the same
                    # name may legitimately exist with different types, which
                    # made get_or_create raise MultipleObjectsReturned.
                    cat = Category.objects.filter(user=user, name=cat_data['name']).first()
                    if cat is None:
                        cat = Category.objects.create(
                            user=user, name=cat_data['name'],
                            category_type=cat_data.get('category_type', 'both'),
                            icon=cat_data.get('icon') or 'bi-tag',
                            color=cat_data.get('color') or '#6c757d',
                        )
                        restored_counts['categories'] += 1
                    cat_map[cat_data['name']] = cat

                def resolve_category(name):
                    if not name:
                        return None
                    if name in cat_map:
                        return cat_map[name]
                    # Exported records may use a default (shared) category.
                    found = Category.objects.filter(
                        Q(user=user) | Q(is_default=True), name=name
                    ).order_by('-user_id').first()
                    cat_map[name] = found
                    return found

                # 2. Accounts — get or create, track name→object map
                account_map = {}
                for acc in content.get('accounts', []):
                    acct, created = Account.objects.get_or_create(
                        user=user, name=acc['name'],
                        defaults={
                            'account_type': acc.get('account_type', 'cash'),
                            'account_number': acc.get('account_number', '') or '',
                            'opening_balance': acc.get('opening_balance', 0),
                            'color': acc.get('color', '#0d6efd'),
                            'notes': acc.get('notes', ''),
                            'is_active': acc.get('is_active', True),
                        }
                    )
                    account_map[acc['name']] = acct
                    if created:
                        restored_counts['accounts'] += 1

                # 3. Incomes — with duplicate check by (user, source, amount, date)
                for inc in content.get('incomes', []):
                    category = resolve_category(inc.get('category_name') or inc.get('category'))
                    obj, created = Income.objects.get_or_create(
                        user=user,
                        source=inc['source'],
                        amount=inc['amount'],
                        date=inc['date'],
                        defaults={
                            'payment_method': inc.get('payment_method', 'cash'),
                            'description': inc.get('description', ''),
                            'notes': inc.get('notes', ''),
                            'category': category,
                            'account': account_map.get(inc.get('account_name')),
                        }
                    )
                    if created:
                        restored_counts['incomes'] += 1
                    else:
                        restored_counts['duplicates_skipped'] += 1

                # 4. Expenses — with duplicate check by (user, description, amount, date)
                for exp in content.get('expenses', []):
                    category = resolve_category(exp.get('category_name') or exp.get('category'))
                    obj, created = Expense.objects.get_or_create(
                        user=user,
                        description=exp['description'],
                        amount=exp['amount'],
                        date=exp['date'],
                        defaults={
                            'time': exp.get('time') or None,
                            'payment_method': exp.get('payment_method', 'cash'),
                            'notes': exp.get('notes', ''),
                            'category': category,
                            'account': account_map.get(exp.get('account_name')),
                        }
                    )
                    if created:
                        restored_counts['expenses'] += 1
                    else:
                        restored_counts['duplicates_skipped'] += 1

                # 5. Goals — with duplicate check by (user, name)
                for g in content.get('goals', []):
                    obj, created = FinancialGoal.objects.get_or_create(
                        user=user,
                        name=g['name'],
                        defaults={
                            'description': g.get('description', ''),
                            'target_amount': g['target_amount'],
                            'current_amount': g.get('current_amount', 0),
                            'target_date': g.get('target_date'),
                            'is_completed': g.get('is_completed', False),
                        }
                    )
                    if created:
                        restored_counts['goals'] += 1
                    else:
                        restored_counts['duplicates_skipped'] += 1

                # 6. Budgets — with category lookup
                for b in content.get('budgets', []):
                    category = resolve_category(b.get('category_name') or b.get('category'))
                    start_date = b.get('start_date') or str(b.get('created_at', ''))[:10] or None
                    if category and start_date:
                        obj, created = Budget.objects.get_or_create(
                            user=user,
                            category=category,
                            period=b.get('period', 'monthly'),
                            start_date=start_date,
                            defaults={
                                'amount': b.get('amount', 0),
                                'end_date': b.get('end_date'),
                                'notes': b.get('notes', '') or '',
                            },
                        )
                        if created:
                            restored_counts['budgets'] += 1

                # 7. Debts — with duplicate check by (user, name, start_date)
                for d in content.get('debts', []):
                    obj, created = Debt.objects.get_or_create(
                        user=user,
                        name=d['name'],
                        start_date=d['start_date'],
                        defaults={
                            'debt_type': d.get('debt_type', 'loan'),
                            'description': d.get('description', ''),
                            'principal_amount': d.get('principal_amount', 0),
                            'due_date': d.get('due_date'),
                            'status': d.get('status', 'active'),
                            'notes': d.get('notes', ''),
                        }
                    )
                    if created:
                        restored_counts['debts'] += 1
                    else:
                        restored_counts['duplicates_skipped'] += 1

            log_action(user, 'BACKUP_RESTORE', f'Restored full backup: {restored_counts}', request)
            msg = (
                f'Backup restored! Restored: '
                f'{restored_counts["incomes"]} Incomes, '
                f'{restored_counts["expenses"]} Expenses, '
                f'{restored_counts["goals"]} Goals, '
                f'{restored_counts["debts"]} Debts, '
                f'{restored_counts["budgets"]} Budgets, '
                f'{restored_counts["accounts"]} Accounts.'
            )
            if restored_counts['duplicates_skipped'] > 0:
                msg += f' ({restored_counts["duplicates_skipped"]} duplicate items skipped).'
            messages.success(request, msg)
            return redirect('dashboard')
        except Exception:
            import logging
            logging.getLogger('pfams').exception('Backup restore failed')
            messages.error(
                request,
                'The backup could not be restored. No changes were made. '
                'Please check that the file is an unmodified PFAMS backup.',
            )
            return render(request, self.template_name)



