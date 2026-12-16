from datetime import timedelta

from django.contrib import messages
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, Q, Value
from django.db.models.functions import Concat, TruncDate
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from .forms import RegistrationForm, VisitorProfileForm, VisitFilterForm
from .utils import normalize_contact
from .models import Office, Visit, Visitor
from .analytics import analytics_context
from .permissions import administrator_required


def login_view(request):
    if request.user.is_authenticated:
        return redirect('dashboard')
    if request.method == 'POST':
        user = authenticate(request, username=request.POST.get('username'), password=request.POST.get('password'))
        if user is not None:
            login(request, user)
            return redirect('dashboard')
        messages.error(request, 'Invalid username or password.')
    return render(request, 'visitors/login.html')


@login_required
def dashboard_view(request):
    today = timezone.localdate()
    period = 'month' if request.GET.get('period') == 'month' else 'week'
    days = 30 if period == 'month' else 7
    start = today - timedelta(days=days - 1)
    daily = dict(Visit.objects.filter(time_in__date__gte=start, time_in__date__lte=today)
                 .annotate(day=TruncDate('time_in')).values('day').annotate(total=Count('pk')).values_list('day', 'total'))
    trend = [{'date': start + timedelta(days=i), 'total': daily.get(start + timedelta(days=i), 0)} for i in range(days)]
    type_summary = list(Visit.objects.values('visitor_type').annotate(total=Count('pk')).order_by('-total', 'visitor_type'))
    total_visits = sum(item['total'] for item in type_summary)
    palette = dict(zip((value for value, label in Visitor.VISITOR_TYPES),
                       ('#6D1926', '#286044', '#A65066', '#52866A', '#50101B', '#153C2C', '#84B599')))
    segments = []
    position = 0
    for item in type_summary:
        item['color'] = palette.get(item['visitor_type'], '#84B599')
        end = position + item['total'] / total_visits * 100
        segments.append(f"{item['color']} {position:.4f}% {end:.4f}%")
        position = end
    office_summary = list(Visit.objects.values('office__office_name').annotate(total=Count('pk')).order_by('-total', 'office__office_name')[:5])
    return render(request, 'visitors/dashboard.html', {
        'today': today,
        'month_start': today.replace(day=1),
        'visitors_today': Visit.objects.filter(time_in__date=today).count(),
        'currently_inside': Visit.objects.filter(status='Inside').count(),
        'completed_today': Visit.objects.filter(status='Completed', time_out__date=today).count(),
        'visitors_this_month': Visit.objects.filter(time_in__year=today.year, time_in__month=today.month).count(),
        'recent_visits': Visit.objects.select_related('visitor', 'office', 'recorded_by').order_by('-time_in', '-pk')[:8],
        'type_summary': type_summary,
        'type_gradient': ', '.join(segments) if segments else '#DAE5DE 0% 100%',
        'office_summary': office_summary,
        'office_max': max((item['total'] for item in office_summary), default=1),
        'trend': trend,
        'trend_max': max((item['total'] for item in trend), default=0) or 1,
        'trend_total': sum(item['total'] for item in trend),
        'period': period,
        'trend_days': days,
        'total_visits': total_visits,
    })


def matching_visitors(query):
    criteria = Q(full_name__icontains=query) | Q(contact_number__icontains=query)
    normalized = normalize_contact(query)
    if normalized and normalized != '+':
        criteria |= Q(contact_number=normalized)
    return Visitor.objects.annotate(full_name=Concat('first_name', Value(' '), 'last_name')).filter(criteria)


@login_required
def register_visitor_view(request):
    selected = None
    if request.method == 'GET' and request.GET.get('visitor', '').isdigit():
        selected = get_object_or_404(Visitor, pk=request.GET['visitor'])
    initial = {field: getattr(selected, field) for field in
               ('first_name', 'last_name', 'contact_number', 'address', 'visitor_type', 'visitor_type_other')} if selected else {}
    initial['visitor'] = selected
    form = RegistrationForm(request.POST if request.method == 'POST' else None, initial=initial)
    if request.method == 'POST' and form.is_valid():
        data = form.cleaned_data
        with transaction.atomic():
            visitor = data['visitor']
            if visitor is None:
                matches = list(Visitor.objects.filter(first_name__iexact=data['first_name'],
                               last_name__iexact=data['last_name'], contact_number=data['contact_number'])[:2])
                if len(matches) > 1:
                    form.add_error(None, 'Several matching profiles exist. Locate and select the returning visitor first.')
                elif matches:
                    visitor = matches[0]
            if not form.errors:
                if visitor:
                    visitor = Visitor.objects.select_for_update().get(pk=visitor.pk)
                if visitor and visitor.visits.filter(status='Inside').exists():
                    form.add_error(None, 'This visitor is already inside. Record their time-out before starting another visit.')
                else:
                    visitor = visitor or Visitor()
                    for field in ('first_name', 'last_name', 'contact_number', 'address', 'visitor_type', 'visitor_type_other'):
                        setattr(visitor, field, data[field])
                    visitor.save()
                    Visit.objects.create(visitor=visitor, office=data['office'], recorded_by=request.user,
                                         purpose=data['purpose'], person_to_visit=data['person_to_visit'])
                    messages.success(request, f'Time-in recorded for {visitor.first_name} {visitor.last_name}.')
                    return redirect('active_visitors')
    if request.method == 'POST' and form.is_bound:
        selected = form.cleaned_data.get('visitor')
    query = request.GET.get('q', '').strip()[:200]
    matches = Visitor.objects.none()
    if query:
        matches = matching_visitors(query).order_by('last_name', 'first_name')[:20]
    return render(request, 'visitors/register_visitor.html', {
        'form': form, 'matches': matches, 'query': query, 'selected': selected,
        'has_offices': Office.objects.exists(),
    })


