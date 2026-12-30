from django import template

register = template.Library()


@register.filter
def dict_get(d, k):
    try:
        return d.get(k)
    except AttributeError:
        return None


@register.simple_tag
def money(amount):
    from articles.donations import symbol

    try:
        v = float(amount)
        return f"{symbol()}{v:,.3f}" if 0 < v < 1 else f"{symbol()}{v:,.2f}"
    except (TypeError, ValueError):
        return f"{symbol()}0.00"


@register.filter
def pct(value, peak):
    try:
        return max(2, int(100 * float(value) / float(peak))) if float(value) else 0
    except (TypeError, ValueError, ZeroDivisionError):
        return 0
