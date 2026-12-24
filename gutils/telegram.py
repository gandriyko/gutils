# -*- coding: utf-8 -*-
"""Alerts for the site owner that do not depend on the mail server."""
import hashlib
import logging
import os
import time
import traceback

from django.conf import settings
from django.core.cache import cache
from django.http import HttpResponse
from django.shortcuts import render
from django.utils.html import escape

logger = logging.getLogger(__name__)
_sent = {}  # cache key -> time, used while the cache is down


def _has_no_token(record):
    token = getattr(settings, 'TELEGRAM_BOT_TOKEN', '')
    return not token or str(token) not in record.getMessage()


# At the DEBUG level urllib3 logs the path of every request, and the path contains the token.
logging.getLogger('urllib3.connectionpool').addFilter(_has_no_token)


def get_sitename():
    """Return the name that tells apart the alerts of the sites with one bot and chat."""
    for name in ('GUTILS_TELEGRAM_SITENAME', 'DOMAIN', 'SITENAME'):
        value = getattr(settings, name, '')
        if value:
            return value
    return 'Site'


def _get_cache_key(key):
    # Sites can share one cache. The hash makes the key valid for memcached: short, ASCII, no spaces.
    return 'telegram-alert-%s' % hashlib.md5(f'{get_sitename()}\n{key}'.encode()).hexdigest()


def is_repeated(key, cooldown):
    """Return True if an alert with this key was sent during the cooldown."""
    cache_key = _get_cache_key(key)
    try:
        if cache.add(cache_key, 1, cooldown):
            return False
        if cache.get(cache_key):
            return True
    except Exception:
        pass
    # The cache is down: it raises, or ignores errors and stores nothing.
    now = time.monotonic()
    if cache_key in _sent and now - _sent[cache_key] < cooldown:
        return True
    _sent[cache_key] = now
    return False


def forget(key):
    """Allow the next alert with this key before the cooldown ends."""
    cache_key = _get_cache_key(key)
    _sent.pop(cache_key, None)
    try:
        cache.delete(cache_key)
    except Exception:
        pass


def describe_exception(exception):
    """
    Return the type and the place of the exception: "ValueError, shop/apps/x.py:10".
    The place is the last frame inside BASE_DIR, or the last frame if there is none.
    The exception text is left out: it can contain personal data.
    """
    frames = traceback.extract_tb(exception.__traceback__)
    if not frames:
        return type(exception).__name__
    base = getattr(settings, 'BASE_DIR', None)
    base = os.path.join(os.path.abspath(str(base)), '') if base else ''
    own = [f for f in frames if f.filename.startswith(base) and 'site-packages' not in f.filename]
    frame = (own or frames)[-1]
    filename = frame.filename
    if filename.startswith(base):
        filename = filename[len(base):]
    return f'{type(exception).__name__}, {filename}:{frame.lineno}'


def send_alert(text, key=None, cooldown=3600):
    """
    Send "<site>: <text>" to the owner's Telegram chat and return True on success. Never raises.
    The site name is from get_sitename(): do not put it into text.
    Alerts with the same key are sent at most once per cooldown (seconds).
    Do nothing if TELEGRAM_BOT_TOKEN or TELEGRAM_CHAT_ID is not set.
    Do not put email addresses, passwords or message contents into text.
    """
    token = getattr(settings, 'TELEGRAM_BOT_TOKEN', '')
    chat_id = getattr(settings, 'TELEGRAM_CHAT_ID', '')
    if not token or not chat_id:
        return False
    try:
        import requests  # not a dependency of gutils: only sending needs it
        if key and is_repeated(key, cooldown):
            return False
        response = requests.post(f'https://api.telegram.org/bot{token}/sendMessage',
                                 json={'chat_id': chat_id, 'text': f'{get_sitename()}: {text}'}, timeout=5)
        if response.status_code == 200:
            return True
        error = f'HTTP {response.status_code}'
        if key:
            forget(key)
    except Exception as e:
        # The exception text contains the URL with the token: log only its type.
        error = type(e).__name__
    logger.error('Telegram alert is not sent: %s', error)
    return False


def _describe_page(request):
    """Return "GET https://shop.com/uk/". One site can have several domains, so the host is from the request."""
    # The query string is left out: it can contain tokens and personal data.
    # "django.server" passes a socket as the request, it has no path.
    if not hasattr(request, 'path'):
        return '-'
    try:
        host = f'{request.scheme}://{request.get_host()}'
    except Exception:  # the host is not in ALLOWED_HOSTS
        host = ''
    return f'{request.method} {host}{request.path}'


class TelegramHandler(logging.Handler):
    """Report server errors that Django logs to "django.request"."""

    def emit(self, record):
        if record.name == logger.name:
            return  # a report about a failed alert would fail too, without end
        try:
            exception = record.exc_info[1] if record.exc_info else None
            if exception:
                error = describe_exception(exception)
            elif hasattr(record, 'status_code'):
                error = f'HTTP {record.status_code}'
            else:
                # The message is left out: it can contain personal data.
                error = f'{record.levelname}, {record.name}:{record.lineno}'
            page = _describe_page(getattr(record, 'request', None))
            key = hashlib.md5((error if exception else error + page).encode()).hexdigest()
            send_alert(f'помилка на сайті. {error}\nСторінка: {page}', key=f'error-{key}')
        except Exception:
            self.handleError(record)


def render_error500(request, template_name='500.html', context=None, title='Server Error (500)', text=''):
    """
    Render the template of the 500 page. If that raises, log it and return a plain
    HTML page with title and text, which needs no templates and no database.

    Use it in handler500. The template often reads the database, so it can fail for
    the same reason as the page. If handler500 raises, Django does not log the first
    error to "django.request" and nobody gets an alert.
    """
    try:
        return render(request, template_name, context, status=500)
    except Exception:
        logger.exception('The error page is not rendered')
    title, text = escape(title), escape(text)
    return HttpResponse(f'<!DOCTYPE html><html><head><meta charset="utf-8"><title>{title}</title></head>'
                        f'<body><h1>{title}</h1><p>{text}</p></body></html>', status=500)
