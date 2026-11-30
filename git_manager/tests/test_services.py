import os
import subprocess
import tempfile
import shutil
from unittest.mock import patch
from django.test import TestCase
from git_manager.services import GitService


class TestGitService(TestCase):
    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()
        os.chdir(self.temp_dir)
        os.system('git init -q')
        os.system('git config user.email "test@test.com"')
        os.system('git config user.name "Test"')
        with open('test.txt', 'w') as f:
            f.write('test content')
        os.system('git add .')
        os.system('git commit -q -m "Initial commit"')

    def tearDown(self):
        os.chdir('/')
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_is_git_repo(self):
        svc = GitService(self.temp_dir)
        self.assertTrue(svc.is_git_repo())

    def test_is_not_git_repo(self):
        temp_dir = tempfile.mkdtemp()
        svc = GitService(temp_dir)
        self.assertFalse(svc.is_git_repo())
        shutil.rmtree(temp_dir, ignore_errors=True)

    def test_get_current_branch(self):
        svc = GitService(self.temp_dir)
        branch = svc.get_current_branch()
        self.assertEqual(branch, 'master')

    def test_get_last_commit(self):
        svc = GitService(self.temp_dir)
        commit = svc.get_last_commit()
        self.assertIn('full_hash', commit)
        self.assertIn('message', commit)
        self.assertEqual(commit['message'], 'Initial commit')

    def test_get_status(self):
        svc = GitService(self.temp_dir)
        status = svc.get_status()
        self.assertIn('success', status)

    def test_add_remote(self):
        svc = GitService(self.temp_dir)
        result = svc.add_remote('origin', 'https://github.com/test/test.git')
        self.assertTrue(result['success'])

    def test_get_remotes(self):
        svc = GitService(self.temp_dir)
        svc.add_remote('origin', 'https://github.com/test/test.git')
        remotes = svc.get_remotes()
        self.assertTrue(len(remotes) > 0)

    def test_remove_remote(self):
        svc = GitService(self.temp_dir)
        svc.add_remote('test', 'https://github.com/test/test.git')
        result = svc.remove_remote('test')
        self.assertTrue(result['success'])

    def test_get_log(self):
        svc = GitService(self.temp_dir)
        logs = svc.get_log(5)
        self.assertIsInstance(logs, list)

    def test_list_tree_lists_root_entries(self):
        entries = GitService(self.temp_dir).list_tree('.')
        names = {e['name'] for e in entries}
        self.assertIn('test.txt', names)

    def test_list_tree_lists_subdirectory_contents(self):
        os.makedirs(os.path.join('src', 'nested'))
        with open(os.path.join('src', 'app.py'), 'w') as f:
            f.write('print("ok")\n')
        with open(os.path.join('src', 'nested', 'deep.py'), 'w') as f:
            f.write('print("deep")\n')
        os.system('git add .')
        os.system('git commit -q -m "Add src"')

        entries = GitService(self.temp_dir).list_tree('src')
        by_name = {e['name']: e for e in entries}

        self.assertEqual(set(by_name), {'app.py', 'nested'})
        self.assertEqual(by_name['app.py']['path'], 'src/app.py')
        self.assertEqual(by_name['nested']['type'], 'tree')

    def test_list_tree_accepts_trailing_slash(self):
        os.makedirs('src')
        with open(os.path.join('src', 'app.py'), 'w') as f:
            f.write('print("ok")\n')
        os.system('git add .')
        os.system('git commit -q -m "Add src"')

        entries = GitService(self.temp_dir).list_tree('src/')

        self.assertEqual([e['name'] for e in entries], ['app.py'])

    def test_push_requires_remote_and_branch(self):
        svc = GitService(self.temp_dir)
        result = svc.push('', '')
        self.assertFalse(result['success'])
        self.assertIn('required', result['stderr'])

    def test_get_ahead_behind_requires_params(self):
        svc = GitService(self.temp_dir)
        result = svc.get_ahead_behind('', '')
        self.assertFalse(result['success'])
        self.assertIn('required', result['stderr'])

    def test_get_ahead_behind_missing_remote_branch(self):
        svc = GitService(self.temp_dir)
        result = svc.get_ahead_behind('origin', 'main')
        self.assertFalse(result['success'])

    def test_invalid_repo_path_raises_error(self):
        with self.assertRaises(ValueError):
            GitService('')
        with self.assertRaises(ValueError):
            GitService(None)

    def test_nonexistent_path_raises_error(self):
        with self.assertRaises(FileNotFoundError):
            GitService('/nonexistent/path')


