from django import template

register = template.Library()


@register.simple_tag(takes_context=True)
def page_query(context, page):
    params = context['request'].GET.copy()
    params['page'] = page
    return '?' + params.urlencode()


@register.filter
def field_control(field):
    attrs = {}
    if getattr(field.field.widget, 'input_type', None) == 'password':
        attrs['data-sensitive'] = 'true'
    if field.errors:
        attrs['class'] = field.field.widget.attrs.get('class', 'form-control') + ' is-invalid'
        attrs['aria-invalid'] = 'true'
        attrs['aria-describedby'] = field.auto_id + '_error'
    return field.as_widget(attrs=attrs)
