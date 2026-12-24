from types import SimpleNamespace
from unittest import mock

from django.conf import settings
from django.contrib.auth.models import Group
from django.core.cache import cache
from django.db.models import Q
from django.forms import ValidationError
from django.http import HttpResponse, StreamingHttpResponse
from django.template.loader import render_to_string
from django.template.response import TemplateResponse
from django.test import RequestFactory, SimpleTestCase, override_settings

from gutils.dates import year_filter
from gutils.decorators import duplicate_protection
from gutils.shortcuts import get_ip, get_next_url
from gutils.systems import clear_template_cache, smart_download
from gutils.validators import validate_phone
from gutils.views import ItemDetailView


@override_settings(DOMAIN='shop.com', ALLOWED_HOSTS=['shop.com', 'www.shop.com'])
class GetNextUrlTest(SimpleTestCase):
    GOOD = {
        '/a/?b=1#c': '/a/?b=1#c',
        'a/b/': 'a/b/',
        '?page=2': '?page=2',
        '/login/?next=http://shop.com/a/': '/login/?next=http://shop.com/a/',
        'http://shop.com/a/?b=1#c': '/a/?b=1#c',
        'http://www.shop.com/a/?b=1': '/a/?b=1',
        'https://www.shop.com/a/': '/a/',
        # Another host of the same project: the path alone would open the wrong site.
        'https://shop.com/a/': 'https://shop.com/a/',
    }
    BAD = [
        'http://evil.com/', 'https://evil.com/', '//evil.com/', '///evil.com/', r'\\evil.com', r'/\evil.com',
        'http:evil.com', 'http:///evil.com', 'javascript:alert(1)', 'data:text/html,x', 'ftp://shop.com/',
        'http://shop.com.evil.com/', 'http://shop.com@evil.com/', 'http://evil.com/http://shop.com/',
        'http://shop.com//evil.com/', 'https://www.shop.com//evil.com/', r'http://shop.com/\evil.com',
        'http://shop.com///evil.com/', ' //evil.com/', '\x00//evil.com', 'http://[evil.com/',
        'http://shop.com', 'http://www.shop.com',
    ]

    def requests(self, url):
        factory = RequestFactory(HTTP_HOST='www.shop.com')
        return {
            'POST': factory.post('/page/', {'next': url}),
            'GET': factory.get('/page/', {'next': url}),
            'referer': factory.get('/page/', HTTP_REFERER=url),
        }

    def check(self, url, expected):
        for source, request in self.requests(url).items():
            with self.subTest(source=source, url=url):
                self.assertEqual(get_next_url(request, '/default/'), expected)

    def test_same_site(self):
        for url, expected in self.GOOD.items():
            self.check(url, expected)

    def test_other_site(self):
        for url in self.BAD:
            self.check(url, '/default/')

    def test_this_page(self):
        for url in ('/page/', 'http://shop.com/page/', 'https://www.shop.com/page/'):
            request = RequestFactory(HTTP_HOST='www.shop.com').get('/page/', HTTP_REFERER=url)
            self.assertEqual(get_next_url(request, '/default/'), '/default/')

    def test_without_domain(self):
        with override_settings():
            del settings.DOMAIN
            self.check('https://www.shop.com/a/', '/a/')
            self.check('/a/', '/a/')
            self.check('http://shop.com/a/', '/default/')

    def test_wrong_host_header(self):
        """The context processor also runs for the page of the 400 error."""
        request = RequestFactory(HTTP_HOST='evil.com').get('/page/', {'next': 'http://evil.com/'})
        self.assertEqual(get_next_url(request), '/')
        request = RequestFactory(HTTP_HOST='evil.com').get('/page/', {'next': '/a/'})
        self.assertEqual(get_next_url(request), '/a/')