class TestAheadBehind(TestCase):
    """Vérifie le calcul ahead/behind avec de vrais dépôts Git locaux."""

    @staticmethod
    def _git(args, cwd):
        return subprocess.run(
            ['git', *args], cwd=cwd, check=True, capture_output=True, text=True
        )

    def _commit(self, repo, message):
        with open(os.path.join(repo, f'{message}.txt'), 'w') as f:
            f.write(message)
        self._git(['add', '.'], cwd=repo)
        self._git(['commit', '-q', '-m', message], cwd=repo)

    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()
        self.upstream = os.path.join(self.temp_dir, 'upstream.git')
        self.local = os.path.join(self.temp_dir, 'local')
        self.other = os.path.join(self.temp_dir, 'other')

        self._git(['init', '-q', '--bare', '-b', 'main', self.upstream],
                  cwd=self.temp_dir)
        os.makedirs(self.local)
        self._git(['init', '-q', '-b', 'main'], cwd=self.local)
        self._git(['config', 'user.email', 'test@test.com'], cwd=self.local)
        self._git(['config', 'user.name', 'Test'], cwd=self.local)
        self._commit(self.local, 'initial')
        self._git(['remote', 'add', 'origin', self.upstream], cwd=self.local)
        self._git(['push', '-q', '-u', 'origin', 'main'], cwd=self.local)

        self._git(['clone', '-q', self.upstream, self.other], cwd=self.temp_dir)
        self._git(['config', 'user.email', 'test@test.com'], cwd=self.other)
        self._git(['config', 'user.name', 'Test'], cwd=self.other)

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def _status(self):
        result = GitService(self.local).get_ahead_behind('origin', 'main')
        self.assertTrue(result['success'], result.get('stderr', ''))
        return result['ahead'], result['behind'], result['status']

    def test_synced(self):
        self.assertEqual(self._status(), (0, 0, 'ok'))

    def test_ahead_only(self):
        self._commit(self.local, 'local')
        self.assertEqual(self._status(), (1, 0, 'ahead'))

    def test_behind_only(self):
        self._commit(self.other, 'upstream')
        self._git(['push', '-q', 'origin', 'main'], cwd=self.other)
        self.assertEqual(self._status(), (0, 1, 'behind'))

    def test_diverged(self):
        self._commit(self.local, 'local')
        self._commit(self.other, 'upstream')
        self._git(['push', '-q', 'origin', 'main'], cwd=self.other)
        self.assertEqual(self._status(), (1, 1, 'diverged'))

    def test_fetch_can_be_skipped_when_already_done(self):
        svc = GitService(self.local)
        with patch.object(svc, 'fetch') as mock_fetch:
            result = svc.get_ahead_behind('origin', 'main', fetch=False)
        mock_fetch.assert_not_called()
        self.assertTrue(result['success'])
        self.assertEqual(result['status'], 'ok')

    def test_pull_ff_only_fast_forwards(self):
        self._commit(self.other, 'upstream')
        self._git(['push', '-q', 'origin', 'main'], cwd=self.other)

        result = GitService(self.local).pull('origin', 'main', ff_only=True)

        self.assertTrue(result['success'], result.get('stderr', ''))
        self.assertEqual(self._status(), (0, 0, 'ok'))

    def test_pull_ff_only_refuses_divergence(self):
        self._commit(self.local, 'local')
        self._commit(self.other, 'upstream')
        self._git(['push', '-q', 'origin', 'main'], cwd=self.other)

        result = GitService(self.local).pull('origin', 'main', ff_only=True)

        self.assertFalse(result['success'])
        self.assertEqual(self._status(), (1, 1, 'diverged'))

    def test_can_auto_pull_requires_clean_worktree(self):
        with open(os.path.join(self.local, 'initial.txt'), 'w') as f:
            f.write('modified')

        result = GitService(self.local).can_auto_pull('main')

        self.assertFalse(result['ok'])
        self.assertIn('non commit', result['reason'])

    def test_can_auto_pull_requires_current_branch(self):
        result = GitService(self.local).can_auto_pull('develop')

        self.assertFalse(result['ok'])
        self.assertIn('différente', result['reason'])

    def test_can_auto_pull_allows_clean_tree(self):
        result = GitService(self.local).can_auto_pull('main')

        self.assertTrue(result['ok'], result['reason'])

    def test_can_auto_push_allows_current_branch(self):
        result = GitService(self.local).can_auto_push('main')

        self.assertTrue(result['ok'], result['reason'])

    def test_can_auto_push_rejects_other_branch(self):
        result = GitService(self.local).can_auto_push('develop')

        self.assertFalse(result['ok'])


