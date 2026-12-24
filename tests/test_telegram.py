"""Run: python -m unittest tests/test_telegram.py"""
import logging
import os
import pathlib
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from types import SimpleNamespace
from unittest import mock

import django
import requests
from django.conf import settings

TOKEN = '123:secret-token'
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

if not settings.configured:
    settings.configure(
        ALLOWED_HOSTS=['*'],
        BASE_DIR=BASE_DIR,
        ROOT_URLCONF=__name__,
        SECRET_KEY='test',
        TEMPLATES=[{
            'BACKEND': 'django.template.backends.django.DjangoTemplates',
            'OPTIONS': {'loaders': [('django.template.loaders.locmem.Loader', {
                '500.html': 'Error page {{ code }}',
                'broken.html': '{{ fail }}',
            })]},
        }],
        # As in a project: Django imports the handler while it configures logging.
        LOGGING={
            'version': 1,
            'disable_existing_loggers': False,
            'filters': {'require_debug_false': {'()': 'django.utils.log.RequireDebugFalse'}},
            'handlers': {'telegram': {
                'level': 'ERROR',
                'filters': ['require_debug_false'],
                'class': 'gutils.telegram.TelegramHandler',
            }},
            'loggers': {'django.request': {'handlers': ['telegram'], 'level': 'ERROR', 'propagate': False}},
        },
    )
    django.setup()

from django.core.cache import cache  # noqa: E402
from django.test import Client, RequestFactory, SimpleTestCase, override_settings  # noqa: E402
from django.urls import path  # noqa: E402

from gutils import telegram  # noqa: E402
from gutils.telegram import TelegramHandler, describe_exception, render_error500, send_alert  # noqa: E402


def fail(*args, **kwargs):
    raise ValueError('secret text')


def handler500(request):
    return render_error500(request, request.GET.get('template', '500.html'), {'code': 500, 'fail': fail},
                           title='<Помилка>', text='Вибачте')


urlpatterns = [path('fail/', fail)]


class BrokenCache:
    add = get = delete = fail


class SilentCache:
    """A cache that ignores errors and stores nothing."""

    def add(self, *args):
        return False

    def get(self, *args):
        return None

    delete = get


@override_settings(TELEGRAM_BOT_TOKEN=TOKEN, TELEGRAM_CHAT_ID='42', SITENAME='Shop')
class TelegramTestCase(SimpleTestCase):

    def setUp(self):
        cache.clear()
        self.sent = []
        self.status_code = 200
        self.patch(telegram, '_sent', {})
        self.patch(requests, 'post', self.post)

    def patch(self, target, name, value):
        patcher = mock.patch.object(target, name, value)
        patcher.start()
        self.addCleanup(patcher.stop)

    def post(self, url, json, timeout):
        self.assertIn(TOKEN, url)
        self.assertEqual(json['chat_id'], '42')
        self.assertEqual(timeout, 5)
        self.sent.append(json['text'])
        return SimpleNamespace(status_code=self.status_code)


class SendAlertTest(TelegramTestCase):

    def test_cooldown(self):
        self.assertTrue(send_alert('one', key='a'))
        self.assertFalse(send_alert('two', key='a'))
        self.assertTrue(send_alert('three', key='b'))
        self.assertTrue(send_alert('four') and send_alert('five'))
        self.assertEqual(self.sent, ['one', 'three', 'four', 'five'])

    def test_off_with_empty_settings(self):
        for name in ('TELEGRAM_BOT_TOKEN', 'TELEGRAM_CHAT_ID'):
            with override_settings(**{name: ''}):
                self.assertFalse(send_alert('text'))
        self.assertEqual(self.sent, [])

    def test_off_without_settings(self):
        with override_settings():
            del settings.TELEGRAM_BOT_TOKEN, settings.TELEGRAM_CHAT_ID
            self.assertFalse(send_alert('text'))
        self.assertEqual(self.sent, [])

    def test_error_hides_token(self):
        def refuse(url, **kwargs):
            raise requests.ConnectionError(url)

        self.patch(requests, 'post', refuse)
        with self.assertLogs(level='DEBUG') as logs:
            self.assertFalse(send_alert('text', key='a'))
        self.assertIn('ConnectionError', str(logs.output))
        self.assertNotIn(TOKEN, str(logs.output))

    def test_missing_requests(self):
        with mock.patch.dict('sys.modules', requests=None), self.assertLogs('gutils.telegram'):
            self.assertFalse(send_alert('text'))

    def test_rejected_alert_can_be_repeated(self):
        self.status_code = 400
        with self.assertLogs('gutils.telegram') as logs:
            self.assertFalse(send_alert('text', key='a'))
        self.assertIn('HTTP 400', logs.output[0])
        self.status_code = 200
        self.assertTrue(send_alert('text', key='a'))

    def test_repeats_without_cache(self):
        for broken in (BrokenCache(), SilentCache()):
            with self.subTest(type(broken).__name__):
                telegram._sent.clear()
                self.sent.clear()
                with mock.patch.object(telegram, 'cache', broken):
                    self.assertTrue(send_alert('text', key='a'))
                    self.assertFalse(send_alert('text', key='a'))
                    telegram.forget('a')
                    self.assertTrue(send_alert('text', key='a'))


