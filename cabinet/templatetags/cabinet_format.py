from decimal import Decimal

from django import template

register = template.Library()


def _format_amount(value, *, show_kopecks=False):
    amount = Decimal(str(value or 0)) / Decimal("100")
    rendered = f"{amount:,.2f}" if show_kopecks else f"{amount:,.0f}"
    rendered = rendered.replace(",", " ").replace(".", ",")
    return f"{rendered} ₽"


@register.filter
def rubles(value):
    return _format_amount(value)


@register.filter
def rubles_full(value):
    return _format_amount(value, show_kopecks=True)


@register.filter
def russian_plural(value, forms):
    """Choose a Russian noun form from a comma-separated three-form string."""
    try:
        number = abs(int(value))
    except (TypeError, ValueError):
        return ""

    variants = [part.strip() for part in str(forms).split(",")]
    if len(variants) != 3:
        return ""

    last_two = number % 100
    last_one = number % 10
    if 11 <= last_two <= 14:
        return variants[2]
    if last_one == 1:
        return variants[0]
    if 2 <= last_one <= 4:
        return variants[1]
    return variants[2]
