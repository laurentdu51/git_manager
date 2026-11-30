"""
Commande Django pour vérifier l'état des remotes Git.
Usage: python manage.py check_remotes
"""
import sys
import os
import logging
from pathlib import Path

from django.core.management.base import BaseCommand
from django.utils import timezone
from django.db import transaction

# Ajouter le parent au path pour importer les modèles
sys.path.insert(0, str(Path(__file__).parent.parent.parent.parent))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'git_manager.settings')

import django
django.setup()

from git_manager.models import GitRepo, GitRemote, PushLog, RemoteMonitor
from git_manager.services import GitService
from git_manager.notifications import send_alerts

logger = logging.getLogger('git_manager')


class Command(BaseCommand):
    help = 'Vérifie l\'état de tous les remotes Git et stocke les résultats'

    def add_arguments(self, parser):
        parser.add_argument(
            '--verbose',
            action='store_true',
            help='Affiche les détails des vérifications',
        )
        parser.add_argument(
            '--alerts-only',
            action='store_true',
            help='Affiche uniquement les remotes avec des alertes',
        )

    def _auto_pull(self, svc, repo, remote):
        """Tente une mise à jour fast-forward du dépôt local."""
        guard = svc.can_auto_pull(remote.branch)
        if not guard['ok']:
            return {
                'attempted': False, 'success': False, 'skipped': True,
                'reason': guard['reason'],
            }

        result = svc.pull(remote.name, remote.branch, ff_only=True)
        PushLog.objects.create(
            repo=repo,
            remote=remote,
            action='pull',
            repo_name=repo.name,
            remote_name=remote.name,
            branch=remote.branch,
            status='success' if result['success'] else 'error',
            output=result.get('stdout', ''),
            error_output=result.get('stderr', ''),
            triggered_by='scheduler',
        )
        return {
            'attempted': True,
            'success': result['success'],
            'skipped': False,
            'reason': result.get('stderr', ''),
        }

    def _auto_push(self, svc, repo, remote):
        """Tente de pousser les commits locaux, sans jamais forcer."""
        guard = svc.can_auto_push(remote.branch)
        if not guard['ok']:
            return {
                'attempted': False, 'success': False, 'skipped': True,
                'reason': guard['reason'],
            }

        last = svc.get_last_commit()
        result = svc.push(remote.name, remote.branch, force=False)
        PushLog.objects.create(
            repo=repo,
            remote=remote,
            action='push',
            repo_name=repo.name,
            remote_name=remote.name,
            branch=remote.branch,
            commit_hash=last.get('full_hash', ''),
            commit_message=last.get('message', ''),
            status='success' if result['success'] else 'error',
            output=result.get('stdout', ''),
            error_output=result.get('stderr', ''),
            triggered_by='scheduler',
        )
        return {
            'attempted': True,
            'success': result['success'],
            'skipped': False,
            'reason': result.get('stderr', ''),
        }

    def handle(self, *args, **options):
        verbose = options.get('verbose', False)
        alerts_only = options.get('alerts_only', False)
        
        self.stdout.write('🔍 Vérification des remotes Git...')
        
        alerts = []
        checked = 0
        errors = 0
        
        repos = GitRepo.objects.filter(is_active=True)
        total_repos = repos.count()
        
        for repo in repos:
            if not os.path.exists(repo.path):
                self.stdout.write(self.style.WARNING(f'  ⚠️ Chemin introuvable: {repo.path}'))
                errors += 1
                continue
                
            for remote in repo.remotes.filter(is_active=True):
                checked += 1
                # Chaque remote peut utiliser sa propre clé SSH.
                key_path = remote.ssh_key.key_path if remote.ssh_key else None
                svc = GitService(repo.path, key_path)

                try:
                    # Fetch pour avoir les dernières infos
                    fetch_result = svc.fetch(remote.name)
                    if not fetch_result['success']:
                        self.stdout.write(self.style.WARNING(f'  ⚠️ Fetch failed: {remote.name} — {fetch_result["stderr"]}'))
                        with transaction.atomic():
                            monitor, _ = RemoteMonitor.objects.get_or_create(remote=remote)
                            monitor.status = 'error'
                            monitor.last_error = fetch_result['stderr']
                            monitor.last_check = timezone.now()
                            monitor.save()
                        alerts.append({
                            'repo': repo.name, 'remote': remote.name,
                            'branch': remote.branch, 'status': 'error',
                            'ahead': 0, 'behind': 0,
                            'error': fetch_result['stderr'],
                        })
                        continue

                    # Le fetch vient d'être fait : éviter un second fetch inutile.
                    result = svc.get_ahead_behind(remote.name, remote.branch, fetch=False)

                    status = result.get('status', 'unknown')
                    ahead = result.get('ahead', 0)
                    behind = result.get('behind', 0)
                    auto_failure = None

                    # Mise à jour automatique : uniquement en retard, sans
                    # commit local, en fast-forward et sur la même branche.
                    if remote.auto_pull and status == 'behind':
                        outcome = self._auto_pull(svc, repo, remote)
                        if outcome['success']:
                            refreshed = svc.get_ahead_behind(
                                remote.name, remote.branch, fetch=False)
                            if refreshed.get('success'):
                                status = refreshed['status']
                                ahead = refreshed['ahead']
                                behind = refreshed['behind']
                            else:
                                status, ahead, behind = 'ok', 0, 0
                            if verbose or alerts_only:
                                self.stdout.write(
                                    f'  ⬇️ Pull auto OK: {repo.name}/{remote.name} '
                                    f'({remote.branch})')
                        else:
                            auto_failure = ('pull', outcome)
                            if verbose or alerts_only:
                                self.stdout.write(self.style.WARNING(
                                    f'  ⚠️ Pull auto bloqué: {repo.name}/{remote.name} '
                                    f'— {outcome["reason"]}'))

                    # Auto-push : uniquement en avance, jamais en divergence,
                    # et jamais avec --force.
                    if remote.auto_push and status == 'ahead':
                        outcome = self._auto_push(svc, repo, remote)
                        if outcome['success']:
                            refreshed = svc.get_ahead_behind(
                                remote.name, remote.branch, fetch=False)
                            if refreshed.get('success'):
                                status = refreshed['status']
                                ahead = refreshed['ahead']
                                behind = refreshed['behind']
                            else:
                                status, ahead, behind = 'ok', 0, 0
                            if verbose or alerts_only:
                                self.stdout.write(
                                    f'  ⬆️ Push auto OK: {repo.name}/{remote.name} '
                                    f'({remote.branch})')
                        else:
                            auto_failure = ('push', outcome)
                            if verbose or alerts_only:
                                self.stdout.write(self.style.WARNING(
                                    f'  ⚠️ Push auto bloqué: {repo.name}/{remote.name} '
                                    f'— {outcome["reason"]}'))

                    last_error = '' if status == 'ok' else result.get('stderr', '')
                    if auto_failure:
                        last_error = auto_failure[1].get('reason') or last_error

                    # Mettre à jour le monitor
                    with transaction.atomic():
                        monitor, _ = RemoteMonitor.objects.get_or_create(remote=remote)
                        monitor.commits_ahead = ahead
                        monitor.commits_behind = behind
                        monitor.status = status
                        monitor.last_check = timezone.now()
                        monitor.last_error = last_error
                        monitor.save()

                    # Afficher selon les options
                    if status != 'ok' or auto_failure:
                        alert = {
                            'repo': repo.name,
                            'remote': remote.name,
                            'branch': remote.branch,
                            'status': status,
                            'ahead': ahead,
                            'behind': behind,
                        }
                        if auto_failure:
                            action, outcome = auto_failure
                            alert['status'] = (
                                f'{action}_blocked' if outcome.get('skipped')
                                else f'{action}_failed'
                            )
                            if outcome.get('reason'):
                                alert['error'] = outcome['reason']
                        alerts.append(alert)

                        if verbose or alerts_only:
                            emoji = {
                                'ahead': '⬆️',
                                'behind': '⬇️',
                                'diverged': '⚠️',
                                'pull_failed': '❌',
                                'pull_blocked': '⛔',
                                'push_failed': '❌',
                                'push_blocked': '⛔',
                            }.get(alert['status'], '❓')
                            self.stdout.write(
                                f'  {emoji} {repo.name}/{remote.name} → {alert["status"]} '
                                f'(ahead={ahead}, behind={behind})'
                            )
                    else:
                        if verbose and not alerts_only:
                            self.stdout.write(f'  ✅ {repo.name}/{remote.name} → OK')

                except Exception as e:
                    errors += 1
                    self.stdout.write(self.style.ERROR(f'  ❌ Erreur {remote.name}: {e}'))
                    logger.error(f'Erreur check remote {remote.name}: {e}')
        
        # Résumé
        self.stdout.write('')
        self.stdout.write(f'📊 Résumé: {checked} remotes vérifiés, {len(alerts)} alertes, {errors} erreurs')
        
        if alerts:
            self.stdout.write(self.style.WARNING(f'⚠️ {len(alerts)} remote(s) nécessitent attention:'))
            for a in alerts:
                self.stdout.write(f'   - {a["repo"]}/{a["remote"]} ({a["branch"]}): {a["status"]}')
        
        # Envoyer les notifications si des alertes
        if alerts:
            send_alerts(alerts)
