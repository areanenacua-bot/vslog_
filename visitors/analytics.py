from datetime import timedelta

from django.db.models import Avg, Count, DurationField, ExpressionWrapper, F, Min
from django.db.models.functions import TruncDate, TruncMonth, TruncWeek, TruncYear
from django.utils import timezone

PALETTE = ['#6D1926', '#B89430', '#286044', '#A65066', '#52866A', '#955E20', '#736581']


def analytics_context(visits, form):
    total = visits.count()
    completed = visits.filter(status='Completed').count()
    by_type = list(visits.values('visitor_type').annotate(total=Count('pk')).order_by('-total', 'visitor_type'))
    by_office = list(visits.values('office__office_name').annotate(total=Count('pk')).order_by('-total', 'office__office_name'))
    position = 0
    segments, breakdown = [], []
    for index, item in enumerate(by_type):
        percent = item['total'] / total * 100 if total else 0
        color = PALETTE[index % len(PALETTE)]
        segments.append(f'{color} {position:.4f}% {position + percent:.4f}%')
        position += percent
        breakdown.append(dict(item, percent=round(percent, 1), color=color))

    earliest = visits.aggregate(first=Min('time_in'))['first']
    today = timezone.localdate()
    requested_end = form.cleaned_data.get('date_to')
    start = form.cleaned_data.get('date_from') or (timezone.localdate(earliest) if earliest else (requested_end or today) - timedelta(days=29))
    end = requested_end or max(start, today)
    span = (end - start).days
    if span <= 31:
        trunc, interval, pattern = TruncDate, 'Daily', '%b %d'
        cursor = start
        def advance(day):
            return day + timedelta(days=1)
    elif span <= 180:
        trunc, interval, pattern = TruncWeek, 'Weekly', '%b %d'
        cursor = start - timedelta(days=start.weekday())
        def advance(day):
            return day + timedelta(days=7)
    elif span <= 1826:
        trunc, interval, pattern = TruncMonth, 'Monthly', '%b %Y'
        cursor = start.replace(day=1)
        def advance(day):
            return day.replace(year=day.year + 1, month=1) if day.month == 12 else day.replace(month=day.month + 1)
    else:
        trunc, interval, pattern = TruncYear, 'Yearly', '%Y'
        cursor = start.replace(month=1, day=1)
        def advance(day):
            return day.replace(year=day.year + 1)

    totals = {}
    for item in visits.annotate(bucket=trunc('time_in')).values('bucket').annotate(total=Count('pk')):
        bucket = item['bucket']
        if hasattr(bucket, 'hour'):
            bucket = timezone.localdate(bucket)
        totals[bucket] = item['total']
    trend = []
    while cursor <= end:
        trend.append({'date': cursor, 'label': cursor.strftime(pattern), 'total': totals.get(cursor, 0)})
        try:
            cursor = advance(cursor)
        except (ValueError, OverflowError):
            break
    peak = visits.annotate(day=TruncDate('time_in')).values('day').annotate(total=Count('pk')).order_by('-total', 'day').first()
    duration = visits.filter(status='Completed', time_out__gte=F('time_in')).aggregate(
        average=Avg(ExpressionWrapper(F('time_out') - F('time_in'), output_field=DurationField())))['average']
    if duration is None:
        duration_label = 'No completed visits'
    else:
        minutes = round(duration.total_seconds() / 60)
        duration_label = '<1 min' if minutes < 1 else (f'{minutes} min' if minutes < 60 else f'{minutes // 60} h {minutes % 60} min')
    return {
        'total_visits': total, 'inside': visits.filter(status='Inside').count(), 'completed': completed,
        'unique_visitors': visits.values('visitor_id').distinct().count(),
        'completion_rate': round(completed / total * 100, 1) if total else 0,
        'by_type': by_type, 'type_breakdown': breakdown,
        'type_gradient': ', '.join(segments) or '#EADFD0 0% 100%',
        'by_office': by_office, 'top_offices': by_office[:6], 'office_max': max((item['total'] for item in by_office), default=1),
        'trend': trend, 'trend_max': max((item['total'] for item in trend), default=0) or 1,
        'interval': interval, 'period_start': start, 'period_end': end,
        'average_duration': duration_label, 'peak': peak, 'leading_office': by_office[0] if by_office else None,
    }