class RequestLogTest(SimpleTestCase):

    def test_urllib3_debug_log_hides_token(self):
        """Send a real request, but to a local server."""
        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                self.rfile.read(int(self.headers['Content-Length']))
                self.send_response(200)
                self.send_header('Content-Length', '0')
                self.end_headers()

            def log_message(self, *args):
                pass

        server = HTTPServer(('127.0.0.1', 0), Handler)
        self.addCleanup(server.server_close)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.shutdown)
        session = requests.Session()
        session.trust_env = False
        self.addCleanup(session.close)

        def post(url, **kwargs):
            local = f'http://127.0.0.1:{server.server_port}'
            return session.post(url.replace('https://api.telegram.org', local), **kwargs)

        with override_settings(TELEGRAM_BOT_TOKEN=TOKEN, TELEGRAM_CHAT_ID='42'), \
                mock.patch.object(requests, 'post', post), self.assertLogs(level='DEBUG') as logs:
            self.assertTrue(send_alert('text'))
        self.assertIn('urllib3.connectionpool', str(logs.output))
        self.assertNotIn(TOKEN, str(logs.output))


class DescribeExceptionTest(SimpleTestCase):

    def describe(self):
        try:
            fail()
        except ValueError as e:
            return describe_exception(e)

    def test_base_dir(self):
        for base in (BASE_DIR, BASE_DIR + os.sep, pathlib.Path(BASE_DIR), os.path.join(BASE_DIR, 'gutils', '..')):
            with self.subTest(base), override_settings(BASE_DIR=base):
                self.assertRegex(self.describe(), r'^ValueError, tests/test_telegram\.py:\d+$')

    def test_without_base_dir(self):
        with override_settings():
            del settings.BASE_DIR
            self.assertRegex(self.describe(), r'^ValueError, /.+/tests/test_telegram\.py:\d+$')

    def test_without_traceback(self):
        self.assertEqual(describe_exception(ValueError('secret text')), 'ValueError')


class TelegramHandlerTest(TelegramTestCase):

    def get(self, **params):
        return Client(raise_request_exception=False).get('/fail/', dict(params, token='secret-query'))

    def test_page_error_is_reported_once(self):
        for i in range(2):
            response = self.get()
            self.assertContains(response, 'Error page 500', status_code=500)
        self.assertEqual(len(self.sent), 1)
        self.assertRegex(self.sent[0], r'^Shop: помилка на сайті\. ValueError, tests/test_telegram\.py:\d+\n'
                                       r'Сторінка: GET /fail/$')

    def test_error_is_reported_when_error_page_fails(self):
        with self.assertLogs('gutils.telegram') as logs:
            response = self.get(template='broken.html')
        self.assertIn('The error page is not rendered', logs.output[0])
        self.assertContains(response, '<h1>&lt;Помилка&gt;</h1><p>Вибачте</p>', status_code=500)
        self.assertNotIn('secret', response.content.decode())
        self.assertEqual(len(self.sent), 1)
        self.assertNotIn('secret', self.sent[0])

    def test_telegram_outage_does_not_change_error_page(self):
        self.patch(requests, 'post', fail)
        with self.assertLogs('gutils.telegram'):
            self.assertContains(self.get(), 'Error page 500', status_code=500)

    def test_missing_page_is_not_reported(self):
        self.assertEqual(Client().get('/no-such-page/').status_code, 404)
        self.assertEqual(self.sent, [])

    def emit(self, name='test', **attrs):
        record = logging.LogRecord(name, logging.ERROR, __file__, 10, 'secret text', (), None)
        record.__dict__.update(attrs)
        TelegramHandler().handle(record)

    def test_sitename(self):
        with override_settings(GUTILS_TELEGRAM_SITENAME='Own'):
            self.emit(status_code=500)
        with override_settings():
            del settings.SITENAME
            self.emit(status_code=503)
        self.assertEqual(self.sent, ['Own: помилка на сайті. HTTP 500\nСторінка: -',
                                     'Site: помилка на сайті. HTTP 503\nСторінка: -'])

    def test_record_of_another_logger(self):
        self.emit(request=object())
        self.assertEqual(self.sent, ['Shop: помилка на сайті. ERROR, test:10\nСторінка: -'])

    def test_failed_alert_is_not_reported(self):
        """The handler can be on the root logger."""
        self.status_code = 400
        handler = TelegramHandler()
        telegram.logger.addHandler(handler)
        self.addCleanup(telegram.logger.removeHandler, handler)
        with mock.patch.object(telegram.logger, 'propagate', False):
            self.emit()
        self.assertEqual(len(self.sent), 1)


class RenderError500Test(SimpleTestCase):

    def test_missing_template(self):
        with self.assertLogs('gutils.telegram'):
            response = render_error500(RequestFactory().get('/'), 'no-such.html')
        self.assertContains(response, '<h1>Server Error (500)</h1>', status_code=500)


if __name__ == '__main__':
    unittest.main()
