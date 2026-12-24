# gutils

Utility library for Django projects built on the "GShop" web engine: admin views, forms, widgets and table
columns, Jinja2 template functions, thumbnails, file import and export, text and number helpers, Telegram alerts.
The import name and the package name are `gutils`.

## Requirements

- Python 3.7 or newer, Django 3.2 or newer. The tests pass on Python 3.7 with Django 3.2 up to
  Python 3.14 with Django 6.0. They do not cover every module.
- `Unidecode`, installed with the package.
- Other packages, only for the modules that import them (see [Modules](#modules)). The package metadata declares
  only Django and Unidecode, so a project lists the rest in its own dependencies.

## Installation

The package is installed from git.

With uv, in `pyproject.toml`:

```toml
[project]
dependencies = ["gutils"]

[tool.uv.sources]
gutils = { git = "https://github.com/gandriyko/gutils.git" }
```

`uv.lock` keeps the exact commit. To get a newer one: `uv lock --upgrade-package gutils`.

With pip, in `requirements.txt`:

```
git+https://github.com/gandriyko/gutils.git
```

Without a version this installs the current `master`. Add a tag or a commit to fix it:
`git+https://github.com/gandriyko/gutils.git@<tag or commit>`.

### Django settings

- Add `'gutils'` to `INSTALLED_APPS` to use its model (`AdminViewConfModel`), migrations, views, templates,
  static files and translations (`uk`, `ru`). This needs `Pillow`, `django-modeltranslation`,
  `django-ajax-selects` and `requests`; the views and templates also need `django_jinja`.
- The templates in `gutils/templates` are Jinja2 templates for the `django_jinja` backend.
- `gutils.context_processors.variables` needs `gutils.middleware.BaseMiddleware`, which sets `request.is_popup`.
- `gutils.admin.urls` has the URLs of the item change, item delete and image list views and of the JavaScript
  translations.

## Modules

"Needs" lists the packages that the import of the module loads, besides Django and `Unidecode`.

| Module | Contents | Needs |
| --- | --- | --- |
| `gutils` | `Struct`, `to_int`, `get_name`, `get_attribute`, `to_dict`, `is_bot`, `instance_as_dict` and other helpers | |
| `gutils.admin` | Views to change and delete an item, import a file, manage images; their URLs | as `gutils.views` |
| `gutils.archiver` | Unpack zip, 7z, rar, gz and pack zip with external programs | `requests` |
| `gutils.cache`, `gutils.lru_cache` | `cached`, `cached_by_key`, `lru_cache` with a timeout | |
| `gutils.caches` | `FileFolderBasedCache`: file cache with subfolders | |
| `gutils.columns`, `gutils.tables` | Table columns for the list views, `Table` | `Pillow`, `django_jinja`, `requests` |
| `gutils.context_processors` | `variables` for the templates | |
| `gutils.dates` | Date ranges, date filters, working days | `pytz` for `utc_to_local` |
| `gutils.db` | `server_side_cursor` | `mysqlclient` for MySQL |
| `gutils.debug.panels` | Templates panel for Django Debug Toolbar | `django-debug-toolbar` |
| `gutils.decimals`, `gutils.numbers` | Decimal arithmetic and format, money in words (`uk`, `ru`) | |
| `gutils.decorators` | `safe`, `save_path`, `duplicate_protection` | |
| `gutils.emails` | Attachments from an IMAP mailbox, `check_email` | |
| `gutils.exports` | `export_to_file` | `pyexcelerate`, `xlwt` |
| `gutils.factories`, `gutils.faker` | Random phone numbers for test data | `factory_boy`; `Faker` |
| `gutils.files` | Uploads, file names, file hashes | `requests` |
| `gutils.forms`, `gutils.widgets` | Base forms, `FilterForm`, form fields, widgets | `Pillow`, `requests`; forms: `django-modeltranslation` |
| `gutils.images` | `ImageField`, `ImageModel`, resize, thumbnails | `Pillow`, `requests` |
| `gutils.lists`, `gutils.querysets` | Split lists; iterate over large querysets, `get_object_or_None` | |
| `gutils.middleware` | `BaseMiddleware`, `XRealIPMiddleware` | |
| `gutils.models` | Model fields, `ChangedModelMixin`, `AdminViewConfModel` | `Pillow`, `django-modeltranslation`, `django-ajax-selects`, `requests` |
| `gutils.profiler` | `ProfileMiddleware`: works with `DEBUG` and `?prof` | |
| `gutils.reader` | Read Excel, HTML, CSV and DBF tables | `openpyxl`, `xlrd`, `dbf` |
| `gutils.request`, `gutils.shortcuts` | `is_ajax`, `is_hx`; `get_page`, `get_ip`, `get_referer`, `get_same_site_url`, `response_json` | |
| `gutils.select2` | Select widgets and fields that load options with AJAX | |
| `gutils.signals` | `post_delete`, `post_change`, `pre_init_view`, `post_init_view` | |
| `gutils.sphinx` | `SphinxConnector` for SphinxQL | `mysqlclient` |
| `gutils.spider` | `Spider`: HTTP client | `requests`, `user-agent` |
| `gutils.staticfiles` | Static files storage with the manifest in `BASE_DIR/private` | |
| `gutils.strings` | Slugs, phones, article numbers, plain text | |
| `gutils.systems` | Run commands, download files, FTP | `requests` |
| `gutils.telegram` | [Telegram alerts](#telegram-alerts) and a safe 500 page | `requests` to send |
| `gutils.templatetags.gutils_tags` | Jinja2 functions and filters | `django_jinja`, `Pillow`, `requests` |
| `gutils.urls` | `replace_url`, `patch_urls`: replace the view of a named URL | |
| `gutils.users` | Checks of the user type, log in and log out | |
| `gutils.validators` | Phone, name, birthday, email, image | `dnspython` for `validate_email` |
| `gutils.views` | List, detail, edit, form and action views for the site and the admin | as `gutils.models`, `django_jinja` |

## Settings

Every setting is read only by the code named here. "None" means there is no default: that code raises
`AttributeError` if the setting is missing.

| Setting | Default | Used by |
| --- | --- | --- |
| `GUTILS_ADMIN_INDEX` | none | Edit and form views: where to go if there is no referer |
| `GUTILS_ALLOWED_PHONES` | all | `validate_phone`: list of allowed first 5 digits as integers, empty = all |
| `GUTILS_ARCHIVER_NAME` | none | `archiver.pack_file`: the 7z command, it can have arguments |
| `GUTILS_IMAGE_QUALITY` | `85` | `images.save_image` |
| `GUTILS_ITEMS_PER_PAGE` | `30` in `get_page`, `50` in `AdminListView` | Page size |
| `GUTILS_MAX_NUMBER_LENGTH` | `40` | `strings.clean_number` |
| `GUTILS_SPHINXQL_HOST`, `GUTILS_SPHINXQL_PORT` | `127.0.0.1`, `9306` | `SphinxConnector` |
| `GUTILS_TELEGRAM_SITENAME` | `DOMAIN`, else `SITENAME`, else `Site` | `gutils.telegram` |
| `GUTILS_TEMPLATE_PREFIX` | `gutils` | Template names of `ItemListView` and `ItemDetailView` |
| `GUTILS_TRUST_FORWARDED_FOR` | `False` | `get_ip`: use the first value of `X-Forwarded-For` if the header in `REMOTE_ADDR` has no address |
| `GUTILS_WORKING_DAYS` | none | `dates.working_days`, `add_working_days`: working days in a week, from Monday |
| `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` | empty | `gutils.telegram` |
| `ADMIN_LOGIN_URL` | `LOGIN_URL` | `PermissionMixin` |
| `CAPTCHA_LENGTH` | `4` | `random_digit_challenge` |
| `DEFAULT_CACHE_TIME` | `60` | `cache.decorators.cached`, seconds |
| `DOMAIN` | none; optional in `get_next_url` and `gutils.telegram` | Context processor, `get_next_url` (host allowed besides the host of the request, also in `get_same_site_url`), `absolute_url` and other template functions, thumbnails, `validate_email`, `gutils.telegram` |
| `HIDDEN_COUNTRIES` | none | `allowed_country` |
| `IMAGES_PREFIX` | none | `ImageListView`: image folder in `MEDIA_ROOT` |
| `LANGUAGES_REGION` | `{}` | Context processor: region of each language |
| `REMOTE_ADDR` | `REMOTE_ADDR` | `get_ip`: name of the `request.META` key with the client address, see [Visitor address](#visitor-address) |
| `SHOP_ALLOWED_FORMATS` | none | `AdminFileImportView`: allowed file extensions |
| `SITENAME` | none in templates | `sitename` template function, `gutils.telegram` |
| `SITE_SCHEMA` | none | `site_url` template function: text before `DOMAIN`, for example `https://` |
| `WATERMARK` | no watermark | `images.resize` with `watermark`: path of the image |

`BASE_DIR` is needed by `gutils.staticfiles` and shortens the file paths in Telegram alerts. The code also reads
these standard Django settings: `AUTH_USER_MODEL`, `DATABASES`, `DEBUG`, `FILE_UPLOAD_TEMP_DIR`, `INSTALLED_APPS`,
`LANGUAGES`, `LANGUAGE_CODE`, `LOGIN_URL`, `MEDIA_ROOT`, `MEDIA_URL`, `SECRET_KEY`, `TIME_ZONE`.

## Permissions of the admin views

- `ImageListView` needs the permission `gutils.edit_images`. The migration `0002_edit_images_permission` adds it.
- `ItemChangeView` changes only a `BooleanField` or a field with the method `change_<field>(user)` in the model. It never
  changes `is_superuser` and `is_staff`.
- To edit a column in `AdminListView`, a user needs `EDIT_PERMISSIONS` of the model, or `<app>.edit_<model>` without them.
- The views that change and delete an item check the CSRF token. Run `collectstatic` after the update: `plugins.js`
  sends the token.

## Visitor address

`gutils.shortcuts.get_ip(request)` returns a valid IPv4 or IPv6 address in its normal form (at most 39 characters),
or an empty string if there is none. It reads the `request.META` key in the setting `REMOTE_ADDR`:

- no proxy: leave the setting out;
- behind a proxy: `REMOTE_ADDR = 'HTTP_X_REAL_IP'`, and the outer nginx must set the header for every request:
  `proxy_set_header X-Real-IP $remote_addr;`. An inner nginx passes the header on if it does not set it itself.

If the header has no valid address, `get_ip` returns the address of the connection and logs a warning to
`gutils.shortcuts` once per process. Behind a proxy that is the address of the proxy, the same for all visitors, so
limits by address count them together: fix the header in the proxy.

Before 0.7.18 `get_ip` used the first value of `X-Forwarded-For` in this case. A visitor can choose that value.
`GUTILS_TRUST_FORWARDED_FOR = True` turns this on again; use it only if the outer proxy replaces the header.

`gutils.middleware.XRealIPMiddleware` copies a valid `X-Real-IP` into `REMOTE_ADDR` of `request.META`.

## Redirects to an address from the request

`gutils.shortcuts.get_same_site_url(request, url)` returns `url`, or an empty string if it leads to a host other
than the host of the request and `DOMAIN`. Use it for every address that comes from the request:

```python
return redirect(get_same_site_url(request, request.GET.get('next')) or '/')
```

`get_next_url`, `get_referer` and the views of gutils use the same check.

## Telegram alerts

`gutils.telegram` sends alerts to the site owner's Telegram chat. It does not depend on the mail server.
It needs the `requests` package. Alerts are off until both the token and the chat are set.

### Settings

| Setting | Default | Meaning |
| --- | --- | --- |
| `TELEGRAM_BOT_TOKEN` | empty | Token of the bot. Keep it out of the repository. |
| `TELEGRAM_CHAT_ID` | empty | Chat that gets the alerts. |
| `GUTILS_TELEGRAM_SITENAME` | `DOMAIN`, else `SITENAME`, else `Site` | Site name at the start of every alert. |

### One bot for several sites

Set the same `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID` in every project. Every alert starts with the name of
its site, for example `proua.org: помилка на сайті. ...`, so the names must be different: set
`GUTILS_TELEGRAM_SITENAME` where `DOMAIN` is missing or the same, for example on a test copy of a site.
Repeats are counted for each site name separately, also if the sites share one cache.

### Server errors

`TelegramHandler` reports the errors that Django logs to `django.request`: the exception type, the file and
line, the method and the address of the page. It does not send the exception text or the query string.
The address has the host of the request, so a site with several domains shows where the error happened:
`GET https://bags.shop.com/uk/`. A host that is not in `ALLOWED_HOSTS` is left out.
The same error is sent at most once per hour.

```python
LOGGING = {
    'version': 1,
    'disable_existing_loggers': False,
    'filters': {
        'require_debug_false': {'()': 'django.utils.log.RequireDebugFalse'},
    },
    'handlers': {
        'mail_admins': {
            'level': 'ERROR',
            'filters': ['require_debug_false'],
            'class': 'django.utils.log.AdminEmailHandler',
        },
        'telegram': {
            'level': 'ERROR',
            'filters': ['require_debug_false'],
            'class': 'gutils.telegram.TelegramHandler',
        },
    },
    'loggers': {
        'django.request': {
            'handlers': ['telegram', 'mail_admins'],
            'level': 'ERROR',
            'propagate': True,
        },
    },
}
```

### handler500

If `handler500` itself raises (for example, its template reads the database and the database is down), Django
does not log the first error and no alert is sent. `render_error500` renders the template, and if that raises,
it logs the error and returns a plain HTML page. Do not read the database while you build its arguments.

```python
# views.py
from gutils.telegram import render_error500

def error500(request):
    return render_error500(request, 'core/error.html', {'code': 500},
                           title='Виникла помилка на сайті.', text='Вибачте за незручності.')

# urls.py
handler500 = 'shop.views.error500'
```

For a project with a `500.html` template, `handler500 = 'gutils.telegram.render_error500'` is enough.

### Your own alerts

```python
from gutils.telegram import describe_exception, send_alert

try:
    update_rates()
except Exception as e:
    send_alert(f'курси не оновлено. {describe_exception(e)}', key='rates', cooldown=24 * 3600)
```

`send_alert` adds the site name before the text (`shop.com: курси не оновлено. ...`), so do not put it into the
text. It returns `True` on success and never raises. Alerts with the same `key` are sent at most once per `cooldown` (seconds, 3600 by default); without a `key` every alert is sent.
Do not put email addresses, passwords or message contents into the text.

## Development

Dependencies are managed with [uv](https://docs.astral.sh/uv/): `pyproject.toml` and `uv.lock`.

```sh
uv sync                    # create .venv with the dev group, Python from .python-version
uv sync --group mysql      # also mysqlclient: it is compiled and needs the MySQL client library
uvx flake8 <changed files> # settings are in .flake8
uv build                   # wheel and sdist in dist/
```

The dependency groups are only for development. A project that installs gutils does not get them.

### Tests

The tests cover `gutils.telegram`, `gutils.archiver` and some functions of other modules. They send nothing to
Telegram and need no 7z or unrar.

```sh
uv run python -m unittest discover -s tests -t .
```

On other versions (uv has no Python 3.7, use the `python:3.7-slim` Docker image for it):

```sh
uv run --isolated --no-dev --group test -p 3.8 --with 'Django~=3.2.0' python -m unittest discover -s tests -t .
uv run --isolated --no-dev --group test -p 3.14 --with 'Django~=6.0.0' python -m unittest discover -s tests -t .
```

### Release

Projects that install gutils without a tag get `master` at their next install or lock upgrade, so a push to
`master` is a release.

1. Change the version in `VERSION`. It is the only place with the version.
2. Run `uv lock --check` and the tests, also on the oldest and the newest versions.
3. Run `uv build` and check that the wheel has the templates, static files, translations and migrations.
4. Commit and push to `master`.
5. If a project needs a fixed version, add a tag equal to `VERSION`, for example `0.7.15`, and push it.
