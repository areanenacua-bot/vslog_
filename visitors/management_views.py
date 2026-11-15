from django.contrib import messages
from django.contrib.auth import get_user_model, update_session_auth_hash
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.db.models.deletion import ProtectedError
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods

from .forms import AccountCreateForm, AccountEditForm, AccountPasswordForm, OfficeForm
from .models import Office
from .permissions import administrator_required


@administrator_required
def accounts_view(request):
    query = request.GET.get('q', '').strip()[:150]
    users = get_user_model().objects.all()
    if query:
        users = users.filter(Q(username__icontains=query) | Q(first_name__icontains=query) | Q(last_name__icontains=query))
    page = Paginator(users.order_by('-is_active', 'username'), 20).get_page(request.GET.get('page'))
    return render(request, 'visitors/accounts.html', {'page_obj': page, 'query': query})


@administrator_required
@require_http_methods(['GET', 'POST'])
def create_account_view(request):
    form = AccountCreateForm(request.POST if request.method == 'POST' else None)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, 'Account created. Share the assigned username and password with the authorized person privately.')
        return redirect('accounts')
    return render(request, 'visitors/management_form.html', {
        'form': form, 'title': 'Create account', 'description': 'Assign a personal account to an authorized school employee. Use the staff role for daily visitor desk work.',
        'submit_label': 'Create account', 'cancel_url': 'accounts',
    })


def manageable_account(pk):
    user = get_object_or_404(get_user_model(), pk=pk)
    if user.is_superuser:
        raise PermissionDenied('The initial system account is protected. Use a named administrator account for daily management.')
    return user


@administrator_required
@require_http_methods(['GET', 'POST'])
def edit_account_view(request, pk):
    user = manageable_account(pk)
    form = AccountEditForm(request.POST if request.method == 'POST' else None, instance=user, actor=request.user)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, 'Account details and role updated.')
        return redirect('accounts')
    return render(request, 'visitors/management_form.html', {
        'form': form, 'title': 'Edit account', 'description': f'Update the details and access for {user.username}.',
        'submit_label': 'Save account', 'cancel_url': 'accounts',
    })


@administrator_required
@require_http_methods(['GET', 'POST'])
def account_status_view(request, pk):
    user = manageable_account(pk)
    if user.pk == request.user.pk:
        raise PermissionDenied('You cannot deactivate your own account.')
    desired = 'deactivate' if user.is_active else 'activate'
    if request.method == 'POST':
        # An explicit action prevents a stale confirmation from toggling twice.
        action = request.POST.get('action')
        if action not in ('activate', 'deactivate'):
            messages.error(request, 'Choose a valid account action.')
            return redirect('accounts')
        user.is_active = action == 'activate'
        user.save(update_fields=['is_active'])
        messages.success(request, f'Account {action}d. Existing visitor records have been retained.')
        return redirect('accounts')
    return render(request, 'visitors/management_confirm.html', {
        'title': f'{desired.title()} account?', 'description': f'{user.username} will ' + ('lose access to VSLog. Their recorded visits will remain in history.' if user.is_active else 'be able to sign in to VSLog again.'),
        'submit_label': f'{desired.title()} account', 'action': desired, 'cancel_url': 'accounts',
    })


@administrator_required
@require_http_methods(['GET', 'POST'])
def account_password_view(request, pk):
    user = manageable_account(pk)
    form = AccountPasswordForm(user, request.POST if request.method == 'POST' else None)
    if request.method == 'POST' and form.is_valid():
        form.save()
        if user.pk == request.user.pk:
            update_session_auth_hash(request, user)
        messages.success(request, 'Password updated. Share the replacement password privately with the account owner.')
        return redirect('accounts')
    return render(request, 'visitors/management_form.html', {
        'form': form, 'title': 'Reset password', 'description': f'Set a replacement password for {user.username}. Other existing sessions for this account will need to sign in again.',
        'submit_label': 'Save password', 'cancel_url': 'accounts', 'confirmation_subject': user.username,
    })


@administrator_required
def offices_view(request):
    query = request.GET.get('q', '').strip()[:150]
    offices = Office.objects.annotate(visit_count=Count('visits'))
    if query:
        offices = offices.filter(Q(office_name__icontains=query) | Q(location__icontains=query))
    page = Paginator(offices.order_by('office_name'), 20).get_page(request.GET.get('page'))
    return render(request, 'visitors/offices.html', {'page_obj': page, 'query': query})


@administrator_required
@require_http_methods(['GET', 'POST'])
def office_form_view(request, pk=None):
    office = get_object_or_404(Office, pk=pk) if pk is not None else None
    form = OfficeForm(request.POST if request.method == 'POST' else None, instance=office)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, 'School office saved. It is available in the arrival destination list.')
        return redirect('offices')
    return render(request, 'visitors/management_form.html', {
        'form': form, 'title': 'Edit office' if office else 'Add office',
        'description': 'Maintain the school destinations staff can select when recording an arrival.',
        'submit_label': 'Save office', 'cancel_url': 'offices',
    })


@administrator_required
@require_http_methods(['GET', 'POST'])
def delete_office_view(request, pk):
    office = get_object_or_404(Office, pk=pk)
    if request.method == 'POST':
        try:
            office.delete()
        except ProtectedError:
            messages.error(request, 'This office has recorded visits and cannot be removed. You can edit its details instead.')
        else:
            messages.success(request, 'Unused office removed.')
        return redirect('offices')
    return render(request, 'visitors/management_confirm.html', {
        'title': 'Remove unused office?', 'description': f'Remove {office.office_name} from the destination list? Offices with recorded visits are preserved.',
        'submit_label': 'Remove office', 'cancel_url': 'offices',
    })