@login_required
def active_visitors_view(request):
    if request.method == 'POST':
        raw_id = request.POST.get('visit_id', '')
        if not raw_id.isdigit():
            messages.error(request, 'Select a valid visit to record time-out.')
            return redirect(request.get_full_path())
        visit = get_object_or_404(Visit.objects.select_related('visitor'), pk=raw_id)
        updated = Visit.objects.filter(pk=visit.pk, status='Inside', time_out__isnull=True).update(
            time_out=timezone.now(), status='Completed')
        if updated:
            messages.success(request, f'Time-out recorded for {visit.first_name} {visit.last_name}.')
        else:
            messages.info(request, 'This visit was already completed. Its original time-out has been kept.')
        return redirect(request.get_full_path())
    form = VisitFilterForm(request.GET, active_only=True)
    visits = form.filter(Visit.objects.filter(status='Inside').select_related('visitor', 'office', 'recorded_by'))
    page = Paginator(visits.order_by('-time_in', '-pk'), 25).get_page(request.GET.get('page'))
    return render(request, 'visitors/active_visitors.html', {'active_visits': page, 'page_obj': page, 'form': form,
        'inside_count': Visit.objects.filter(status='Inside').count(),
    })


@login_required
def visitor_history_view(request):
    form = VisitFilterForm(request.GET)
    visits = form.filter(Visit.objects.select_related('visitor', 'office', 'recorded_by'))
    page = Paginator(visits.order_by('-time_in', '-pk'), 25).get_page(request.GET.get('page'))
    query = form.cleaned_data.get('q', '') if form.is_valid() else ''
    profiles = matching_visitors(query).order_by('last_name', 'first_name', 'pk')[:5] if query else []
    return render(request, 'visitors/visitor_history.html', {'visits': page, 'page_obj': page, 'form': form,
        'profile_query': query, 'matching_profiles': profiles})


@administrator_required
def reports_view(request):
    params = request.GET.copy()
    today = timezone.localdate()
    if 'date_from' not in params and 'date_to' not in params and params.get('range') != 'all':
        params['date_from'] = (today - timedelta(days=29)).isoformat()
        params['date_to'] = today.isoformat()
    form = VisitFilterForm(params)
    visits = form.filter(Visit.objects.select_related('visitor', 'office'))
    context = analytics_context(visits, form)
    presets = []
    for label, days in [('Today', 1), ('7 days', 7), ('30 days', 30)]:
        preset = params.copy()
        preset.pop('page', None)
        preset.pop('range', None)
        preset['date_from'] = (today - timedelta(days=days - 1)).isoformat()
        preset['date_to'] = today.isoformat()
        presets.append({'label': label, 'url': '?' + preset.urlencode(),
                        'selected': params.get('date_from') == preset['date_from'] and params.get('date_to') == preset['date_to']})
    all_time = params.copy()
    for field in ('date_from', 'date_to', 'page'):
        all_time.pop(field, None)
    all_time['range'] = 'all'
    presets.append({'label': 'All time', 'url': '?' + all_time.urlencode(),
                    'selected': not params.get('date_from') and not params.get('date_to')})
    history_params = params.copy()
    history_params.pop('range', None)
    history_params.pop('page', None)
    context.update({
        'form': form, 'presets': presets, 'all_time': params.get('range') == 'all',
        'history_query': history_params.urlencode(),
        'advanced_fields': [form[name] for name in ('q', 'status', 'visitor_type', 'office', 'departure_date')],
        'advanced_open': bool(form.errors) or any(params.get(name) for name in ('q', 'status', 'visitor_type', 'office', 'departure_date')),
    })
    return render(request, 'visitors/reports.html', context)


@login_required
def visitor_directory_view(request):
    query = request.GET.get('q', '').strip()[:200]
    visitors = Visitor.objects.annotate(full_name=Concat('first_name', Value(' '), 'last_name'))
    if query:
        visitors = matching_visitors(query)
    page = Paginator(visitors.order_by('last_name', 'first_name', 'pk'), 25).get_page(request.GET.get('page'))
    return render(request, 'visitors/visitor_directory.html', {'page_obj': page, 'query': query})


@login_required
def edit_visitor_view(request, pk):
    visitor = get_object_or_404(Visitor, pk=pk)
    fields = ('first_name', 'last_name', 'contact_number', 'address', 'visitor_type', 'visitor_type_other')
    form = VisitorProfileForm(request.POST if request.method == 'POST' else None,
                              initial={field: getattr(visitor, field) for field in fields})
    if request.method == 'POST' and form.is_valid():
        for field in fields:
            setattr(visitor, field, form.cleaned_data[field])
        visitor.save(update_fields=fields)
        messages.success(request, 'Visitor profile updated. Previously recorded visit details have been kept.')
        return redirect('visitor_directory')
    return render(request, 'visitors/edit_visitor.html', {'form': form, 'visitor': visitor})


@login_required
@require_POST
def logout_view(request):
    logout(request)
    return redirect('login')
