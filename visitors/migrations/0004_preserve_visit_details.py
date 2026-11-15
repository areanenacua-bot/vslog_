from django.db import migrations, models
import django.db.models.deletion
import re


def preserve_existing_details(apps, schema_editor):
    Visit = apps.get_model('visitors', 'Visit')
    Visitor = apps.get_model('visitors', 'Visitor')
    alias = schema_editor.connection.alias
    fields = ('first_name', 'last_name', 'contact_number', 'address', 'visitor_type', 'visitor_type_other')
    # Existing visits can only retain the profile details available at migration time.
    for visit in Visit.objects.using(alias).select_related('visitor').iterator(chunk_size=500):
        Visit.objects.using(alias).filter(pk=visit.pk).update(**{
            field: getattr(visit.visitor, field) or '' for field in fields
        })
    for visitor in Visitor.objects.using(alias).iterator(chunk_size=500):
        value = visitor.contact_number
        digits = re.sub(r'\D', '', value)
        if len(digits) == 11 and digits.startswith('09'):
            digits = '63' + digits[1:]
        if len(digits) == 12 and digits.startswith('639'):
            value = '+' + digits
        else:
            value = ('+' if value.strip().startswith('+') else '') + digits
        Visitor.objects.using(alias).filter(pk=visitor.pk).update(contact_number=value)


class Migration(migrations.Migration):
    dependencies = [('visitors', '0003_visitor_visitor_type_other')]

    operations = [
        migrations.AddField(model_name='visit', name='first_name', field=models.CharField(max_length=100, editable=False, default=''), preserve_default=False),
        migrations.AddField(model_name='visit', name='last_name', field=models.CharField(max_length=100, editable=False, default=''), preserve_default=False),
        migrations.AddField(model_name='visit', name='contact_number', field=models.CharField(max_length=20, editable=False, default=''), preserve_default=False),
        migrations.AddField(model_name='visit', name='address', field=models.TextField(blank=True, editable=False, default=''), preserve_default=False),
        migrations.AddField(model_name='visit', name='visitor_type', field=models.CharField(max_length=50, editable=False, default='', choices=[('Parent/Guardian', 'Parent/Guardian'), ('Alumni', 'Alumni'), ('Delivery Personnel', 'Delivery Personnel'), ('Contractor', 'Contractor'), ('Government Personnel', 'Government Personnel'), ('Guest', 'Guest'), ('Other', 'Other')]), preserve_default=False),
        migrations.AddField(model_name='visit', name='visitor_type_other', field=models.CharField(max_length=100, blank=True, editable=False, default=''), preserve_default=False),
        migrations.AlterField(model_name='visit', name='recorded_by', field=models.ForeignKey(to='auth.user', null=True, blank=True, on_delete=django.db.models.deletion.PROTECT)),
        migrations.RunPython(preserve_existing_details, migrations.RunPython.noop),
    ]
