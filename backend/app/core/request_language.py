"""Request-local UI language, independent of tenant and of document language."""
from contextvars import ContextVar
from contextlib import contextmanager

_language = ContextVar('iorp_language', default='ar')


def current_lang():
    return _language.get()


@contextmanager
def language(lang):
    token = _language.set('en' if lang == 'en' else 'ar')
    try:
        yield
    finally:
        _language.reset(token)


class RequestLanguageMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope['type'] != 'http':
            return await self.app(scope, receive, send)
        headers = dict(scope.get('headers', []))
        supplied = headers.get(b'x-iorp-language', b'ar')
        token = _language.set('en' if supplied == b'en' else 'ar')
        try:
            await self.app(scope, receive, send)
        finally:
            _language.reset(token)
