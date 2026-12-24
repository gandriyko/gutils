# AGENTS.md

Instructions for AI coding agents working in this repository. Human-oriented docs: `README.md`.

## Project

- `gutils` is a library of helpers for Django projects. It is not a site: there is no `manage.py` and no settings module.
- Other projects install it from git, with uv or pip, most of them without a fixed version. **A push to `master` reaches them at their next install.**
- Package code: `gutils/`. Tests: `tests/`. Templates in `gutils/templates/` are Jinja2 (`django_jinja`). Translations: `gutils/locale/` (`uk`, `ru`).
- Dependencies are managed with **uv** (`pyproject.toml` + `uv.lock`). There is no `requirements.txt`, `setup.py` or `setup.cfg`.

## Commands

```sh
uv sync                                            # .venv with the dev group
uv run python -m unittest discover -s tests -t .   # tests
uvx flake8 <changed files>                         # lint; settings in .flake8
uv lock --check                                    # uv.lock matches pyproject.toml
uv build                                           # wheel and sdist in dist/
```

Tests on the oldest and the newest checked versions:

```sh
uv run --isolated --no-dev --group test -p 3.8 --with 'Django~=3.2.0' python -m unittest discover -s tests -t .
uv run --isolated --no-dev --group test -p 3.14 --with 'Django~=6.0.0' python -m unittest discover -s tests -t .
```

- Add development packages with `uv add --group dev <pkg>`. Never edit `uv.lock` by hand. Commit `pyproject.toml` and `uv.lock` together.
- `tests/__init__.py` has the Django settings of the tests. The tests cover `gutils.telegram`, `gutils.archiver` and some functions of other modules. After a change in untested code, add a test or say what you did not verify.

## Compatibility

- Library code must work on Python 3.7+ and Django 3.2+. Do not use newer syntax or API, for example `str.removeprefix` or `match`.
- Do not add a runtime dependency to `[project] dependencies` and do not make a version stricter without the user's decision. Projects pin their own versions.
- A module that needs an optional package must not break the import of other modules. Import a rarely needed package inside the function, as `gutils.telegram` does with `requests`.
- `Unidecode` is a dependency because `import gutils` needs it. It has no version limit: projects pin different versions.
- Read a new setting with `getattr(settings, NAME, default)` at call time. A project that does not set it must work as before.
- Do not rename or remove public names, template names, URL names or settings: other projects use them.
- A new file type inside `gutils/` must be in the wheel. After a change in packaging, compare the wheel with `git ls-files gutils`.

## Conventions

- `VERSION` is the only place with the version. Change it for every release. Release steps: `README.md`.
- User-facing strings go through Django i18n (`gettext`) with English source text. The Telegram alert is Ukrainian by design.
- Document a new setting, module or public feature in `README.md`.
- Never hardcode or log secrets. Do not log exception text that can contain a token.
- Redirect to a value from the request only through `get_same_site_url`. Take the visitor address only from `get_ip`.
- Do not mass-reformat. Lint only the files you change.

## Do not touch

- `venv/`: the user's old environment, git-ignored. uv uses `.venv/`.
- Applied migrations in `gutils/migrations/`. A model change needs a new migration.
- Third-party files in `gutils/static/`, unless the task is to update them.
- Other projects in the parent folder: read only, and never read `.env` files.

## Git

- Ask the user before every push, and before every tag. Commit only when the user asks.
