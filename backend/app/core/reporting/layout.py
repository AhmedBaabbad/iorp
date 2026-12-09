import base64
import re
from decimal import Decimal
from pathlib import Path
from jinja2 import Environment, FileSystemLoader, select_autoescape

ROOT = Path(__file__).parent
# A quantity, amount or percentage, optionally with a unit ("1,250.500 kg", "93.33", "12 %"): aligned as a number.
NUMERIC = re.compile(r'^[-+]?\d[\d,]*(\.\d+)?(\s?%|\s[A-Za-z]{1,6})?$')


def as_entered(value):
    """Every printed value passes here: a decimal prints as entered (5.000 -> 5, 0.350 -> 0.35), never with the
    column's padding. Money is formatted to two places by its builder before it reaches a template, so it is text here."""
    if isinstance(value, Decimal) and value.is_finite():
        return format(value.normalize(), 'f')
    if isinstance(value, float) and value.is_integer():
        return int(value)
    return value


def is_numeric(value):
    return bool(NUMERIC.match(str(value).strip())) if value is not None else False


def render_layout(context, template_roots, templates=('base.html', 'header.html', 'footer.html')):
    environment = Environment(loader=FileSystemLoader([ROOT / 'templates', *template_roots]), autoescape=select_autoescape(['html']),
                              finalize=as_entered)
    environment.tests['numeric'] = is_numeric
    environment.tests['spec_range'] = lambda value: bool(re.search(r'\d\s*\u2013\s*[+-]?\d', str(value)))
    fonts = ''.join("@font-face{font-family:'%s';src:url(data:font/ttf;base64,%s) format('truetype');font-weight:100 900;}" %
                    (family, base64.b64encode((ROOT / 'assets/fonts' / filename).read_bytes()).decode())
                    for family, filename in [('Noto Naskh Arabic', 'NotoNaskhArabic.ttf'), ('Noto Sans', 'NotoSans.ttf')])
    css = (ROOT / 'assets/print.css').read_text(encoding='utf-8')
    orientation = context.get('orientation') or getattr(context.get('data'), 'orientation', None)
    if orientation:
        css += '@page{size:A4 ' + ('landscape' if orientation == 'landscape' else 'portrait') + ';}'
    # CSS is exclusively trusted packaged content; no user CSS is inserted here.
    from markupsafe import Markup
    context = dict(context, css=Markup(fonts + css), chrome_css=Markup(css + 'body{width:100%;padding:0 36px}'))
    return tuple(environment.get_template(name).render(**context) for name in templates)
