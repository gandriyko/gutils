"""Form errors, empty values, import and export, querysets."""
import csv
import datetime
import importlib
import os
import sys
import tempfile
from decimal import Decimal
from types import SimpleNamespace
from unittest import mock

from django import forms
from django.contrib.auth.models import Group
from django.core.management import call_command
from django.db.models import ProtectedError
from django.http import QueryDict
from django.test import RequestFactory, SimpleTestCase, TestCase, override_settings
from django.views.generic import View

from gutils import columns, intersect
from gutils.admin.views import ItemDeleteView
from gutils.forms import DateRangeField, get_form_errors
from gutils.querysets import queryset_iterator
from gutils.select2 import AjaxModelField, AjaxMultipleModelField
from gutils.shortcuts import get_sort
from gutils.signals import post_delete
from gutils.widgets import ImagesWidget


def import_with_stubs(name, *stubs):
    """Import a module of gutils without the optional packages that it needs."""
    with mock.patch.dict(sys.modules, {stub: mock.MagicMock() for stub in stubs}):
        sys.modules.pop(name, None)
        return importlib.import_module(name)


class DatabaseTest(TestCase):

    @classmethod
    def setUpClass(cls):
        call_command('migrate', verbosity=0)  # the database is in memory
        super(DatabaseTest, cls).setUpClass()


class FormErrorsTest(SimpleTestCase):

    def test_errors(self):
        class Form(forms.Form):
            name = forms.CharField(label='Name')

            def clean(self):
                raise forms.ValidationError('Wrong form')

        errors = [str(e) for e in get_form_errors(Form({'name': ''}))]
        self.assertEqual(len(errors), 3)
        self.assertTrue(any(e.startswith('Name:') for e in errors))
        self.assertIn('Wrong form', errors)


class DateRangeTest(SimpleTestCase):

    def check(self, separator):
        date = datetime.date(2024, 1, 2)
        field = DateRangeField(required=False, input_formats=['%d.%m.%Y'])
        get_format = 'gutils.forms.formats.get_format'
        with mock.patch(get_format, return_value=separator):
            for value, expected in {
                '02.01.2024%s02.01.2024': (date, date),
                '02.01.2024%s': (date, None),
                '%s02.01.2024': (None, date),
                '%s': (None, None),
            }.items():
                with self.subTest(separator=separator, value=value):
                    result = field.to_python(value % separator)
                    self.assertEqual(tuple(result), expected)
            with self.assertRaises(forms.ValidationError):
                field.to_python('a%sb' % separator)

    def test_separators(self):
        self.check('-')
        self.check(' - ')


class EmptyColumnTest(SimpleTestCase):

    def test_none(self):
        view = View()
        for column in (columns.PercentColumn(), columns.PhoneColumn(), columns.SecondColumn(),
                       columns.TextColumn(trim=5), columns.TextColumn(strip_tags=True)):
            with self.subTest(type(column).__name__):
                column.name = 'name'
                column.view = view
                self.assertEqual(column.get_display(SimpleNamespace(name=None)), '')

    def test_values(self):
        for column, value, expected in (
                (columns.PercentColumn(), 0, '<span class="red">0%</span>'),
                (columns.SecondColumn(), 0, datetime.timedelta(0)),
                (columns.TextColumn(trim=2), 'abc', 'ab')):
            column.name = 'name'
            self.assertEqual(column.display(SimpleNamespace(name=value)), expected)


class SortTest(SimpleTestCase):

    def sort(self, query, session=None, **kwargs):
        self.session = session or {}
        request = SimpleNamespace(GET=QueryDict(query), session=self.session)
        return get_sort(request, 'key', 'id', **kwargs)

    def test_list(self):
        for query, expected in {'sort=name': 'name', 'sort=-name': '-name', 'sort=-abc': 'id', 'sort=abc': 'id',
                                'sort=-user__password': 'id', '': 'id'}.items():
            with self.subTest(query):
                self.assertEqual(self.sort(query, sort_list=['id', 'name']), expected)
                self.assertIn(self.session.get('key', 'id'), ('id', 'name', '-name'))

    def test_session(self):
        self.assertEqual(self.sort('', {'key': '-name'}, sort_list=['name']), '-name')
        self.assertEqual(self.sort('', {'key': '-abc'}, sort_list=['name']), 'id')

    def test_without_list(self):
        self.assertEqual(self.sort('sort=-abc'), '-abc')


class IntersectTest(SimpleTestCase):

    def test_intersect(self):
        for data, expected in (((), set()), (([1, 2],), {1, 2}), (([1, 2], [2, 3]), {2}), (([1], [2], [3]), set()),
                               (([], [1, 2]), set())):
            with self.subTest(data):
                self.assertEqual(intersect(*data), expected)


class ImagesWidgetTest(SimpleTestCase):

    def test_uploaded_names(self):
        good = ['88hcea5kwfq5r369ichrpy9z6.jpg', 'a1.webp', 'a' * 32 + '.png']
        bad = ['../a.jpg', 'a.jpg\n', 'a/b.jpg', 'a' * 33 + '.jpg', 'missing.jpg']
        with tempfile.TemporaryDirectory() as root, override_settings(MEDIA_ROOT=root):
            os.mkdir(os.path.join(root, 'temp'))
            for name in good + ['a.jpg\n', 'a' * 33 + '.jpg']:
                open(os.path.join(root, 'temp', name), 'w').close()
            data = QueryDict(mutable=True)
            data.setlist('images', good + bad)
            self.assertEqual(ImagesWidget().value_from_datadict(data, {}, 'images'), (good, []))


