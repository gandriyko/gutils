"""
Settings for all tests. Run: python -m unittest discover -s tests -t .
"""
import os

import django
from django.conf import settings

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

settings.configure(
    ALLOWED_HOSTS=['*'],
    BASE_DIR=BASE_DIR,
    DATABASES={'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}},
    INSTALLED_APPS=['django.contrib.auth', 'django.contrib.contenttypes', 'gutils'],
    LOGIN_URL='/login/',
    ROOT_URLCONF='tests.test_telegram',
    SECRET_KEY='test',
    TEMPLATES=[{
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'OPTIONS': {'loaders': [('django.template.loaders.locmem.Loader', {
            '500.html': 'Error page {{ code }}',
            'broken.html': '{{ fail }}',
            'fragment.html': '{% load cache %}{% cache 60 menu 7 "a b" %}{{ text }}{% endcache %}',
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
