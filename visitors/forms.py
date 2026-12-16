import re

from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import UserCreationForm, SetPasswordForm
from django.db.models import Q, Value
from django.db.models.functions import Concat

from .models import Office, Visit, Visitor
from .utils import normalize_contact


class BootstrapForm(forms.Form):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs['class'] = 'form-select' if isinstance(field.widget, forms.Select) else 'form-control'


class RegistrationForm(BootstrapForm):
    visitor = forms.ModelChoiceField(queryset=Visitor.objects.all(), required=False, widget=forms.HiddenInput)
    first_name = forms.CharField(max_length=100)
    last_name = forms.CharField(max_length=100)
    contact_number = forms.CharField(max_length=20)
    address = forms.CharField(widget=forms.Textarea(attrs={'rows': 2}))
    visitor_type = forms.ChoiceField(choices=[('', 'Select visitor type'), *Visitor.VISITOR_TYPES])
    visitor_type_other = forms.CharField(label='Specify visitor type', max_length=100, required=False,
                                         widget=forms.TextInput(attrs={'placeholder': 'For example, Researcher'}))
    purpose = forms.CharField(widget=forms.Textarea(attrs={'rows': 2}))
    office = forms.ModelChoiceField(label='Destination', queryset=Office.objects.order_by('office_name'), empty_label='Select destination')
    person_to_visit = forms.CharField(max_length=150, required=False)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        hints = {
            'first_name': {'autocomplete': 'given-name'},
            'last_name': {'autocomplete': 'family-name'},
            'contact_number': {'autocomplete': 'tel', 'inputmode': 'tel', 'placeholder': '09xx xxx xxxx or +63...'},
            'address': {'autocomplete': 'street-address'},
            'purpose': {'placeholder': 'Reason for this visit'},
            'person_to_visit': {'placeholder': 'Name of the person to visit'},
        }
        for name, attrs in hints.items():
            self.fields[name].widget.attrs.update(attrs)

    def clean(self):
        data = super().clean()
        if data.get('visitor_type') == 'Other':
            if not data.get('visitor_type_other') and 'visitor_type_other' not in self.errors:
                self.add_error('visitor_type_other', 'Please specify the visitor type.')
        else:
            data['visitor_type_other'] = ''
        return data

    def clean_contact_number(self):
        value = self.cleaned_data['contact_number']
        if not re.fullmatch(r'\+?[0-9 ()-]+', value) or not 7 <= len(re.sub(r'\D', '', value)) <= 15:
            raise forms.ValidationError('Enter a contact number containing 7 to 15 digits.')
        return normalize_contact(value)

    @property
    def profile_fields(self):
        return [self[name] for name in ('first_name', 'last_name', 'contact_number', 'visitor_type', 'visitor_type_other', 'address')]

    @property
    def visit_fields(self):
        return [self[name] for name in ('purpose', 'office', 'person_to_visit')]


class VisitorProfileForm(RegistrationForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name in ('visitor', 'purpose', 'office', 'person_to_visit'):
            self.fields.pop(name)


class VisitFilterForm(BootstrapForm):
    def __init__(self, *args, active_only=False, **kwargs):
        super().__init__(*args, **kwargs)
        if active_only:
            self.fields.pop('status')
            self.fields.pop('departure_date')

    q = forms.CharField(label='Search', required=False, max_length=200,
                        widget=forms.TextInput(attrs={'placeholder': 'Name, contact, purpose or person'}))
    status = forms.ChoiceField(required=False, choices=[('', 'All statuses'), *Visit.STATUS_CHOICES])
    visitor_type = forms.ChoiceField(required=False, choices=[('', 'All visitor types'), *Visitor.VISITOR_TYPES])
    office = forms.ModelChoiceField(required=False, queryset=Office.objects.order_by('office_name'), empty_label='All destinations')
    date_from = forms.DateField(required=False, label='Arrival date from', widget=forms.DateInput(attrs={'type': 'date'}))
    date_to = forms.DateField(required=False, label='Arrival date to', widget=forms.DateInput(attrs={'type': 'date'}))

    departure_date = forms.DateField(required=False, label='Departure date', widget=forms.DateInput(attrs={'type': 'date'}))

    def clean(self):
        data = super().clean()
        if data.get('date_from') and data.get('date_to') and data['date_from'] > data['date_to']:
            raise forms.ValidationError('The start date must be on or before the end date.')
        return data

    def filter(self, visits):
        if not self.is_valid():
            return visits.none()
        data = self.cleaned_data
        if data['q']:
            query = data['q']
            criteria = (Q(full_name__icontains=query) | Q(contact_number__icontains=query) |
                        Q(purpose__icontains=query) | Q(person_to_visit__icontains=query))
            normalized = normalize_contact(query)
            if normalized and normalized != '+':
                criteria |= Q(contact_number=normalized)
            visits = visits.annotate(full_name=Concat('first_name', Value(' '), 'last_name')).filter(criteria)
        for field in ('status', 'office'):
            if data.get(field):
                visits = visits.filter(**{field: data[field]})
        if data['visitor_type']:
            visits = visits.filter(visitor_type=data['visitor_type'])
        if data['date_from']:
            visits = visits.filter(time_in__date__gte=data['date_from'])
        if data['date_to']:
            visits = visits.filter(time_in__date__lte=data['date_to'])
        if data.get('departure_date'):
            visits = visits.filter(time_out__date=data['departure_date'])
        return visits


ACCOUNT_ROLES = [('STAFF', 'Security personnel / Authorized staff'), ('ADMIN', 'Administrator')]


def style_management_fields(form):
    for field in form.fields.values():
        field.widget.attrs['class'] = 'form-select' if isinstance(field.widget, forms.Select) else 'form-control'


class AccountCreateForm(UserCreationForm):
    role = forms.ChoiceField(choices=ACCOUNT_ROLES, initial='STAFF', help_text='Staff handle daily visits. Administrators also manage accounts, offices and analytics.')

    class Meta(UserCreationForm.Meta):
        model = get_user_model()
        fields = ('username', 'first_name', 'last_name', 'email', 'role')

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        style_management_fields(self)

    def save(self, commit=True):
        user = super().save(commit=False)
        user.is_staff = self.cleaned_data['role'] == 'ADMIN'
        user.is_superuser = False
        if commit:
            user.save()
        return user


class AccountEditForm(forms.ModelForm):
    role = forms.ChoiceField(choices=ACCOUNT_ROLES)

    class Meta:
        model = get_user_model()
        fields = ('username', 'first_name', 'last_name', 'email', 'role')

    def __init__(self, *args, actor=None, **kwargs):
        self.actor = actor
        super().__init__(*args, **kwargs)
        self.initial['role'] = 'ADMIN' if self.instance.is_staff else 'STAFF'
        style_management_fields(self)

    def clean_role(self):
        role = self.cleaned_data['role']
        if self.actor and self.instance.pk == self.actor.pk and role != 'ADMIN':
            raise forms.ValidationError('Keep your administrator role. Ask another administrator to change your access.')
        return role

    def save(self, commit=True):
        user = super().save(commit=False)
        user.is_staff = self.cleaned_data['role'] == 'ADMIN'
        if commit:
            user.save()
        return user


class AccountPasswordForm(SetPasswordForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        style_management_fields(self)


class OfficeForm(forms.ModelForm):
    class Meta:
        model = Office
        fields = ('office_name', 'location')
        labels = {'office_name': 'Office name', 'location': 'Building / location'}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        style_management_fields(self)

    def clean_office_name(self):
        name = self.cleaned_data['office_name']
        if Office.objects.filter(office_name__iexact=name).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError('An office with this name already exists.')
        return name
