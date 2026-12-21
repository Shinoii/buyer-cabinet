from decimal import Decimal

from django import template

register = template.Library()


@register.filter
def kopecks_input(value):
    if value in (None, ""):
        return ""
    return format(Decimal(value) / Decimal("100"), ".2f")
