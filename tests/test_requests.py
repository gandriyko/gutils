"""Values from the request that views trust: addresses to go to and the address of the visitor."""
from types import SimpleNamespace
from unittest import mock
from urllib.parse import parse_qs, urlsplit

from django.contrib.auth.models import AnonymousUser, Group
from django.http import HttpResponse
from django.test import RequestFactory, SimpleTestCase, override_settings
from django.views.generic import View

from gutils import shortcuts
from gutils.admin.views import ItemDeleteView
from gutils.middleware import XRealIPMiddleware
from gutils.shortcuts import get_ip, get_referer
from gutils.views import AdminItemDeleteView, AdminListView, EditFormMixin, LoggedUserMixin, PermissionMixin

FOREIGN = ['http://evil.com/', 'https://evil.com/', '//evil.com/', '///evil.com/', r'/\evil.com', r'\\evil.com',
           'javascript:alert(1)', 'http://shop.com//evil.com/', 'http://shop.com@evil.com/', 'http://[evil.com/']
OWN = {'/a/?b=1': '/a/?b=1', 'a/': 'a/', 'http://shop.com/a/?b=1': '/a/?b=1', 'https://shop.com/a/': '/a/'}


@override_settings(DOMAIN='shop.com', ALLOWED_HOSTS=['shop.com'], LOGIN_URL='/login/')
class NextTest(SimpleTestCase):

    def request(self, method='post', path='/page/', data=None, **meta):
        request = getattr(RequestFactory(HTTP_HOST='shop.com'), method)(path, data or {}, **meta)
        request.is_popup = False
        request.user = AnonymousUser()
        return request

    def check(self, get_url, default):
        for url, expected in list(OWN.items()) + [(url, default) for url in FOREIGN + ['']]:
            with self.subTest(url):
                self.assertEqual(get_url(url), expected)

    def test_edit_form(self):
        class EditView(EditFormMixin):
            request = self.request()
            success_url = '/list/'

        def get_url(url):
            view = EditView()
            view.form = SimpleNamespace(cleaned_data={'next': url})
            return view.get_success_url()

        self.check(get_url, '/list/')

    def test_admin_delete(self):
        def get_url(url):
            view = AdminItemDeleteView()
            view.get_object = lambda: None
            view.request = self.request(data={'next': url})
            return view.post(view.request).url

        self.check(get_url, '/admin')

    def test_delete(self):
        def get_url(url):
            view = ItemDeleteView()
            view.object = mock.Mock()
            view.get_object = lambda: view.object
            view.request = self.request(data={'next': url})
            with mock.patch('gutils.admin.views.messages'), mock.patch('gutils.admin.views.transaction'):
                return view.post(view.request).url

        self.check(get_url, '/admin')

    def test_referer(self):
        for referer, expected in {
            'http://shop.com/a/?b=1': '/a/?b=1',
            'https://www.shop.com/a/': '/a/',
            '': '/default/',
            'http://shop.com': '/default/',
            'http://shop.com//evil.com/': '/default/',
            'http://evil.com//evil.com/?a=1': '/default/',
            'http://evil.com///evil.com/': '/default/',
            r'http://evil.com/\evil.com/': '/default/',
            'x:javascript:alert(1)': '/default/',
            'http://[evil.com/': '/default/',
        }.items():
            with self.subTest(referer):
                self.assertEqual(get_referer(self.request(HTTP_REFERER=referer), '/default/'), expected)

    def test_login_next(self):
        """An address cannot add its own "next" to the address of the login page."""
        class UserView(LoggedUserMixin, View):
            pass

        class AdminView(PermissionMixin, View):
            perms = ['auth.view_user']

            def get(self, request):
                return HttpResponse()

        for view in (UserView, AdminView):
            for path in ('/a/', '/a/?b=1&next=//evil.com/', '/a/?b=%26c%3D1'):
                with self.subTest(view=view.__name__, path=path):
                    url = urlsplit(view.as_view()(self.request('get', path)).url)
                    self.assertEqual(url.path, '/login/')
                    self.assertEqual(parse_qs(url.query), {'next': [path]})

    def test_restore_query(self):
        request = self.request('get')
        request.GET = {'restore': '1'}
        request.path = '//evil.com/'
        request.url_name = 'list'
        request.session = mock.MagicMock()
        request.session.get.return_value = {'list': 'a=1'}

        class GroupListView(AdminListView):
            model = Group
            save_query = True

        response = GroupListView().dispatch(request)
        self.assertEqual(response.url, '/%2Fevil.com/?a=1')


@override_settings(REMOTE_ADDR='HTTP_X_REAL_IP')
class GetIpTest(SimpleTestCase):

    def setUp(self):
        shortcuts._warned_headers.clear()

    def get_ip(self, real=None, forwarded='6.6.6.6, 10.0.0.9', remote='10.0.0.1'):
        meta = {'REMOTE_ADDR': remote, 'HTTP_X_FORWARDED_FOR': forwarded, 'HTTP_X_REAL_IP': real}
        return get_ip(RequestFactory().get('/', **{k: v for k, v in meta.items() if v is not None}))

    def test_header(self):
        self.assertEqual(self.get_ip('5.5.5.5'), '5.5.5.5')

    def test_normal_form(self):
        for value, expected in {
            ' 5.5.5.5 ': '5.5.5.5',
            '2001:DB8:0:0:0:0:0:1': '2001:db8::1',
            '::ffff:5.5.5.5': '5.5.5.5',
        }.items():
            with self.subTest(value):
                self.assertEqual(self.get_ip(value), expected)

    def test_forwarded_for_is_not_used(self):
        for value in (None, '', 'unknown', '5.5.5.5, 6.6.6.6', '5.5.5.5:80', "1' OR 1=1", 'fe80::1%eth0', 'я'):
            with self.subTest(value):
                shortcuts._warned_headers.clear()
                with self.assertLogs('gutils.shortcuts', 'WARNING') as logs:
                    self.assertEqual(self.get_ip(value), '10.0.0.1')
                self.assertIn('HTTP_X_REAL_IP', logs.output[0])

    def test_one_warning(self):
        with self.assertLogs('gutils.shortcuts', 'WARNING') as logs:
            self.get_ip()
            self.get_ip()
        self.assertEqual(len(logs.output), 1)

    @override_settings(GUTILS_TRUST_FORWARDED_FOR=True)
    def test_trusted_forwarded_for(self):
        self.assertEqual(self.get_ip(), '6.6.6.6')
        self.assertEqual(self.get_ip('5.5.5.5'), '5.5.5.5')
        with self.assertLogs('gutils.shortcuts', 'WARNING'):
            self.assertEqual(self.get_ip(forwarded='unknown, 6.6.6.6'), '10.0.0.1')

    def test_missing_setting(self):
        for value in ('REMOTE_ADDR', '', None):
            with self.subTest(value), override_settings(REMOTE_ADDR=value):
                self.assertEqual(self.get_ip('5.5.5.5'), '10.0.0.1')
                self.assertEqual(self.get_ip('5.5.5.5', remote=''), '')

    def test_middleware(self):
        for value, expected in {'5.5.5.5': '5.5.5.5', 'unknown': '10.0.0.1', '': '10.0.0.1'}.items():
            with self.subTest(value), override_settings(REMOTE_ADDR='REMOTE_ADDR'):
                request = RequestFactory().get('/', REMOTE_ADDR='10.0.0.1', HTTP_X_REAL_IP=value)
                self.assertEqual(XRealIPMiddleware(get_ip)(request), expected)