class ExportTest(SimpleTestCase):

    def test_lines(self):
        exports = import_with_stubs('gutils.exports', 'pyexcelerate', 'xlwt')
        sheet = exports.Workbook.return_value.new_sheet.return_value
        line = 'A;date:2024-01-02;datetime:2024-01-02 03:04:05;decimal:-5.00;decimal:1.50;integer:-3;integer:4;-B'
        with mock.patch.object(exports, 'render_to_string', return_value=line):
            exports.export_to_file(template='', object_list=[], file_format='xlsx', file_name='x')
        self.assertEqual([call[0][2] for call in sheet.set_cell_value.call_args_list], [
            'A', datetime.date(2024, 1, 2), datetime.datetime(2024, 1, 2, 3, 4, 5),
            Decimal('-5.00'), Decimal('1.50'), -3, 4, '-B'])


class CsvTest(SimpleTestCase):

    def setUp(self):
        self.reader = import_with_stubs('gutils.reader', 'dbf', 'xlrd', 'openpyxl', 'openpyxl.reader',
                                        'openpyxl.reader.excel')

    def read(self, text, **kwargs):
        with tempfile.TemporaryDirectory() as root:
            path = os.path.join(root, 'a.csv')
            with open(path, 'w', newline='') as f:
                f.write(text)
            reader = self.reader.CSVReader(path, **kwargs)
            return [list(row) for row in reader.csv_file]

    def test_quoted(self):
        self.assertEqual(self.read('1;"Bolt; M6"\r\n2;"a ""b"" c"\r\n3;\r\n'),
                         [['1', 'Bolt; M6'], ['2', 'a "b" c'], ['3', '']])
        self.assertEqual(self.read('1\t"Bolt"\n'), [['1', 'Bolt']])

    def test_quotes_in_text(self):
        """Inches and quotes that are not closed must not join lines."""
        for text, expected in {
            '1;Pipe 5";a\n2;b;c\n': [['1', 'Pipe 5"', 'a'], ['2', 'b', 'c']],
            '1;"Bolt;a\n2;"c";d\n': [['1', '"Bolt', 'a'], ['2', '"c"', 'd']],
            '1;"Star" bolt;a\n': [['1', '"Star" bolt', 'a']],
        }.items():
            with self.subTest(text):
                self.assertEqual(self.read(text), expected)

    def test_quoting_argument(self):
        self.assertEqual(self.read('1;"a"\n', quoting=csv.QUOTE_NONE), [['1', '"a"']])


class QuerysetIteratorTest(DatabaseTest):

    def setUp(self):
        for name in 'cabed':
            Group.objects.create(name=name)

    def names(self, **kwargs):
        return ''.join(g.name for g in queryset_iterator(Group.objects.all(), **kwargs))

    def test_sort(self):
        for chunksize in (1, 2, 5, 100):
            with self.subTest(chunksize):
                self.assertEqual(self.names(chunksize=chunksize), 'cabed')
                self.assertEqual(self.names(chunksize=chunksize, sort=['id']), 'cabed')
                self.assertEqual(self.names(chunksize=chunksize, sort=['-id']), 'debac')
                self.assertEqual(self.names(chunksize=chunksize, sort=['name']), 'abcde')

    def test_empty(self):
        Group.objects.all().delete()
        self.assertEqual(self.names(), '')
        self.assertEqual(self.names(sort=['name']), '')

    def test_deleted_rows(self):
        """The iterator must stop if the last rows are deleted while it works."""
        for sort in (None, ['name']):
            with self.subTest(sort):
                iterator = queryset_iterator(Group.objects.all(), chunksize=1, sort=sort)
                next(iterator)
                Group.objects.all().delete()
                self.assertEqual(list(iterator), [])
                self.setUp()


class AjaxFieldTest(DatabaseTest):

    def test_single(self):
        group = Group.objects.create(name='a')
        field = AjaxModelField(queryset=Group.objects.all())
        self.assertEqual(field.clean(str(group.pk)), group)
        for value in ('', None, '0', 'abc'):
            with self.subTest(value), self.assertRaises(forms.ValidationError):
                field.clean(value)
        self.assertIsNone(AjaxModelField(queryset=Group.objects.all(), required=False).clean(''))

    def test_multiple(self):
        group = Group.objects.create(name='a')
        field = AjaxMultipleModelField(queryset=Group.objects.all())
        self.assertEqual(list(field.clean([str(group.pk)])), [group])
        for value in ([], None, ['abc']):
            with self.subTest(value), self.assertRaises(forms.ValidationError):
                field.clean(value)
        field = AjaxMultipleModelField(queryset=Group.objects.all(), required=False)
        self.assertEqual(list(field.clean([])), [])


class DeleteSignalTest(DatabaseTest):

    def setUp(self):
        self.group = Group.objects.create(name='a')
        self.received = []
        post_delete.connect(self.receiver, sender=Group)
        self.addCleanup(post_delete.disconnect, self.receiver, sender=Group)

    def receiver(self, instance, **kwargs):
        self.received.append((instance.pk, Group.objects.filter(pk=instance.pk).exists()))

    def delete(self):
        view = ItemDeleteView()
        view.kwargs = {'model_path': 'auth.group', 'pk': self.group.pk}
        view.request = RequestFactory().post('/')
        view.request.is_popup = False
        with mock.patch('gutils.admin.views.messages'):
            view.post(view.request)

    def test_deleted(self):
        self.delete()
        self.assertEqual(self.received, [(self.group.pk, False)])

    def test_protected(self):
        with mock.patch.object(Group, 'delete', side_effect=ProtectedError('', [])):
            self.delete()
        self.assertEqual(self.received, [])
        self.assertTrue(Group.objects.filter(pk=self.group.pk).exists())

    def test_receiver_error(self):
        with mock.patch.object(self, 'received', None), self.assertRaises(AttributeError):
            self.delete()
        self.assertTrue(Group.objects.filter(pk=self.group.pk).exists())
