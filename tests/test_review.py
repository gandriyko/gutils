"""Permissions, HTML escaping, CSRF and wrong results in the admin views, columns, forms and helpers."""
from decimal import Decimal
from types import SimpleNamespace
from unittest import mock

from django import forms
from django.contrib.auth.models import AnonymousUser, Group, Permission, User
from django.core.cache import cache
from django.core.exceptions import PermissionDenied
from django.db.models import ProtectedError
from django.http import Http404, HttpResponse
from django.test import RequestFactory, SimpleTestCase
from django.views.generic import View

from gutils import columns
from gutils.admin.views import ImageListView, ItemChangeView, ItemDeleteView
from gutils.cache.decorators import cached
from gutils.forms import DecimalField
from gutils.numbers import get_money
from gutils.views import (
    AdminFormSetView, AdminItemDeleteView, AdminListView, DuplicateProtectionMixin, ItemActionView)

SCRIPT = '<script>alert("1")</script>'


def get_user(*perms, **kwargs):
    user = User(pk=5, username='user', **kwargs)
    user._perm_cache = user._user_perm_cache = user._group_perm_cache = set(perms)
    return user


class ImageListPermissionTest(SimpleTestCase):

    def check(self, user):
        view = ImageListView()
        view.request = SimpleNamespace(user=user)
        return view.check_perms()

    def test_perms(self):
        self.assertFalse(self.check(AnonymousUser()))
        self.assertFalse(self.check(get_user()))
        self.assertTrue(self.check(get_user('gutils.edit_images')))
        self.assertTrue(self.check(get_user(is_superuser=True)))


class ItemChangeTest(SimpleTestCase):

    def change(self, field, model='auth.user', obj=None):
        request = RequestFactory().post('/')
        request.user = get_user('auth.edit_user', 'auth.edit_group')
        obj = obj or User(pk=7, username='target')
        with mock.patch('gutils.admin.views.get_object_or_404', return_value=obj), \
                mock.patch.object(type(obj), 'save') as save:
            ItemChangeView.as_view()(request, model_path=model, pk=7, field=field)
        return obj, save

    def test_boolean_field(self):
        user, save = self.change('is_active')
        self.assertFalse(user.is_active)
        save.assert_called_once_with()

    def test_other_fields(self):
        for field in ('is_superuser', 'is_staff', 'username', 'password', 'pk', 'missing', 'save', 'groups.name'):
            with self.subTest(field), self.assertRaises(Http404):
                self.change(field)

    def test_method(self):
        with mock.patch.object(Group, 'change_name', create=True, return_value=2) as change:
            self.change('name', 'auth.group', Group(pk=7, name='a'))
        self.assertEqual(change.call_count, 1)

    def test_protected_field_with_method(self):
        with mock.patch.object(User, 'change_is_staff', create=True), self.assertRaises(Http404):
            self.change('is_staff')


class CsrfTest(SimpleTestCase):

    def test_views_check_token(self):
        for view in (ItemChangeView, ItemDeleteView, AdminItemDeleteView):
            with self.subTest(view.__name__):
                self.assertFalse(getattr(view.as_view(), 'csrf_exempt', False))


class ListEditTest(SimpleTestCase):

    def get_view(self, *perms, **kwargs):
        view = AdminListView.__new__(AdminListView)
        view.model = kwargs.get('model', Permission)
        view.request = RequestFactory().post('/', {'_action': 'edit', '_column': 'name', 'id': '3'})
        view.request.user = get_user(*perms)
        queryset = mock.Mock()
        queryset.filter.return_value.exists.return_value = kwargs.get('exists', True)
        view.get_queryset = lambda: queryset
        return view

    def edit(self, view):
        with mock.patch('gutils.views.get_object_or_404', return_value=Permission(pk=3)), \
                mock.patch('gutils.views.render_to_string', return_value='form'), \
                mock.patch.object(view, 'get_edit_form'):
            return view.action_edit()

    def test_perms(self):
        with self.assertRaises(PermissionDenied):
            self.edit(self.get_view('auth.view_permission'))
        self.assertEqual(self.edit(self.get_view('auth.edit_permission')).status_code, 200)

    def test_model_perms(self):
        with mock.patch.object(Permission, 'EDIT_PERMISSIONS', ['auth.edit_group'], create=True):
            with self.assertRaises(PermissionDenied):
                self.edit(self.get_view('auth.edit_permission'))
            self.assertEqual(self.edit(self.get_view('auth.edit_group')).status_code, 200)

    def test_item_is_not_in_list(self):
        with self.assertRaises(Http404):
            self.edit(self.get_view('auth.edit_permission', exists=False))


class ColumnEscapeTest(SimpleTestCase):

    def display(self, column, *values):
        column.name = 'name'
        view = View()  # the column keeps a weak reference
        column.view = view
        return [column.get_display(SimpleNamespace(name=v, tip='"><b>')) for v in values]

    def test_trim(self):
        result, = self.display(columns.Column(trim=6), 'long " value')
        self.assertEqual(result, '<span title="long &quot; value">long &quot; '
                                 '<i class="fa fa-angle-double-right red"></i></span>')

    def test_short_value_after_long(self):
        self.assertEqual(self.display(columns.Column(trim=20), 'a' * 50, '<b>x</b>')[1], '&lt;b&gt;x&lt;/b&gt;')

    def test_tooltip(self):
        result, = self.display(columns.Column(tooltip_field='tip'), 'a & b')
        self.assertEqual(result, '<span title="&quot;&gt;&lt;b&gt;">a &amp; b</span>')

    def test_safe_column(self):
        self.assertEqual(self.display(columns.Column(safe=True, trim=20), '<b>x</b>'), ['<b>x</b>'])


