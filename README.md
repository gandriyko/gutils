# gultis
Various utilities for gshop framework

## Telegram alerts

`gutils.telegram` sends alerts to the site owner's Telegram chat. It does not depend on the mail server.
It needs the `requests` package. Alerts are off until both the token and the chat are set.

### Settings

| Setting | Default | Meaning |
| --- | --- | --- |
| `TELEGRAM_BOT_TOKEN` | empty | Token of the bot. Keep it out of the repository. |
| `TELEGRAM_CHAT_ID` | empty | Chat that gets the alerts. |
| `GUTILS_TELEGRAM_SITENAME` | `SITENAME`, else `Site` | Site name in the error alerts. |

### Server errors

`TelegramHandler` reports the errors that Django logs to `django.request`: the exception type, the file and
line, the method and the path. It does not send the exception text or the query string.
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
    send_alert(f'Shop: курси не оновлено. {describe_exception(e)}', key='rates', cooldown=24 * 3600)
```

`send_alert` sends the text as given, returns `True` on success and never raises. Alerts with the same `key`
are sent at most once per `cooldown` (seconds, 3600 by default); without a `key` every alert is sent.
Do not put email addresses, passwords or message contents into the text.

### Tests

`python -m unittest tests/test_telegram.py` (needs `Django`, `requests` and `Unidecode`; sends nothing to Telegram).
