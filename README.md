# Git Manager

Relai Git multi-dépôts avec interface web, gestion de clés SSH, surveillance de remotes et notifications.

## Architecture

```
Machine locale  ── git push ──▶  Git Manager (relai)  ── git push ──▶  GitHub/GitLab
                                      │
                                 ┌────┴────┐
                                 │   Web   │  Dashboard, logs, monitoring
                                 ├─────────┤
                                 │   API   │  Status, SSH config (rate-limited)
                                 ├─────────┤
                                 │  SSH    │  Server relai (port 2222)
                                 └─────────┘
```

## Stack

- Python 3.12 / Django >=6.0,<6.1
- SQLite (PostgreSQL optionnel)
- Gunicorn + Whitenoise
- Docker / docker-compose
- Aucun framework JS — vanilla JS + CSS inline

## Démarrage rapide

```bash
cp .env.example .env
# Éditer .env : SECRET_KEY, REPOS_PATH, etc.
docker compose up -d --build
```

Accès : `http://localhost:8000`

## Configuration

| Variable | Défaut | Description |
|----------|--------|-------------|
| `SECRET_KEY` | — | Clé secrète Django (obligatoire) |
| `DEBUG` | `False` | Mode debug |
| `ALLOWED_HOSTS` | `localhost,127.0.0.1` | Hôtes autorisés |
| `REPOS_PATH` | — | Chemin hôte des dépôts Git à monter |
| `SQLITE_PATH` | `/app/data/db.sqlite3` | Base SQLite |
| `CACHE_DIR` | `/app/data/cache` | Cache fichier partagé entre workers |
| `SERVER_HOST` | (automatique) | Hôte public affiché dans les commandes SSH |
| `TRUST_X_FORWARDED_FOR` | `false` | Faire confiance à X-Forwarded-For (derrière proxy uniquement) |
| `TRUSTED_PROXY_IPS` | vide | IPs/CIDR des proxies autorisés |
| `DATABASE_URL` | — | PostgreSQL (optionnel, écrase SQLite) |
| `ENABLE_SSH_SERVER` | `false` | Activer le serveur SSH relai |
| `SSH_PORT` | `2222` | Port SSH externe |
| `API_TOKEN` | — | Token Bearer pour les endpoints API |
| `SLACK_WEBHOOK_URL` | — | Webhook Slack pour alertes |
| `ALERT_EMAIL_TO` | — | Email pour alertes |
| `CRON_SCHEDULE` | `*/15 * * * *` | Fréquence `check_remotes` |

## Commandes

```bash
# Vérifier l'état des remotes
python manage.py check_remotes [--verbose] [--alerts-only]

# Synchroniser les dépôts du dossier /repos
python manage.py sync_repos [--dry-run]

# Planification cron (hors Docker)
echo "*/15 * * * * $(pwd)/scripts/check_remotes_cron.sh" | crontab -
```

### Synchronisation automatique

Chaque remote peut activer séparément, dans son formulaire d'édition :

- **Pull automatique** : si le dépôt local est uniquement en retard (`behind`), `check_remotes` tente un `git pull --ff-only`.
- **Push automatique** : si le dépôt local est uniquement en avance (`ahead`), `check_remotes` pousse les commits locaux, **sans jamais forcer**.

Garde-fous appliqués avant toute action automatique :

- la branche locale doit être identique à la branche cible du remote ;
- aucune opération Git (merge/rebase) ne doit être en cours ;
- le pull exige un arbre de travail propre (fichiers suivis) ;
- une divergence (`ahead > 0` et `behind > 0`) n'est jamais synchronisée automatiquement : une alerte est émise ;
- chaque opération est tracée dans `PushLog` avec `triggered_by=scheduler`.

## Tests

```bash
python manage.py test --verbosity=2
```

La suite couvre les formulaires, modèles, services Git, vues, authentification, middleware et monitoring.

## API

| Endpoint | Rate limit | Auth | Description |
|----------|-----------|------|-------------|
| `GET /api/health/` | — | — | Healthcheck |
| `GET /api/status/` | 30/min | Token | Statut de tous les dépôts |
| `GET /api/repos/ids/` | 60/min | Token | Liste id/name des dépôts |
| `GET /api/repos/<pk>/ssh/` | 30/min | Token | Config SSH pour un dépôt |
| `GET /api/check-remotes/` | 10/min | Login | Vérification des remotes (login requis) |

L'interface web nécessite une connexion Django (`/admin/login/`). Les endpoints `/api/` (sauf `/api/health/`) acceptent soit un token Bearer valide, soit une session connectée ; sans `API_TOKEN` configuré, ils exigent une session.

L'authentification API se fait via header : `Authorization: Bearer <token>`

## Fonctionnalités

- **Dashboard** — Vue d'ensemble des dépôts, statuts git, push rapide
- **Gestion de dépôts** — Ajout/suppression, détection automatique depuis `/repos/`
- **Remotes** — Ajout/édition/suppression, push/pull/fetch, test SSH
- **Clés SSH** — Génération, import, renommage, suppression, association aux remotes
- **Surveillance** — Vérification périodique des remotes (ahead/behind/diverged), notifications Slack/email
- **Logs** — Historique des actions, filtrage par statut, logs applicatifs
- **SSH Local** — Guide de configuration pour connexion locale → relai → GitHub
- **Backup auto** — Tag git `backup-YYYYMMDD-HHMMSS` avant chaque push manuel
- **Thème dark/light** — Toggle sauvegardé dans localStorage

## Kubernetes

Le Secret `git-manager-secret` n'est pas versionné : `kubernet/secret.yaml` est ignoré par Git et retiré de `kustomization.yaml`. Créez-le directement dans le cluster (le modèle `kubernet/secret.yaml.example` ne contient que des valeurs factices) :

```bash
kubectl -n git-manager create secret generic git-manager-secret \
  --from-literal=SECRET_KEY="$(openssl rand -hex 32)" \
  --from-literal=API_TOKEN="$(openssl rand -hex 24)" \
  --dry-run=client -o yaml | kubectl apply -f -
```

Avec Argo CD (`prune: true`), l'ancien Secret autrefois présent dans Git sera supprimé au prochain sync : recréez-le juste après, avant le redémarrage du déploiement.

Le cache est stocké dans `/app/data/cache` (partagé entre les workers d'un même pod) et le cron de surveillance est protégé par `flock`. Si vous scalez sur plusieurs nœuds avec des volumes distincts, remplacez le cache fichier par Redis partagé.

⚠️ La `SECRET_KEY` historiquement committée dans `kubernet/secret.yaml` doit être considérée comme compromise. Remplacez-la (les sessions existantes seront invalidées) et faites de même pour tout `API_TOKEN` utilisé.