class TestInitRepo(TestCase):
    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()
        self.repo_path = os.path.join(self.temp_dir, 'new-repo')

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_init_repo_creates_directory(self):
        from git_manager.services import init_repo
        result = init_repo(self.repo_path)
        self.assertTrue(result['success'])
        self.assertTrue(os.path.isdir(self.repo_path))
        self.assertTrue(os.path.isdir(os.path.join(self.repo_path, '.git')))

    def test_init_repo_is_valid_git_repo(self):
        from git_manager.services import init_repo
        result = init_repo(self.repo_path)
        self.assertTrue(result['success'])
        svc = GitService(self.repo_path)
        self.assertTrue(svc.is_git_repo())

    def test_init_repo_has_initial_commit(self):
        from git_manager.services import init_repo
        init_repo(self.repo_path)
        svc = GitService(self.repo_path)
        commit = svc.get_last_commit()
        self.assertEqual(commit['message'], 'Initial commit')

    def test_init_repo_default_branch(self):
        from git_manager.services import init_repo
        init_repo(self.repo_path, default_branch='main')
        svc = GitService(self.repo_path)
        self.assertEqual(svc.get_current_branch(), 'main')

    def test_init_repo_deny_current_branch(self):
        from git_manager.services import init_repo
        init_repo(self.repo_path)
        svc = GitService(self.repo_path)
        result = svc._run(['git', 'config', 'receive.denyCurrentBranch'])
        self.assertTrue(result['success'])
        self.assertEqual(result['stdout'], 'updateInstead')

    def test_init_repo_custom_branch(self):
        from git_manager.services import init_repo
        result = init_repo(self.repo_path, default_branch='develop')
        self.assertTrue(result['success'])
        svc = GitService(self.repo_path)
        self.assertEqual(svc.get_current_branch(), 'develop')

    def test_init_repo_on_existing_non_git_directory(self):
        from git_manager.services import init_repo
        existing = os.path.join(self.temp_dir, 'existing-dir')
        os.makedirs(existing)
        result = init_repo(existing)
        self.assertTrue(result['success'])
        svc = GitService(existing)
        self.assertTrue(svc.is_git_repo())


class TestCloneRepo(TestCase):
    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()
        self.source_path = os.path.join(self.temp_dir, 'source')
        self.target_path = os.path.join(self.temp_dir, 'clone')
        os.makedirs(self.source_path)
        os.chdir(self.source_path)
        os.system('git init -q')
        os.system('git config user.email "test@test.com"')
        os.system('git config user.name "Test"')
        with open('file.txt', 'w') as f:
            f.write('hello')
        os.system('git add .')
        os.system('git commit -q -m "Initial"')

    def tearDown(self):
        os.chdir('/')
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_clone_local_repo(self):
        from git_manager.services import clone_repo
        result = clone_repo(self.source_path, self.target_path)
        self.assertTrue(result['success'])
        self.assertTrue(os.path.isdir(self.target_path))
        self.assertTrue(os.path.isdir(os.path.join(self.target_path, '.git')))
        svc = GitService(self.target_path)
        self.assertTrue(svc.is_git_repo())
        self.assertTrue(os.path.isfile(os.path.join(self.target_path, 'file.txt')))

    def test_clone_sets_receive_deny_current_branch(self):
        from git_manager.services import clone_repo
        clone_repo(self.source_path, self.target_path)
        svc = GitService(self.target_path)
        result = svc._run(['git', 'config', 'receive.denyCurrentBranch'])
        self.assertEqual(result['stdout'], 'updateInstead')

    def test_clone_sets_pull_rebase(self):
        from git_manager.services import clone_repo
        clone_repo(self.source_path, self.target_path)
        svc = GitService(self.target_path)
        result = svc._run(['git', 'config', 'pull.rebase'])
        self.assertEqual(result['stdout'], 'false')

    def test_clone_sets_git_identity(self):
        from git_manager.services import clone_repo
        clone_repo(self.source_path, self.target_path)
        svc = GitService(self.target_path)
        email = svc._run(['git', 'config', 'user.email'])['stdout']
        name = svc._run(['git', 'config', 'user.name'])['stdout']
        self.assertEqual(email, 'deploy@local.test')
        self.assertEqual(name, 'Git Manager')

    def test_clone_remote_name_custom(self):
        from git_manager.services import clone_repo
        result = clone_repo(self.source_path, self.target_path, remote_name='upstream')
        self.assertTrue(result['success'])
        svc = GitService(self.target_path)
        remotes = svc.get_remotes()
        self.assertEqual(remotes[0]['name'], 'upstream')

    def test_clone_invalid_url(self):
        from git_manager.services import clone_repo
        result = clone_repo('https://invalid.url/repo.git',
                            os.path.join(self.temp_dir, 'fail'))
        self.assertFalse(result['success'])
        self.assertIn('error', result)

