from datetime import datetime, timedelta

from django.contrib.auth import get_user_model
from django.db.models.deletion import ProtectedError
from django.test import TestCase, TransactionTestCase, Client
from django.urls import reverse
from django.utils import timezone

from .models import Office, Visit, Visitor


class VisitorWorkflowTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.staff = get_user_model().objects.create_user('security', password='test-password')
        cls.admin = get_user_model().objects.create_superuser('administrator', password='test-password')
        cls.office = Office.objects.create(office_name='Registrar', location='Main building')

    def setUp(self):
        self.client.force_login(self.staff)
        self.data = dict(first_name='Maria', last_name='Santos', contact_number='09171234567',
                         address='Manila', visitor_type='Parent/Guardian', purpose='Request school records',
                         office=self.office.pk, person_to_visit='Registrar staff')

    def register(self, **changes):
        return self.client.post(reverse('register_visitor'), self.data | changes)

    def test_complete_workflow_and_returning_visitor(self):
        self.assertRedirects(self.register(), reverse('active_visitors'))
        visit = Visit.objects.get()
        self.assertEqual(visit.visitor.first_name, 'Maria')
        self.assertEqual(visit.visitor.last_name, 'Santos')
        self.assertEqual(visit.recorded_by, self.staff)
        self.assertEqual(visit.status, 'Inside')
        self.assertIsNone(visit.time_out)
        response = self.client.get(reverse('register_visitor'), {'q': 'Maria Santos'})
        self.assertContains(response, 'Use profile')
        response = self.client.get(reverse('register_visitor'), {'visitor': visit.visitor_id})
        self.assertEqual(response.context['form'].initial['first_name'], 'Maria')
        self.client.post(reverse('active_visitors'), {'visit_id': visit.pk})
        visit.refresh_from_db()
        self.assertEqual(visit.status, 'Completed')
        self.assertIsNotNone(visit.time_out)
        original_time = visit.time_out
        self.client.post(reverse('active_visitors'), {'visit_id': visit.pk})
        visit.refresh_from_db()
        self.assertEqual(visit.time_out, original_time)
        self.assertContains(self.client.get(reverse('visitor_history')), 'Maria Santos')
        self.assertRedirects(self.register(visitor=visit.visitor_id), reverse('active_visitors'))
        self.assertEqual(Visitor.objects.count(), 1)
        self.assertEqual(Visit.objects.count(), 2)

    def test_history_search_includes_directory_profiles_and_arrival_action(self):
        visitor = Visitor.objects.create(first_name='Maria', last_name='Santos',
            contact_number='+639171234567', visitor_type='Guest')
        response = self.client.get(reverse('visitor_history'), {'q': 'Maria'})
        self.assertContains(response, 'Matching visitor profiles')
        self.assertContains(response, reverse('register_visitor') + '?visitor=' + str(visitor.pk))
        self.assertContains(response, 'No matching visit records.')
        arrival = self.client.get(reverse('register_visitor'), {'visitor': visitor.pk})
        self.assertEqual(arrival.context['form'].initial['first_name'], 'Maria')
        self.assertContains(self.client.get(reverse('visitor_history'), {'q': 'nobody'}),
                            'No matching profiles in the directory.')

    def test_reuse_exact_profile_without_selected_id_and_block_duplicate_arrival(self):
        self.register()
        response = self.register()
        self.assertContains(response, 'already inside')
        self.assertEqual(Visit.objects.count(), 1)
        self.client.post(reverse('active_visitors'), {'visit_id': Visit.objects.get().pk})
        self.assertRedirects(self.register(first_name='MARIA'), reverse('active_visitors'))
        self.assertEqual(Visitor.objects.count(), 1)

    def test_invalid_input_is_preserved_and_writes_nothing(self):
        for changes, field in [({'office': 'bad'}, 'office'), ({'office': 999999}, 'office'),
                               ({'visitor_type': 'Student'}, 'visitor_type'),
                               ({'contact_number': 'abc'}, 'contact_number'),
                               ({'first_name': ' '}, 'first_name'),
                               ({'last_name': 'S' * 101}, 'last_name'),
                               ({'visitor': 999999}, 'visitor'), ({'address': ''}, 'address')]:
            with self.subTest(field=field, changes=changes):
                response = self.register(**changes)
                self.assertEqual(response.status_code, 200)
                self.assertIn(field, response.context['form'].errors)
                self.assertContains(response, 'Request school records')
                self.assertEqual(Visit.objects.count(), 0)
                self.assertEqual(Visitor.objects.count(), 0)

    def test_filters_and_reports_agree(self):
        self.client.force_login(self.admin)
        self.register()
        filters = {'q': 'Maria Santos', 'visitor_type': 'Parent/Guardian', 'office': self.office.pk,
                   'status': 'Inside', 'date_from': timezone.localdate().isoformat(),
                   'date_to': timezone.localdate().isoformat()}
        for route in ('visitor_history', 'active_visitors'):
            response = self.client.get(reverse(route), filters)
            self.assertContains(response, 'Maria Santos')
            self.assertEqual(response.context['page_obj'].paginator.count, 1)
            self.assertEqual(self.client.get(reverse(route), {'q': 'nobody'}).context['page_obj'].paginator.count, 0)
        response = self.client.get(reverse('reports'), filters)
        self.assertEqual(response.context['total_visits'], 1)
        self.assertEqual(response.context['inside'], 1)
        self.assertEqual(self.client.get(reverse('reports'), {'status': 'Completed'}).context['total_visits'], 0)
        for filters in ({'office': 'bad'}, {'date_from': 'invalid'}, {'date_from': '2026-11-05', 'date_to': '2026-11-01'}):
            response = self.client.get(reverse('visitor_history'), filters)
            self.assertTrue(response.context['form'].errors)
            self.assertEqual(response.context['page_obj'].paginator.count, 0)

    def test_dashboard_uses_manila_dates_and_zero_filled_trend(self):
        self.register()
        today = timezone.localdate()
        local_midnight = timezone.make_aware(datetime.combine(today, datetime.min.time()))
        Visit.objects.update(time_in=local_midnight + timedelta(minutes=1))
        response = self.client.get(reverse('dashboard'))
        self.assertEqual(response.context['visitors_today'], 1)
        self.assertEqual(len(response.context['trend']), 7)
        self.assertEqual(response.context['trend'][-1]['total'], 1)
        self.assertEqual(response.context['trend'][0]['total'], 0)
        month_response = self.client.get(reverse('dashboard'), {'period': 'month'})
        self.assertEqual(len(month_response.context['trend']), 30)
        self.assertEqual(month_response.context['trend_total'], 1)
        self.assertEqual(month_response.context['total_visits'], 1)
        self.assertEqual(sum(item['total'] for item in month_response.context['type_summary']), 1)
        self.assertEqual(len(self.client.get(reverse('dashboard'), {'period': 'invalid'}).context['trend']), 7)
        Visit.objects.update(time_in=local_midnight - timedelta(minutes=1))
        self.assertEqual(self.client.get(reverse('dashboard')).context['visitors_today'], 0)

    def test_access_and_logout(self):
        anonymous = Client()
        for route in ('dashboard', 'register_visitor', 'active_visitors', 'visitor_history', 'reports'):
            self.assertEqual(anonymous.get(reverse(route)).status_code, 302)
        self.assertNotContains(self.client.get(reverse('dashboard')), 'School Offices')
        self.assertEqual(self.client.get('/admin/').status_code, 404)
        self.assertEqual(self.client.get('/admin/auth/user/').status_code, 404)
        self.assertEqual(self.client.get(reverse('logout')).status_code, 405)
        self.assertRedirects(self.client.post(reverse('logout')), reverse('login'))
        self.client.force_login(self.admin)
        self.assertNotContains(self.client.get(reverse('dashboard')), 'School Offices')
        self.assertNotContains(self.client.get(reverse('dashboard')), 'aria-label="Administration"')
        self.assertEqual(self.client.get(reverse('offices')).status_code, 200)
        self.assertEqual(self.client.get(reverse('accounts')).status_code, 200)

    def test_post_actions_require_csrf(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.staff)
        for route in ('register_visitor', 'active_visitors', 'logout'):
            self.assertEqual(client.post(reverse(route), self.data).status_code, 403)

    def test_unknown_timeout_and_protected_history(self):
        self.register()
        self.assertEqual(self.client.post(reverse('active_visitors'), {'visit_id': 99999}).status_code, 404)
        self.assertRedirects(self.client.post(reverse('active_visitors'), {'visit_id': 'bad'}), reverse('active_visitors'))
        with self.assertRaises(ProtectedError):
            self.office.delete()
        with self.assertRaises(ProtectedError):
            Visitor.objects.get().delete()

    def test_pagination_preserves_filters(self):
        self.register()
        visit = Visit.objects.get()
        Visit.objects.bulk_create([Visit(visitor=visit.visitor, office=self.office, purpose='Records', recorded_by=self.staff, first_name=visit.first_name, last_name=visit.last_name, contact_number=visit.contact_number, visitor_type=visit.visitor_type) for _ in range(25)])
        response = self.client.get(reverse('visitor_history'), {'q': 'Maria', 'status': 'Inside'})
        self.assertEqual(len(response.context['visits']), 25)
        self.assertContains(response, 'page=2')
        response = self.client.get(reverse('visitor_history'), {'q': 'Maria', 'status': 'Inside', 'page': 2})
        self.assertEqual(len(response.context['visits']), 1)

    def test_recording_account_is_protected_and_can_be_deactivated(self):
        self.register()
        with self.assertRaises(ProtectedError):
            self.staff.delete()
        self.staff.is_active = False
        self.staff.save()
        self.client.force_login(self.admin)
        self.assertContains(self.client.get(reverse('visitor_history')), 'security')

    def test_registration_explains_missing_destinations(self):
        self.office.delete()
        self.assertContains(self.client.get(reverse('register_visitor')), 'add a school office')
        response = self.register()
        self.assertIn('office', response.context['form'].errors)
        self.assertFalse(Visitor.objects.exists())

    def test_login_success_failure_and_inactive_account(self):
        self.client.logout()
        self.assertContains(self.client.post(reverse('login'), {'username': 'security', 'password': 'wrong'}), 'Invalid username')
        self.assertRedirects(self.client.post(reverse('login'), {'username': 'security', 'password': 'test-password'}), reverse('dashboard'))
        self.client.logout()
        self.staff.is_active = False
        self.staff.save()
        self.assertContains(self.client.post(reverse('login'), {'username': 'security', 'password': 'test-password'}), 'Invalid username')

    def test_other_visitor_type_requires_details_and_preserves_invalid_input(self):
        for detail in ('', '   ', 'R' * 101):
            response = self.register(visitor_type='Other', visitor_type_other=detail)
            self.assertIn('visitor_type_other', response.context['form'].errors)
            self.assertEqual(response.context['form']['visitor_type'].value(), 'Other')
            self.assertFalse(Visitor.objects.exists())
            self.assertFalse(Visit.objects.exists())
        response = self.register(visitor_type='Other', visitor_type_other='Researcher', office='bad')
        self.assertEqual(response.context['form']['visitor_type_other'].value(), 'Researcher')
        self.assertFalse(Visitor.objects.exists())

    def test_other_visitor_type_is_saved_displayed_reused_and_cleared(self):
        self.assertRedirects(self.register(visitor_type='Other', visitor_type_other='  Researcher  '), reverse('active_visitors'))
        visitor = Visitor.objects.get()
        self.assertEqual(visitor.visitor_type_other, 'Researcher')
        self.assertEqual(visitor.visitor_type_display, 'Other: Researcher')
        for route in ('dashboard', 'active_visitors', 'visitor_history'):
            self.assertContains(self.client.get(reverse(route)), 'Other: Researcher')
        self.assertContains(self.client.get(reverse('register_visitor'), {'q': 'Maria'}), 'Other: Researcher')
        response = self.client.get(reverse('register_visitor'), {'visitor': visitor.pk})
        self.assertEqual(response.context['form'].initial['visitor_type_other'], 'Researcher')
        self.assertEqual(self.client.get(reverse('visitor_history'), {'visitor_type': 'Other'}).context['page_obj'].paginator.count, 1)
        self.client.post(reverse('active_visitors'), {'visit_id': Visit.objects.get().pk})
        self.assertRedirects(self.register(visitor=visitor.pk, visitor_type='Guest', visitor_type_other='Researcher'), reverse('active_visitors'))
        visitor.refresh_from_db()
        self.assertEqual(visitor.visitor_type, 'Guest')
        self.assertEqual(visitor.visitor_type_other, '')
        self.assertEqual(Visitor.objects.count(), 1)

    def test_admin_other_visitor_type_validation(self):
        from django.forms import modelform_factory
        form_class = modelform_factory(Visitor, fields='__all__')
        data = {key: self.data[key] for key in ('first_name', 'last_name', 'contact_number', 'address')}
        form = form_class(data | {'visitor_type': 'Other'})
        self.assertFalse(form.is_valid())
        self.assertIn('visitor_type_other', form.errors)
        form = form_class(data | {'visitor_type': 'Other', 'visitor_type_other': 'Researcher'})
        self.assertTrue(form.is_valid(), form.errors)
        visitor = form.save()
        self.assertEqual(visitor.visitor_type_display, 'Other: Researcher')

    def test_active_filters_ignore_status_and_explain_empty_results(self):
        self.register()
        response = self.client.get(reverse('active_visitors'), {'q': 'missing'})
        self.assertContains(response, 'No active visitors match your filters')
        self.assertNotIn('status', response.context['form'].fields)
        self.assertNotIn('departure_date', response.context['form'].fields)
        response = self.client.get(reverse('active_visitors'), {'status': 'Completed'})
        self.assertContains(response, 'Maria Santos')
        response = self.client.get(reverse('active_visitors'), {'date_from': 'bad'})
        self.assertContains(response, 'Correct the filter errors')
        self.client.post(reverse('active_visitors'), {'visit_id': Visit.objects.get().pk})
        self.assertContains(self.client.get(reverse('active_visitors')), 'No visitors are currently inside')

    def test_timeout_preserves_filters_and_page(self):
        self.register()
        url = reverse('active_visitors') + '?q=Maria&page=2'
        response = self.client.post(url, {'visit_id': Visit.objects.get().pk})
        self.assertRedirects(response, url)
        self.assertEqual(Visit.objects.get().status, 'Completed')

    def test_profile_edit_preserves_history_and_report_grouping(self):
        self.register()
        visit = Visit.objects.get()
        url = reverse('edit_visitor', args=[visit.visitor_id])
        response = self.client.post(url, self.data | {'first_name': 'Mariana', 'visitor_type': 'Guest'})
        self.assertRedirects(response, reverse('visitor_directory'))
        visit.refresh_from_db()
        self.assertEqual(visit.first_name, 'Maria')
        self.assertEqual(visit.visitor_type, 'Parent/Guardian')
        self.assertEqual(visit.visitor.first_name, 'Mariana')
        response = self.client.get(reverse('visitor_history'), {'q': 'Maria Santos', 'visitor_type': 'Parent/Guardian'})
        self.assertEqual(response.context['page_obj'].paginator.count, 1)
        self.assertContains(response, 'Maria Santos')
        self.client.force_login(self.admin)
        response = self.client.get(reverse('reports'), {'visitor_type': 'Parent/Guardian'})
        self.assertEqual(response.context['total_visits'], 1)
        self.assertEqual(list(response.context['by_type']), [{'visitor_type': 'Parent/Guardian', 'total': 1}])
        self.client.post(reverse('active_visitors'), {'visit_id': visit.pk})
        self.register(visitor=visit.visitor_id, first_name='Mariana', visitor_type='Guest')
        self.assertEqual(Visit.objects.latest('pk').first_name, 'Mariana')
        self.assertEqual(Visit.objects.latest('pk').visitor_type, 'Guest')

    def test_phone_formatting_reuses_profile_and_directory_lookup(self):
        self.register(contact_number='0917 123 4567')
        visitor = Visitor.objects.get()
        self.assertEqual(visitor.contact_number, '+639171234567')
        self.assertContains(self.client.get(reverse('visitor_directory'), {'q': '(0917) 123-4567'}), 'Maria Santos')
        self.assertContains(self.client.get(reverse('register_visitor'), {'q': '09171234567'}), 'Use profile')
        response = self.register(contact_number='+63 917 123 4567')
        self.assertContains(response, 'already inside')
        self.assertEqual(Visitor.objects.count(), 1)
        self.assertEqual(Visit.objects.count(), 1)

    def test_reports_are_admin_only_and_directory_requires_login(self):
        self.assertEqual(self.client.get(reverse('reports')).status_code, 403)
        self.assertNotContains(self.client.get(reverse('dashboard')), '>Analytics &amp; reports</a>')
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(reverse('reports')).status_code, 200)
        self.assertContains(self.client.get(reverse('dashboard')), '>Analytics &amp; reports</a>')
        self.client.logout()
        self.assertEqual(self.client.get(reverse('visitor_directory')).status_code, 302)
        self.assertEqual(self.client.get(reverse('edit_visitor', args=[1])).status_code, 302)

    def test_completed_today_link_filters_by_departure_date(self):
        self.register()
        visit = Visit.objects.get()
        Visit.objects.filter(pk=visit.pk).update(time_in=timezone.now() - timedelta(days=2))
        self.client.post(reverse('active_visitors'), {'visit_id': visit.pk})
        response = self.client.get(reverse('visitor_history'), {'status': 'Completed', 'departure_date': timezone.localdate().isoformat()})
        self.assertEqual(response.context['page_obj'].paginator.count, 1)

    def test_profile_validation_preserves_input_and_writes_nothing(self):
        self.register()
        visitor = Visitor.objects.get()
        response = self.client.post(reverse('edit_visitor', args=[visitor.pk]), self.data | {'first_name': 'Changed', 'contact_number': 'abc'})
        self.assertContains(response, '7 to 15 digits')
        visitor.refresh_from_db()
        self.assertEqual(visitor.first_name, 'Maria')