@mock.patch('time.sleep', lambda seconds: None)
class DuplicateProtectionTest(SimpleTestCase):

    def setUp(self):
        cache.clear()
        self.calls = 0

    def post(self, view, data=None, session='s1'):
        def counted(request):
            self.calls += 1
            return view(request)

        request = RequestFactory().post('/pay/', data or {'sum': '5'})
        request.user = SimpleNamespace(pk=None)
        if session:
            request.COOKIES[settings.SESSION_COOKIE_NAME] = session
        with override_settings(REMOTE_ADDR='REMOTE_ADDR'):
            return duplicate_protection(counted)(request)

    def view(self, request):
        response = HttpResponse('Оплачено'.encode(), status=201, content_type='text/plain; charset=utf-8')
        response['Location'] = '/done/'
        response.set_cookie('sessionid', 'secret')
        return response

    def test_repeat_returns_the_response(self):
        first, second = self.post(self.view), self.post(self.view)
        self.assertEqual(self.calls, 1)
        self.assertEqual(second.content, first.content)
        self.assertEqual(second.status_code, 201)
        self.assertEqual(second['Location'], '/done/')
        self.assertEqual(second['Content-Type'], 'text/plain; charset=utf-8')

    def test_cookies_are_not_repeated(self):
        """Without a session cookie two people with one IP address look the same."""
        self.post(self.view, session=None)
        second = self.post(self.view, session=None)
        self.assertEqual(second.status_code, 201)
        self.assertFalse(second.cookies)

    def test_response_is_not_given_to_another_request(self):
        self.post(self.view)
        for kwargs in ({'session': 's2'}, {'data': {'sum': '6'}}):
            with self.subTest(kwargs):
                self.assertEqual(self.post(self.view, **kwargs).content, b'Duplication error')
        self.assertEqual(self.calls, 1)

    def test_template_response(self):
        def view(request):
            return TemplateResponse(request, '500.html', {'code': 7})

        self.post(view).render()
        self.assertEqual(self.post(view).content, b'Error page 7')

    def test_streaming_response(self):
        def view(request):
            return StreamingHttpResponse([b'a', b'b'])

        self.assertEqual(b''.join(self.post(view)), b'ab')
        self.assertEqual(self.post(view).content, b'Duplication error')
        self.assertEqual(self.calls, 1)


class DetailTemplateNamesTest(SimpleTestCase):

    def names(self, **kwargs):
        view = ItemDetailView()
        view.object = Group()
        with override_settings(**kwargs):
            return view.get_template_names()

    def test_names(self):
        self.assertEqual(self.names(), ['gutils/group_detail.html', 'gutilsgroup_detail.html'])
        # The projects have "shop/" in the setting because of the missing slash.
        self.assertEqual(self.names(GUTILS_TEMPLATE_PREFIX='shop/'), ['shop/group_detail.html'])
        self.assertEqual(self.names(GUTILS_TEMPLATE_PREFIX=''), ['group_detail.html'])


class YearFilterTest(SimpleTestCase):

    def test_years(self):
        self.assertEqual(year_filter('year', 2000, 2005), Q(year__gte=2000, year__lte=2005))
        self.assertEqual(year_filter('year', 2000, None), Q(year__gte=2000))
        self.assertEqual(year_filter('year', None, 2005), Q(year__lte=2005))
        self.assertEqual(year_filter('year', None, None), Q())


class ClearTemplateCacheTest(SimpleTestCase):

    def check(self):
        self.assertEqual(render_to_string('fragment.html', {'text': 'old'}), 'old')
        self.assertEqual(render_to_string('fragment.html', {'text': 'new'}), 'old')
        clear_template_cache('menu', 7, 'a b')
        self.assertEqual(render_to_string('fragment.html', {'text': 'new'}), 'new')

    def test_default_cache(self):
        cache.clear()
        self.check()

    def test_template_fragments_cache(self):
        backend = 'django.core.cache.backends.locmem.LocMemCache'
        with override_settings(CACHES={name: {'BACKEND': backend, 'LOCATION': name}
                                       for name in ('default', 'template_fragments')}):
            self.check()


class SmartDownloadTest(SimpleTestCase):

    def test_data(self):
        response = SimpleNamespace(content=b'\xff\x00', headers={})
        with mock.patch('requests.session') as session:
            session.return_value.get.return_value = response
            self.assertEqual(smart_download('http://example.com/a.xls').data, b'\xff\x00')
        with mock.patch('gutils.systems.download_ftp', return_value=b'\xff'):
            self.assertEqual(smart_download('ftp://a:b@example.com/a.xls').data, b'\xff')


class MissingSettingsTest(SimpleTestCase):

    def test_get_ip(self):
        request = RequestFactory().get('/', REMOTE_ADDR='10.0.0.1', HTTP_X_FORWARDED_FOR='6.6.6.6',
                                       HTTP_X_REAL_IP='10.0.0.2')
        self.assertEqual(get_ip(request), '10.0.0.1')
        with override_settings(REMOTE_ADDR='HTTP_X_REAL_IP'):
            self.assertEqual(get_ip(request), '10.0.0.2')

    def test_validate_phone(self):
        self.assertEqual(validate_phone('380501234567'), '380501234567')
        with override_settings(GUTILS_ALLOWED_PHONES=[38067]), self.assertRaises(ValidationError):
            validate_phone('380501234567')
