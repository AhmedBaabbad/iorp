"""Specification keys are named only by the product catalogue (master data): no module keeps its own list of names."""
import pathlib
import re

from app.core.interfaces.product_catalog import PropertyInfo, spec_choice, spec_label
from app.quality.reporting.builders import spec_text

THICKNESS = PropertyInfo('thickness', 'السماكة', 'Thickness', 'number', 'mm')
COLOR = PropertyInfo('color', 'اللون', 'Color', 'choice', None, (('black', 'أسود', 'Black'),))


def test_names_and_choices_come_from_the_catalogue():
    catalog = {'thickness': THICKNESS, 'color': COLOR}
    assert spec_label('thickness', 'ar', catalog=catalog) == 'السماكة'
    assert spec_label('thickness', 'en', catalog=catalog) == 'Thickness'
    assert spec_choice(COLOR, 'black', 'ar') == 'أسود'
    assert spec_text({'thickness': 0.5, 'color': 'black'}, 'ar', catalog) == 'السماكة: 0.5 · اللون: أسود'
    # A key no product defines is shown as stored: there is no other dictionary of names to fall back on.
    assert spec_label('legacy_key', 'ar', catalog=catalog) == 'legacy_key'


def test_the_own_product_wins_over_the_catalogue():
    own = {'thickness': PropertyInfo('thickness', 'سماكة الشريط', 'Strap thickness', 'number')}
    assert spec_label('thickness', 'ar', own, {'thickness': THICKNESS}) == 'سماكة الشريط'


def test_no_module_keeps_a_dictionary_of_specification_names():
    app = pathlib.Path(__file__).resolve().parents[2] / 'app'
    pattern = re.compile(r"""^\s*SPEC_(NAMES|LABELS)\s*=""", re.M)
    offenders = [str(p.relative_to(app)) for p in app.rglob('*.py') if pattern.search(p.read_text(encoding='utf8'))]
    assert offenders == []
