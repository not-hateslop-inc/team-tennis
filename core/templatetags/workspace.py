from django import template

register = template.Library()


@register.filter
def krw(value):
    return '미기록' if value is None or value == '' else f'{value:,} 원'
