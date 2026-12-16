from datetime import datetime, timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .models import Office, Visit, Visitor


class AnalyticsTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = get_user_model().objects.create_user('manager', password='Analytics-Test-283!', is_staff=True)
        cls.office = Office.objects.create(office_name='Registrar')
        cls.library = Office.objects.create(office_name='Library')
        cls.alice = Visitor.objects.create(first_name='Alice', last_name='Visitor', visitor_type='Parent/Guardian', contact_number='+639171234567')
        cls.bob = Visitor.objects.create(first_name='Bob', last_name='Visitor', visitor_type='Guest', contact_number='+639181234567')
        cls.today = timezone.localdate()
        cls.midnight = timezone.make_aware(datetime.combine(cls.today, datetime.min.time()))
        for visitor, office, when, duration in [
            (cls.alice, cls.office, cls.midnight + timedelta(hours=9), 30),
            (cls.alice, cls.office, cls.midnight + timedelta(hours=11), 90),
            (cls.bob, cls.library, cls.midnight - timedelta(hours=12), None),
            (cls.alice, cls.office, cls.midnight - timedelta(days=40), 60),
        ]:
            visit = Visit.objects.create(visitor=visitor, office=office, recorded_by=cls.admin, purpose='Meeting')
            Visit.objects.filter(pk=visit.pk).update(time_in=when, time_out=when + timedelta(minutes=duration) if duration else None,
                                                     status='Completed' if duration else 'Inside')

    def setUp(self):
        self.client.force_login(self.admin)

    def filters(self, **changes):
        return {'date_from': (self.today - timedelta(days=6)).isoformat(), 'date_to': self.today.isoformat()} | changes

    def test_analytics_counts_distinguish_visits_people_and_completed_duration(self):
        response = self.client.get(reverse('reports'), self.filters())
        data = response.context
        self.assertEqual(data['total_visits'], 3)
        self.assertEqual(data['unique_visitors'], 2)
        self.assertEqual(data['completed'], 2)
        self.assertEqual(data['inside'], 1)
        self.assertEqual(data['completion_rate'], 66.7)
        self.assertEqual(data['average_duration'], '1 h 0 min')
        self.assertEqual(data['peak']['total'], 2)
        self.assertEqual(data['leading_office']['office__office_name'], 'Registrar')
        self.assertEqual(len(data['trend']), 7)
        self.assertEqual(sum(item['total'] for item in data['trend']), 3)
        self.assertEqual(data['trend'][-1]['total'], 2)
        self.assertEqual(sum(item['total'] for item in data['by_type']), 3)
        self.assertEqual(sum(item['total'] for item in data['by_office']), 3)

    def test_default_period_all_time_and_date_presets_preserve_other_filters(self):
        self.assertEqual(self.client.get(reverse('reports')).context['total_visits'], 3)
        response = self.client.get(reverse('reports'), {'range': 'all', 'office': self.office.pk})
        self.assertEqual(response.context['total_visits'], 3)
        for preset in response.context['presets']:
            self.assertIn('office=' + str(self.office.pk), preset['url'])
        self.assertEqual(self.client.get(reverse('reports'), {'range': 'all'}).context['total_visits'], 4)

    def test_all_charts_follow_filters_and_history_link_matches(self):
        response = self.client.get(reverse('reports'), self.filters(office=self.library.pk, status='Inside'))
        self.assertEqual(response.context['total_visits'], 1)
        self.assertEqual(response.context['average_duration'], 'No completed visits')
        self.assertEqual(response.context['completion_rate'], 0)
        self.assertEqual(response.context['type_breakdown'][0]['visitor_type'], 'Guest')
        self.assertEqual(sum(item['total'] for item in response.context['trend']), 1)
        history = self.client.get(reverse('visitor_history') + '?' + response.context['history_query'])
        self.assertEqual(history.context['page_obj'].paginator.count, 1)

    def test_empty_and_invalid_filters_show_feedback_without_invalid_charts(self):
        empty = self.client.get(reverse('reports'), self.filters(q='nobody'))
        self.assertContains(empty, 'No arrivals in this selection')
        self.assertEqual(empty.context['total_visits'], 0)
        self.assertEqual(empty.context['completion_rate'], 0)
        invalid = self.client.get(reverse('reports'), {'date_from': 'bad'})
        self.assertContains(invalid, 'Correct the filter errors')
        self.assertEqual(invalid.context['total_visits'], 0)

    def test_long_period_uses_bounded_aggregation_and_historical_types(self):
        self.alice.visitor_type = 'Guest'
        self.alice.save()
        response = self.client.get(reverse('reports'), {'range': 'all'})
        self.assertEqual(response.context['interval'], 'Weekly')
        self.assertLessEqual(len(response.context['trend']), 8)
        self.assertEqual(sum(item['total'] for item in response.context['trend']), 4)
        types = {item['visitor_type']: item['total'] for item in response.context['by_type']}
        self.assertEqual(types['Parent/Guardian'], 3)

    def test_recorded_arrival_and_departure_update_dashboard_and_reports(self):
        response = self.client.post(reverse('register_visitor'), {
            'first_name': 'Carla', 'last_name': 'New', 'contact_number': '09191234567',
            'address': 'Town', 'visitor_type': 'Guest', 'purpose': 'Meeting',
            'office': self.office.pk, 'person_to_visit': '',
        })
        self.assertRedirects(response, reverse('active_visitors'))
        visit = Visit.objects.get(first_name='Carla')
        dashboard = self.client.get(reverse('dashboard'))
        report = self.client.get(reverse('reports'), {'range': 'all', 'q': 'Carla'})
        self.assertEqual(dashboard.context['currently_inside'], 2)
        self.assertEqual(report.context['total_visits'], 1)
        self.assertEqual(report.context['inside'], 1)
        self.client.post(reverse('active_visitors'), {'visit_id': visit.pk})
        report = self.client.get(reverse('reports'), {'range': 'all', 'q': 'Carla'})
        self.assertEqual(report.context['completed'], 1)
        self.assertEqual(report.context['inside'], 0)
        self.assertEqual(self.client.get(reverse('dashboard')).context['currently_inside'], 1)
        self.assertEqual(self.client.get(reverse('visitor_history') + '?' + report.context['history_query']).context['page_obj'].paginator.count, 1)

    def test_text_search_does_not_match_blank_contact_numbers(self):
        Visitor.objects.filter(pk=self.bob.pk).update(contact_number='')
        Visit.objects.filter(visitor=self.bob).update(contact_number='')
        self.assertEqual(self.client.get(reverse('reports'), {'range': 'all', 'q': 'nobody'}).context['total_visits'], 0)
        self.assertEqual(self.client.get(reverse('visitor_directory'), {'q': 'nobody'}).context['page_obj'].paginator.count, 0)
        self.assertEqual(len(self.client.get(reverse('register_visitor'), {'q': 'nobody'}).context['matches']), 0)

    def test_empty_end_only_report_has_a_valid_chart_period(self):
        end = self.today - timedelta(days=100)
        response = self.client.get(reverse('reports'), {'date_to': end.isoformat()})
        self.assertEqual(response.context['total_visits'], 0)
        self.assertEqual(response.context['period_end'], end)
        self.assertLessEqual(response.context['period_start'], end)
        self.assertTrue(response.context['trend'])
