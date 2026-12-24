# -*- coding: utf-8 -*-
from django.conf import settings
from django.core.exceptions import DisallowedHost
from django.http import HttpResponse
from django.core.paginator import Paginator, InvalidPage, EmptyPage
from django.db.models.query import QuerySet
from gutils import to_int
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from gutils.strings import JSONEncoder

try:
    from urlparse import urlparse
except ImportError:
    from urllib.parse import urlparse
from urllib.parse import urlsplit, urlunsplit
import ipaddress
import json
import logging

logger = logging.getLogger(__name__)
_warned_headers = set()


def get_page(request, objects, number=1, per_page=0, max_qty=None, total_qty=None, sort=None, sorting=None):
    if not per_page:
        per_page = getattr(settings, 'GUTILS_ITEMS_PER_PAGE', 30)
    if request:
        number = to_int(request.GET.get('page'), 1)
    else:
        number = to_int(number, 1)
    if request and isinstance(objects, QuerySet) and sorting:
        s = request.GET.get('sort', '')
        if s in sorting or (s.startswith('-') and s[1:] in sorting):
            sort = s
        if sort:
            objects = objects.order_by(sort)
    if max_qty:
        objects = objects[:max_qty]
    paginator = Paginator(objects, per_page)
    paginator._count = total_qty
    try:
        page = paginator.page(number)
    except (EmptyPage, InvalidPage):
        page = paginator.page(paginator.num_pages)
    page.sort = sort
    return page


def get_sort(request, name, default=None, sort_list=None):
    def is_allowed(value):
        return not sort_list or value in sort_list or (value.startswith('-') and value[1:] in sort_list)

    sort = request.GET.get('sort')
    if sort is not None:
        if not is_allowed(sort):
            sort = default
        if sort is not None and sort != request.session.get(name):
            request.session[name] = sort
        return sort
    sort = request.session.get(name, default)
    # A session can keep a value that was saved before the check or with another list.
    return sort if sort is None or is_allowed(sort) else default


def set_sort(request, name, value):
    request.session[name] = value


def close_view(request, **kwargs):
    url = kwargs.get('url')
    args = kwargs.get('args')
    next_url = kwargs.get('next')
    stay = kwargs.get('stay')
    popup = kwargs.get('popup', request.is_popup)
    timeout = to_int(kwargs.get('timeout'))
    if timeout:
        timeout *= 1000
    if request.is_popup and popup and not stay:
        return render(request, 'gutils/popup_done.html', {'timeout': timeout, 'next': ''})
    if next_url:
        result_url = next_url
    else:
        result_url = reverse(url, args=args)
    if popup and 'popup=1' not in result_url:
        if '?' in result_url:
            result_url += '&popup=1'
        else:
            result_url += '?popup=1'
    return redirect(result_url)


def redirect_view(request, url):
    result = url
    if request.is_popup:
        if '?' in result:
            result = '%s&popup=1' % result
        else:
            result = '%s?popup=1' % result
    return redirect(result)


def response_json(data):
    return HttpResponse(json.dumps(data, cls=JSONEncoder), content_type='application/json; charset=utf-8')


def clean_ip(value):
    """Return the IP address in its normal form (at most 39 characters), or '' if value is not one address."""
    value = (value or '').strip()
    try:
        ip = ipaddress.ip_address(value)
    except ValueError:
        return ''
    if '%' in value:  # an address with a network interface is not valid for database fields
        return ''
    return str(getattr(ip, 'ipv4_mapped', None) or ip)


def get_ip(request):
    """
    Return the address of the visitor from the request.META key in settings.REMOTE_ADDR.

    If that header has no valid address, return the address of the connection: behind a proxy it
    is the address of the proxy, so this is logged. X-Forwarded-For is used only if
    settings.GUTILS_TRUST_FORWARDED_FOR is True, because visitors can choose its first value.
    """
    header = getattr(settings, 'REMOTE_ADDR', '') or 'REMOTE_ADDR'
    ip = clean_ip(request.META.get(header))
    if not ip and getattr(settings, 'GUTILS_TRUST_FORWARDED_FOR', False):
        ip = clean_ip(request.META.get('HTTP_X_FORWARDED_FOR', '').split(',')[0])
    if not ip and header != 'REMOTE_ADDR':
        if header not in _warned_headers:
            _warned_headers.add(header)  # once per process
            logger.warning('get_ip: %s has no valid IP address, REMOTE_ADDR is used. If the site is behind a proxy, '
                           'visitors get the address of the proxy: check its headers and settings.REMOTE_ADDR', header)
        ip = clean_ip(request.META.get('REMOTE_ADDR'))
    return ip


def get_referer(request, default_url='/', with_params=True, local_only=False):
    """Return the path of the referer on this site. The host of the referer matters only with local_only."""
    try:
        ref = urlparse(request.META.get('HTTP_REFERER', ''))
    except ValueError:
        return default_url
    if local_only and request.META['HTTP_HOST'] != ref.netloc:
        return default_url
    url = ref.path
    if url and with_params and ref.query:
        url = "%s?%s" % (url, ref.query)
    # The path itself can look like a host: http://shop.com//evil.com/
    return get_same_site_url(request, url) or default_url


def get_next_url(request, default='/'):
    next_url = request.POST.get('next', '')
    if not next_url:
        next_url = request.GET.get('next', '')
    if not next_url:
        next_url = request.META.get('HTTP_REFERER', '')
    next_url = get_same_site_url(request, next_url)
    if next_url == request.get_full_path():
        return default
    return next_url or default


def get_same_site_url(request, url):
    """
    Return url, without the host if it is the host of the request, or '' if url leads to another site.
    Use it before a redirect to any value from the request.
    """
    domain = getattr(settings, 'DOMAIN', '')
    try:
        host = request.get_host()
    except DisallowedHost:
        host = ''
    allowed_hosts = {h for h in (host, domain) if h}
    url = str(url or '').strip()
    if not url_has_allowed_host_and_scheme(url, allowed_hosts):
        return ''
    parts = urlsplit(url)
    if parts.netloc and (parts.netloc == host or parts.scheme == 'http'):
        url = urlunsplit(('', '') + tuple(parts[2:]))
        # The path itself can look like a host: http://shop.com//evil.com/
        if parts.path.startswith('//') or not url_has_allowed_host_and_scheme(url, allowed_hosts):
            return ''
    return url
