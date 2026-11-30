import shutil
import tempfile
from io import StringIO
from unittest.mock import MagicMock, patch

from django.core.management import call_command
from django.test import TestCase

from git_manager.management.commands import check_remotes as check_remotes_module
from git_manager.models import GitRemote, GitRepo, PushLog, RemoteMonitor


class TestCheckRemotesAutoSync(TestCase):
    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()
        self.repo = GitRepo.objects.create(
            name='auto-repo', path=self.temp_dir, is_active=True)
        self.remote = GitRemote.objects.create(
            repo=self.repo, name='origin',
            url='https://github.com/user/repo.git', branch='main',
        )

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def _run(self, svc):
        stdout = StringIO()
        with patch.object(check_remotes_module, 'GitService', return_value=svc), \
                patch.object(check_remotes_module, 'send_alerts') as send_alerts:
            call_command('check_remotes', stdout=stdout)
        return send_alerts

    def _service(self):
        svc = MagicMock()
        svc.fetch.return_value = {'success': True, 'stdout': '', 'stderr': ''}
        svc.can_auto_pull.return_value = {'ok': True, 'reason': ''}
        svc.can_auto_push.return_value = {'ok': True, 'reason': ''}
        svc.get_last_commit.return_value = {
            'full_hash': 'abc123', 'message': 'local commit'}
        return svc

    def test_auto_pull_fast_forwards_and_logs(self):
        self.remote.auto_pull = True
        self.remote.save()
        svc = self._service()
        svc.get_ahead_behind.side_effect = [
            {'success': True, 'status': 'behind', 'ahead': 0, 'behind': 2},
            {'success': True, 'status': 'ok', 'ahead': 0, 'behind': 0},
        ]
        svc.pull.return_value = {'success': True, 'stdout': 'Fast-forward', 'stderr': ''}

        send_alerts = self._run(svc)

        svc.pull.assert_called_once_with('origin', 'main', ff_only=True)
        log = PushLog.objects.get(remote=self.remote, action='pull')
        self.assertEqual(log.status, 'success')
        self.assertEqual(log.triggered_by, 'scheduler')
        monitor = RemoteMonitor.objects.get(remote=self.remote)
        self.assertEqual(monitor.status, 'ok')
        self.assertEqual(monitor.commits_behind, 0)
        send_alerts.assert_not_called()

    def test_auto_pull_blocked_by_dirty_worktree(self):
        self.remote.auto_pull = True
        self.remote.save()
        svc = self._service()
        svc.get_ahead_behind.return_value = {
            'success': True, 'status': 'behind', 'ahead': 0, 'behind': 1}
        svc.can_auto_pull.return_value = {
            'ok': False, 'reason': 'Le dépôt contient des modifications non commitées'}

        send_alerts = self._run(svc)

        svc.pull.assert_not_called()
        self.assertFalse(PushLog.objects.filter(action='pull').exists())
        monitor = RemoteMonitor.objects.get(remote=self.remote)
        self.assertEqual(monitor.status, 'behind')
        alerts = send_alerts.call_args[0][0]
        self.assertEqual(alerts[0]['status'], 'pull_blocked')

    def test_auto_push_pushes_without_force(self):
        self.remote.auto_push = True
        self.remote.save()
        svc = self._service()
        svc.get_ahead_behind.side_effect = [
            {'success': True, 'status': 'ahead', 'ahead': 1, 'behind': 0},
            {'success': True, 'status': 'ok', 'ahead': 0, 'behind': 0},
        ]
        svc.push.return_value = {'success': True, 'stdout': 'Pushed', 'stderr': ''}

        send_alerts = self._run(svc)

        svc.push.assert_called_once_with('origin', 'main', force=False)
        log = PushLog.objects.get(remote=self.remote, action='push')
        self.assertEqual(log.status, 'success')
        self.assertEqual(log.triggered_by, 'scheduler')
        self.assertEqual(log.commit_hash, 'abc123')
        monitor = RemoteMonitor.objects.get(remote=self.remote)
        self.assertEqual(monitor.status, 'ok')
        send_alerts.assert_not_called()

    def test_auto_push_failure_is_alerted(self):
        self.remote.auto_push = True
        self.remote.save()
        svc = self._service()
        svc.get_ahead_behind.return_value = {
            'success': True, 'status': 'ahead', 'ahead': 1, 'behind': 0}
        svc.push.return_value = {
            'success': False, 'stdout': '', 'stderr': 'rejected'}

        send_alerts = self._run(svc)

        monitor = RemoteMonitor.objects.get(remote=self.remote)
        self.assertEqual(monitor.status, 'ahead')
        alerts = send_alerts.call_args[0][0]
        self.assertEqual(alerts[0]['status'], 'push_failed')

    def test_both_enabled_pulls_then_pushes(self):
        self.remote.auto_pull = True
        self.remote.auto_push = True
        self.remote.save()
        svc = self._service()
        svc.get_ahead_behind.side_effect = [
            {'success': True, 'status': 'behind', 'ahead': 0, 'behind': 1},
            {'success': True, 'status': 'ahead', 'ahead': 1, 'behind': 0},
            {'success': True, 'status': 'ok', 'ahead': 0, 'behind': 0},
        ]
        svc.pull.return_value = {'success': True, 'stdout': 'Fast-forward', 'stderr': ''}
        svc.push.return_value = {'success': True, 'stdout': 'Pushed', 'stderr': ''}

        send_alerts = self._run(svc)

        svc.pull.assert_called_once_with('origin', 'main', ff_only=True)
        svc.push.assert_called_once_with('origin', 'main', force=False)
        self.assertEqual(PushLog.objects.filter(action='pull').count(), 1)
        self.assertEqual(PushLog.objects.filter(action='push').count(), 1)
        send_alerts.assert_not_called()

    def test_diverged_is_never_auto_synced(self):
        self.remote.auto_pull = True
        self.remote.auto_push = True
        self.remote.save()
        svc = self._service()
        svc.get_ahead_behind.return_value = {
            'success': True, 'status': 'diverged', 'ahead': 1, 'behind': 1}

        send_alerts = self._run(svc)

        svc.pull.assert_not_called()
        svc.push.assert_not_called()
        alerts = send_alerts.call_args[0][0]
        self.assertEqual(alerts[0]['status'], 'diverged')
