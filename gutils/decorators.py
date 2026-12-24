# -*- coding: utf-8 -*-

from django.conf import settings
from django.shortcuts import redirect
from django.core.cache import cache
from django.utils.encoding import force_bytes
from django.http import HttpResponse
from django.utils.safestring import mark_safe
from django.core.mail import mail_admins
import hashlib
import time
import functools
from markupsafe import Markup
from gutils.shortcuts import get_ip


def safe(function):
    @functools.wraps(function)
    def _decorator(*args, **kwargs):
        return Markup(mark_safe(function(*args, **kwargs)))
    return _decorator


def save_path(view):
    def wrapped(request, *args, **kwargs):
        key = 'sp:%s.%s' % (view.__module__, view.__name__)
        if request.method == 'GET':
            if request.GET.items():
                request.user.set_data(key, request.get_full_path())
            elif request.META.get('HTTP_REFERER'):
                path = request.user.get_data(key)
                if path:
                    if request.META['HTTP_REFERER'].endswith(path):
                        request.user.set_data(key, '')
                    else:
                        return redirect(path)
            else:
                request.user.set_data(key, '')
        return view(request, *args, **kwargs)
    return wrapped


def _request_hash(request):
    """Tell apart requests that have the same user and IP address: these are not unique for anonymous users."""
    data = [request.COOKIES.get(settings.SESSION_COOKIE_NAME)]
    data += sorted((k, v) for k, v in request.POST.lists() if k != 'csrfmiddlewaretoken')
    data += sorted((k, [(f.name, f.size) for f in v]) for k, v in request.FILES.lists())
    return hashlib.md5(force_bytes(repr(data))).hexdigest()


def duplicate_protection(view_name):
    """
    Run the view once for the POST requests that a user repeats within 2 seconds. The repeated
    request gets the same response without its cookies, or "Duplication error" if there is no
    response yet, it is streamed, or the data of the request is different.
    """
    def wrapped(request, *args, **kwargs):
        if request.method != 'POST':
            return view_name(request, *args, **kwargs)
        _key = '%s:%s:%s' % (getattr(request.user, 'pk', 0), request.get_full_path(), get_ip(request))
        key = 'lock-%s' % hashlib.md5(force_bytes(_key)).hexdigest()
        result = cache.get(key)
        if result is not None:
            if result == '' or result['request'] != _request_hash(request):
                time.sleep(1)
                return HttpResponse('Duplication error')
            response = HttpResponse(result['content'], status=result['status'], reason=result['reason'])
            for name, value in result['headers']:
                response[name] = value
            return response

        def save(response):
            cache.set(key, {
                'request': _request_hash(request),
                'content': response.content,
                'status': response.status_code,
                'reason': response.reason_phrase,
                'headers': list(response.items()),
            }, 2)

        cache.set(key, '', 2)
        response = view_name(request, *args, **kwargs)
        if hasattr(response, 'add_post_render_callback'):
            response.add_post_render_callback(save)
        elif not getattr(response, 'streaming', True):
            save(response)
        return response
    return wrapped
