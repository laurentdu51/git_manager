# Git Manager App — Agent Guide

## Overview
Django 6.0 web app that manages multiple Git repos: dashboard, remote management, SSH key relay, monitoring, push logs, and notifications (Slack/email). All user-facing strings are in French.

## Tech Stack
- **Python 3.12 / Django >=6.0,<6.1**
- **DB**: SQLite (default) or PostgreSQL (if `DATABASE_URL` set)
- **Server**: Gunicorn + Whitenoise (static files). No ASGI.
- **Frontend**: Server-rendered Django templates + vanilla JS + plain CSS (dark/light theme via CSS variables). No JS build step.
- **Docker**: `python:3.12-slim` base, compose with SSH + cron.
- **CI**: GitHub Actions (`tests.yml`): compileall, full test suite, migration check.

## Project Structure
```
config/          — Django project settings (settings.py, urls.py, wsgi.py)
git_manager/     — Single Django app
├── models.py    — 5 models: SshKey, GitRepo, GitRemote, PushLog, RemoteMonitor
├── views.py     — Dashboard, repos, remotes, push, logs, API, monitoring
├── ssh_views.py — SSH key management views
├── forms.py     — Form classes + validators
├── services.py  — GitService (subprocess calls to git)
├── ssh_service.py — SSH key operations
├── middleware.py — LoginRequiredMiddleware, API auth, rate-limiting
├── utils.py      — server IP detection, trusted client IP
├── notifications.py — Slack + email alerts
├── urls.py      — All URL patterns (app_name='git_manager')
├── management/commands/ — check_remotes.py, sync_repos.py
├── templates/git_manager/ — 11 HTML templates
├── static/git_manager/ — css/style.css, js/app.js
└── tests/       — test_forms, test_models, test_services, test_views, test_middleware
docker/          — Dockerfile, entrypoint.sh
```

## Key Commands
```bash
# Run all tests
python manage.py test --verbosity=2

# Run a specific test file
python manage.py test git_manager.tests.test_services --verbosity=2

# Check remote status (+ optional auto pull/push per remote)
python manage.py check_remotes [--verbose] [--alerts-only]

# Sync repos from /repos folder
python manage.py sync_repos [--dry-run]

# Run dev server
python manage.py runserver 0.0.0.0:8000

# Syntax check (no linter configured):
python -m compileall -q manage.py config git_manager

# Verify migrations are in sync
python manage.py makemigrations --check --dry-run

# Run via Docker
docker compose up -d --build

# Enter container
docker compose exec web bash
```

## Code Conventions
- **snake_case** for Python files, functions, vars; **PascalCase** for classes
- **camelCase** for JS functions
- 4-space indentation, ~80-100 char lines
- Single quotes in Python, double quotes in templates/JS
- Type hints used in `services.py` and `ssh_service.py` (not consistent everywhere)
- User-facing strings: **French** (model verbose names, form labels, UI text, error messages)
- Code identifiers, comments, logs: **English**
- App verbose_name: `Gestionnaire Git`

## Models
- **SshKey**: name (unique), key_path, public_key, fingerprint, created_at
- **GitRepo**: name (unique), path, description, is_active, created_at
- **GitRemote**: repo (FK), name, url, branch, ssh_key (FK SET_NULL), is_active, use_force, auto_pull, auto_push, created_at, updated_at
- **PushLog**: repo/remote (FK SET_NULL), action (push/pull/fetch/test/check), status (success/error/pending), triggered_by (manual/scheduler/webhook/api), commit_hash, commit_message, output, error_output, created_at
- **RemoteMonitor**: remote (OneToOne), status (ok/error/ahead/behind/diverged/unknown), ssh_reachable, commits_ahead, commits_behind, last_check, last_error, check_duration_ms

## Key Patterns
- **GitService** (`services.py`): wraps `git` subprocess calls. Constructor: `repo_path`, optional `ssh_key_path`. Methods: `is_git_repo()`, `get_status()`, `get_current_branch()`, `get_last_commit()`, `get_remotes()`, `add_remote()`, `remove_remote()`, `fetch()`, `pull()`, `push()`, `create_backup_tag()`, `get_log()`, `get_ahead_behind(..., fetch=True)`, `get_ahead_behind_cached()`, `list_tree()`, `list_remote_branches()`. Module helpers: `init_repo()`, `clone_repo()`.
- **SSH relay**: local machine → Git Manager (SSH port 2222) → GitHub/GitLab. Managed via `ssh_service.py`; host keys are verified (`StrictHostKeyChecking=yes`) via `known_hosts`.
- **API auth**: `LoginRequiredMiddleware` requires a Django session everywhere except healthcheck, admin and static. `/api/` also accepts `Authorization: Bearer <token>` (`@api_auth_required`) and applies `@rate_limit` (30–60 req/min). State-changing views use `@require_POST` + CSRF.
- **Notifications**: `notifications.py` sends Slack webhook or email alerts for remote failures.
- **Cache**: file-based cache in `data/cache` (shared by Gunicorn workers), 300s timeout for ahead/behind.
- **Client IP**: `utils.get_client_ip()` ignores `X-Forwarded-For` unless `TRUST_X_FORWARDED_FOR` is enabled and `REMOTE_ADDR` matches `TRUSTED_PROXY_IPS`.
- **Docker entrypoint**: injects SSH key, runs migrate, sync_repos, collectstatic, sets up `flock`-protected cron for check_remotes, starts gunicorn. Migrations are generated in development only (checked in CI).

## Configuration (`.env`)
| Variable | Default | Notes |
|---|---|---|
| `SECRET_KEY` | (required) | Change in production |
| `DEBUG` | `False` | |
| `ALLOWED_HOSTS` | `localhost,127.0.0.1,*` | |
| `DB_ENGINE` | `sqlite` | Documented only; settings use `DATABASE_URL` |
| `DATABASE_URL` | (optional) | If set, switches to PostgreSQL |
| `SQLITE_PATH` | `data/db.sqlite3` | SQLite database path |
| `CACHE_DIR` | `data/cache` | File-based cache directory |
| `SERVER_HOST` | (optional) | Public relay host used in SSH commands |
| `TRUST_X_FORWARDED_FOR` | `false` | Trust proxy header (behind trusted proxy only) |
| `TRUSTED_PROXY_IPS` | empty | Proxy IPs/CIDRs allowed to set XFF |
| `GIT_USER_EMAIL` | `deploy@local.test` | |
| `GIT_USER_NAME` | `Git Manager` | |
| `ENABLE_SSH_SERVER` | `false` | Starts sshd in container |
| `SSH_PORT` | `2222` | |
| `API_TOKEN` | (optional) | Bearer token auth |
| `SLACK_WEBHOOK_URL` | (optional) | Webhook URL for alerts |
| `ALERT_EMAIL_TO` | (optional) | Email recipient for alerts |

## URLs
```
/                          — Dashboard
/repos/                    — Repo list
/repos/<pk>/               — Repo detail
/repos/<pk>/tree/          — Git tree JSON (GET)
/remotes/                  — Remote management
/monitors/                 — Remote monitoring
/logs/                     — Push log history (paginated)
/logs/file/, /logs/file/raw/ — Application log viewer
/ssh/, /ssh/local/         — SSH key management and relay guide
/api/health/               — Health check (public)
/api/status/               — Status JSON
/api/repos/ids/            — Repo IDs JSON
/api/repos/<pk>/ssh/       — SSH config JSON
/api/check-remotes/        — Trigger remote check (POST, login required)
```
