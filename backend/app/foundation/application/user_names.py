"""The sole tenant-user display rule. Stored Arabic names are never overwritten."""
from app.core.request_language import current_lang


def display_name(user, lang=None):
    return (getattr(user, 'full_name_en', None) or user.full_name) if (lang or current_lang()) == 'en' else user.full_name
