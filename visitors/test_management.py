from django.contrib.auth import get_user_model
from django.test import Client, TestCase
from django.urls import reverse

from .models import Office, Visit, Visitor


class ManagementTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = get_user_model().objects.create_user('manager', password='Manager-Test-283!', is_staff=True)
        cls.staff = get_user_model().objects.create_user('guard', password='Guard-Test-283!')
        cls.owner = get_user_model().objects.create_superuser('owner', password='Owner-Test-283!')
        cls.office = Office.objects.create(office_name='Registrar')

    def setUp(self):
        self.client.force_login(self.admin)

    def account_data(self, **changes):
        return dict(username='newguard', first_name='New', last_name='Guard', email='', role='STAFF',
                    password1='New-Account-3947!', password2='New-Account-3947!') | changes

    def test_create_accounts_uses_roles_and_hashes_passwords(self):
        response = self.client.post(reverse('create_account'), self.account_data(is_superuser='on', user_permissions='all'))
        self.assertRedirects(response, reverse('accounts'))
        user = get_user_model().objects.get(username='newguard')
        self.assertTrue(user.check_password('New-Account-3947!'))
        self.assertFalse(user.is_superuser)
        self.assertFalse(user.is_staff)
        self.assertFalse(user.user_permissions.exists())
        response = self.client.post(reverse('create_account'), self.account_data(username='newadmin', role='ADMIN'))
        self.assertRedirects(response, reverse('accounts'))
        admin = get_user_model().objects.get(username='newadmin')
        self.assertTrue(admin.is_staff)
        self.assertFalse(admin.is_superuser)

    def test_account_validation_prevents_invalid_roles_and_passwords(self):
        for changes in ({'role': 'OWNER'}, {'password2': 'different'}, {'password1': '123', 'password2': '123'}, {'username': 'guard'}):
            response = self.client.post(reverse('create_account'), self.account_data(**changes))
            self.assertEqual(response.status_code, 200)
            self.assertTrue(response.context['form'].errors)
        self.assertEqual(get_user_model().objects.count(), 3)

    def test_edit_account_role_and_ignore_privilege_injection(self):
        self.client.post(reverse('edit_account', args=[self.staff.pk]), {
            'username': 'guard', 'first_name': 'Updated', 'last_name': '', 'email': '',
            'role': 'ADMIN', 'is_superuser': 'on', 'is_active': '',
        })
        self.staff.refresh_from_db()
        self.assertEqual(self.staff.first_name, 'Updated')
        self.assertTrue(self.staff.is_staff)
        self.assertTrue(self.staff.is_active)
        self.assertFalse(self.staff.is_superuser)

    def test_administrator_cannot_demote_or_deactivate_self(self):
        response = self.client.post(reverse('edit_account', args=[self.admin.pk]), {
            'username': 'manager', 'role': 'STAFF', 'first_name': '', 'last_name': '', 'email': '',
        })
        self.assertContains(response, 'Keep your administrator role')
        self.admin.refresh_from_db()
        self.assertTrue(self.admin.is_staff)
        self.assertEqual(self.client.post(reverse('account_status', args=[self.admin.pk]), {'action': 'deactivate'}).status_code, 403)

    def test_initial_account_is_protected(self):
        for route in ('edit_account', 'account_status', 'account_password'):
            self.assertEqual(self.client.post(reverse(route, args=[self.owner.pk]), {'action': 'deactivate'}).status_code, 403)
        self.owner.refresh_from_db()
        self.assertTrue(self.owner.is_superuser)
        self.assertTrue(self.owner.is_active)

    def test_deactivation_preserves_records_and_explicit_action_is_idempotent(self):
        visitor = Visitor.objects.create(first_name='Maria', last_name='Santos', visitor_type='Guest', contact_number='09171234567')
        visit = Visit.objects.create(visitor=visitor, office=self.office, recorded_by=self.staff, purpose='Meeting')
        url = reverse('account_status', args=[self.staff.pk])
        self.client.get(url)
        self.staff.refresh_from_db()
        self.assertTrue(self.staff.is_active)
        for _ in range(2):
            self.assertRedirects(self.client.post(url, {'action': 'deactivate'}), reverse('accounts'))
        self.staff.refresh_from_db()
        self.assertFalse(self.staff.is_active)
        self.assertEqual(Visit.objects.get(pk=visit.pk).recorded_by_id, self.staff.pk)
        self.assertFalse(Client().login(username='guard', password='Guard-Test-283!'))
        self.client.post(url, {'action': 'activate'})
        self.assertTrue(Client().login(username='guard', password='Guard-Test-283!'))

    def test_password_reset_validates_and_invalidates_previous_sessions(self):
        staff_client = Client()
        staff_client.force_login(self.staff)
        url = reverse('account_password', args=[self.staff.pk])
        invalid = self.client.post(url, {'new_password1': 'abc', 'new_password2': 'abc'})
        self.assertTrue(invalid.context['form'].errors)
        response = self.client.post(url, {'new_password1': 'Replacement-Password-937!', 'new_password2': 'Replacement-Password-937!'})
        self.assertRedirects(response, reverse('accounts'))
        self.staff.refresh_from_db()
        self.assertTrue(self.staff.check_password('Replacement-Password-937!'))
        self.assertEqual(staff_client.get(reverse('dashboard')).status_code, 302)

    def test_office_create_edit_validation_and_protected_removal(self):
        response = self.client.post(reverse('create_office'), {'office_name': 'Library', 'location': 'Main building'})
        self.assertRedirects(response, reverse('offices'))
        office = Office.objects.get(office_name='Library')
        response = self.client.post(reverse('create_office'), {'office_name': 'library', 'location': ''})
        self.assertContains(response, 'already exists')
        self.client.post(reverse('edit_office', args=[office.pk]), {'office_name': 'School Library', 'location': 'Ground floor'})
        self.assertEqual(Office.objects.get(pk=office.pk).location, 'Ground floor')
        visitor = Visitor.objects.create(first_name='Maria', last_name='Santos', visitor_type='Guest')
        Visit.objects.create(visitor=visitor, office=office, purpose='Books', recorded_by=self.staff)
        self.assertRedirects(self.client.post(reverse('delete_office', args=[office.pk])), reverse('offices'))
        self.assertTrue(Office.objects.filter(pk=office.pk).exists())
        unused = Office.objects.create(office_name='Unused')
        self.client.get(reverse('delete_office', args=[unused.pk]))
        self.assertTrue(Office.objects.filter(pk=unused.pk).exists())
        self.client.post(reverse('delete_office', args=[unused.pk]))
        self.assertFalse(Office.objects.filter(pk=unused.pk).exists())

    def test_staff_cannot_access_management_even_with_direct_posts(self):
        self.client.force_login(self.staff)
        routes = [('accounts', []), ('offices', []), ('create_account', []), ('create_office', []),
                  ('edit_account', [self.admin.pk]), ('account_password', [self.admin.pk]), ('account_status', [self.admin.pk]),
                  ('edit_office', [self.office.pk]), ('delete_office', [self.office.pk])]
        for route, args in routes:
            url = reverse(route, args=args)
            self.assertEqual(self.client.get(url).status_code, 403, route)
            self.assertEqual(self.client.post(url, {}).status_code, 403, route)
        self.assertNotContains(self.client.get(reverse('dashboard')), 'MANAGEMENT')
        self.assertTrue(Office.objects.filter(pk=self.office.pk).exists())

    def test_management_requires_authentication_and_csrf(self):
        anonymous = Client()
        self.assertEqual(anonymous.get(reverse('accounts')).status_code, 302)
        self.assertEqual(anonymous.post(reverse('create_office'), {}).status_code, 302)
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.admin)
        for route, args in [('create_account', []), ('edit_account', [self.staff.pk]), ('account_password', [self.staff.pk]),
                            ('account_status', [self.staff.pk]), ('create_office', []), ('edit_office', [self.office.pk]), ('delete_office', [self.office.pk])]:
            self.assertEqual(client.post(reverse(route, args=args), {}).status_code, 403, route)
        self.assertEqual(self.client.get('/admin/').status_code, 404)
