"""Numeric specification values shared by all modules. No persistence or HTTP."""
import re
from decimal import Decimal, InvalidOperation


class SpecificationValueError(ValueError):
    def __init__(self, code):
        super().__init__(code)
        self.code = code


def finite_number(value):
    if isinstance(value, bool) or not isinstance(value, (int, float, Decimal)):
        raise SpecificationValueError('SPEC_RANGE_NUMBER')
    number = Decimal(str(value))
    if not number.is_finite():
        raise SpecificationValueError('SPEC_RANGE_NUMBER')
    return number


def normalize_numeric(value, allows_range=False):
    if not isinstance(value, dict):
        finite_number(value)
        return value
    if not allows_range:
        raise SpecificationValueError('SPEC_RANGE_NOT_ALLOWED')
    if set(value) != {'min', 'max'}:
        raise SpecificationValueError('SPEC_RANGE_SHAPE')
    low, high = finite_number(value['min']), finite_number(value['max'])
    if low > high:
        raise SpecificationValueError('SPEC_RANGE_REVERSED')
    return value['min'] if low == high else dict(min=value['min'], max=value['max'])


def numeric_bounds(value):
    """Sorting/quality also read legacy numeric strings; invalid values return None."""
    try:
        if isinstance(value, dict):
            normalize_numeric(value, True)
            return finite_number(value['min']), finite_number(value['max'])
        if isinstance(value, bool) or value is None:
            return None
        number = Decimal(str(value).strip())
        return (number, number) if number.is_finite() else None
    except (ValueError, InvalidOperation, TypeError):
        return None


def _plain(value):
    """A number as entered: 5.000 -> 5, 0.350 -> 0.35, 5.25 stays; text stays as typed."""
    if isinstance(value, bool):
        return str(value)
    try:
        number = Decimal(str(value).strip()) if isinstance(value, (int, float, Decimal, str)) else None
    except (InvalidOperation, ValueError):
        number = None
    if number is None or not number.is_finite() or (isinstance(value, str) and not re.fullmatch(r'-?\d+(\.\d+)?', value.strip())):
        return str(value)
    return format(number.normalize(), 'f')


def format_spec_value(value, unit=None, lang='en'):
    """Scalar values keep their old spelling; range endpoints share decimal precision."""
    if isinstance(value, dict) and set(value) == {'min', 'max'} and (bounds := numeric_bounds(value)):
        low, high = bounds
        # A range keeps one shared precision for both ends (0.55 – 0.60, SPEC-RANGE display rule); a single value prints as entered.
        places = max(0, -low.as_tuple().exponent, -high.as_tuple().exponent)
        text = f'{low:.{places}f} – {high:.{places}f}' if low != high else _plain(low)
    elif isinstance(value, dict):
        text = '; '.join(f'{key}: {format_spec_value(item, lang=lang)}' for key, item in value.items())
    elif isinstance(value, list):
        text = ', '.join(format_spec_value(item, lang=lang) for item in value)
    else:
        text = '' if value is None else _plain(value)
    if text and unit:
        from app.core.units import unit_label
        text += ' ' + unit_label(unit, lang)
    return text


def thickness_value(minimum, maximum=None):
    def number(value):
        decimal = finite_number(Decimal(str(value)))
        return int(decimal) if decimal == decimal.to_integral_value() else float(decimal)
    if minimum is None:
        return None
    if maximum is None or minimum == maximum:
        return number(minimum)
    return {'min': number(minimum), 'max': number(maximum)}