class VisitSnapshotMigrationTests(TransactionTestCase):
    def test_existing_visits_keep_available_details_and_profiles_are_normalized(self):
        from django.db import connection
        from django.db.migrations.executor import MigrationExecutor

        previous = [('visitors', '0003_visitor_visitor_type_other')]
        current = [('visitors', '0004_preserve_visit_details')]
        executor = MigrationExecutor(connection)
        executor.migrate(previous)
        try:
            apps = executor.loader.project_state(previous).apps
            visitor = apps.get_model('visitors', 'Visitor').objects.create(
                first_name='Existing', last_name='Visitor', contact_number='0917 123 4567',
                visitor_type='Other', visitor_type_other='Researcher', address='School district')
            office = apps.get_model('visitors', 'Office').objects.create(office_name='Existing office')
            visit = apps.get_model('visitors', 'Visit').objects.create(visitor=visitor, office=office, purpose='Records')
            executor = MigrationExecutor(connection)
            executor.migrate(current)
            apps = executor.loader.project_state(current).apps
            saved = apps.get_model('visitors', 'Visit').objects.get(pk=visit.pk)
            self.assertEqual(saved.first_name, 'Existing')
            self.assertEqual(saved.contact_number, '0917 123 4567')
            self.assertEqual(saved.address, 'School district')
            self.assertEqual(saved.visitor_type_other, 'Researcher')
            self.assertEqual(apps.get_model('visitors', 'Visitor').objects.get(pk=visitor.pk).contact_number, '+639171234567')
        finally:
            MigrationExecutor(connection).migrate(current)