class DeleteMessageTest(SimpleTestCase):

    def get_messages(self, **kwargs):
        view = ItemDeleteView()
        view.object = mock.MagicMock()
        view.object.__str__.return_value = SCRIPT
        view.object.delete.configure_mock(**kwargs)
        view.get_object = lambda: None
        view.request = RequestFactory().post('/')
        with mock.patch('gutils.admin.views.messages') as messages, mock.patch('gutils.admin.views.close_view'), \
                mock.patch('gutils.admin.views.post_delete'), mock.patch('gutils.admin.views.transaction'):
            view.post(view.request)
        return [call[1][1] for call in messages.method_calls]

    def test_escape(self):
        for kwargs in ({}, {'side_effect': ProtectedError(SCRIPT, [])}):
            result = self.get_messages(**kwargs)
            self.assertTrue(result)
            for message in result:
                self.assertNotIn('<script', message)
                self.assertIn('&lt;script', message)
                self.assertTrue(hasattr(message, '__html__'))  # not escaped again by templates without |safe


class DuplicateMixinTest(SimpleTestCase):

    def setUp(self):
        cache.clear()
        self.calls = calls = []

        class Base(View):
            def post(self, request):
                calls.append(request)
                response = HttpResponse('visitor %s' % len(calls))
                response.set_cookie('cart', 'secret%s' % len(calls))
                return response

        self.view = type('TestView', (DuplicateProtectionMixin, Base), {}).as_view()

    def post(self, ip='1.1.1.1', session=None, data=None):
        request = RequestFactory(REMOTE_ADDR=ip).post('/cart/', data or {'qty': '1'})
        request.user = AnonymousUser()
        if session:
            request.COOKIES['sessionid'] = session
        return self.view(request)

    def test_repeat(self):
        first, second = self.post(), self.post()
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(second.content, b'visitor 1')
        self.assertEqual(first.cookies['cart'].value, 'secret1')
        self.assertFalse(second.cookies)

    def test_different_visitors(self):
        self.post()
        self.assertEqual(self.post(ip='2.2.2.2').content, b'visitor 2')
        self.assertEqual(self.post(session='abc').content, b'visitor 3')
        self.assertEqual(self.post(data={'qty': '2'}).content, b'visitor 4')


class ViewErrorsTest(SimpleTestCase):

    def test_formset_queryset(self):
        class GroupView(AdminFormSetView):
            model = Group

        view = GroupView()
        self.assertIs(view.get_queryset().model, Group)
        view.is_editing = True
        self.assertTrue(view.get_queryset().query.select_for_update)

    def test_action_query_string(self):
        class ActionView(ItemActionView):
            url = '/order/%(pk)s/'

        view = ActionView()
        view.request = RequestFactory().get('/order/5/close/?popup=1')
        self.assertEqual(view.get_redirect_url(pk=5), '/order/5/')
        view.query_string = True
        self.assertEqual(view.get_redirect_url(pk=5), '/order/5/?popup=1')


class CachedMethodTest(SimpleTestCase):

    def setUp(self):
        cache.clear()

        class Order:
            def __init__(self, pk, value):
                self.pk = pk
                self.value = value

            @cached(60)
            def total(self, extra=0):
                return self.value + extra

        class Invoice(Order):
            pass

        self.Order, self.Invoice = Order, Invoice

    def test_objects(self):
        self.assertEqual(self.Order(1, 10).total(), 10)
        self.assertEqual(self.Order(2, 20).total(), 20)
        self.assertEqual(self.Order(1, 30).total(), 10)
        self.assertEqual(self.Order(1, 30).total(1), 31)

    def test_subclass(self):
        self.assertEqual(self.Order(1, 10).total(), 10)
        self.assertEqual(self.Invoice(1, 20).total(), 20)

    def test_not_saved(self):
        self.assertEqual(self.Order(None, 10).total(), 10)
        self.assertEqual(self.Order(None, 20).total(), 20)

    def test_invalidate(self):
        self.Order(1, 10).total()
        self.Order(2, 10).total()
        self.Order.total.invalidate(self.Order(1, 0))
        self.assertEqual(self.Order(1, 20).total(), 20)
        self.assertEqual(self.Order(2, 20).total(), 10)

    def test_function(self):
        func = mock.Mock(side_effect=[1, 2])

        @cached(60)
        def get(value):
            return func(value)

        self.assertEqual((get('a'), get('a')), (1, 1))
        get.invalidate('a')
        self.assertEqual(get('a'), 2)


class MoneyTest(SimpleTestCase):

    def test_uk(self):
        for value, expected in {
            0: 'Нуль гривень 00 копійок',
            0.5: 'Нуль гривень 50 копійок',
            1: 'Одна гривня 00 копійок',
            999: "Дев'ятсот дев'яносто дев'ять гривень 00 копійок",
            1000: 'Одна тисяча гривень 00 копійок',
            1001: 'Одна тисяча одна гривня 00 копійок',
            1000000: 'Один мільйон гривень 00 копійок',
            1001000: 'Один мільйон одна тисяча гривень 00 копійок',
            2001000: 'Два мільйони одна тисяча гривень 00 копійок',
        }.items():
            with self.subTest(value):
                self.assertEqual(get_money('uk', 'uah').make(value), expected)

    def test_ru_zero(self):
        self.assertEqual(get_money('ru', 'uah').make(0), 'Ноль гривен 00 копеек')


class DecimalFieldTest(SimpleTestCase):

    def test_limits(self):
        field = DecimalField(min_value=0, max_value=10)
        self.assertEqual(field.clean('9,5'), Decimal('9.5'))
        for value in ('-500', '10.01'):
            with self.subTest(value), self.assertRaises(forms.ValidationError):
                field.clean(value)

    def test_no_limits(self):
        self.assertEqual(DecimalField().clean('-500'), Decimal('-500'))
