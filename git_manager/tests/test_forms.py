import tempfile
import os
from django.test import TestCase
from git_manager.forms import (
    validate_repo_name,
    validate_git_path,
    validate_remote_name,
    validate_git_url,
    validate_ssh_key_path,
    GitRepoForm,
    GitRemoteForm,
    CreateRepoForm,
    CloneRepoForm,
)
from django.core.exceptions import ValidationError
from git_manager.forms import _derive_repo_name


class TestValidators(TestCase):

    def test_validate_repo_name_valid(self):
        self.assertIsNone(validate_repo_name('my-repo'))
        self.assertIsNone(validate_repo_name('repo_123'))

    def test_validate_repo_name_too_short(self):
        with self.assertRaises(ValidationError):
            validate_repo_name('a')

    def test_validate_repo_name_invalid_chars(self):
        with self.assertRaises(ValidationError):
            validate_repo_name('repo@invalid')

    def test_validate_git_path_nonexistent(self):
        with self.assertRaises(ValidationError):
            validate_git_path('/nonexistent/path')

    def test_validate_remote_name_valid(self):
        self.assertIsNone(validate_remote_name('origin'))
        self.assertIsNone(validate_remote_name('backup-repo'))

    def test_validate_remote_name_empty(self):
        with self.assertRaises(ValidationError):
            validate_remote_name('')

    def test_validate_git_url_valid(self):
        self.assertIsNone(validate_git_url('https://github.com/user/repo'))
        self.assertIsNone(validate_git_url('git@github.com:user/repo.git'))
        self.assertIsNone(validate_git_url('ssh://git@github.com/user/repo'))

    def test_validate_git_url_invalid(self):
        with self.assertRaises(ValidationError):
            validate_git_url('not-a-url')

    def test_validate_git_url_empty(self):
        with self.assertRaises(ValidationError):
            validate_git_url('')


class TestGitRepoForm(TestCase):

    def test_valid_form(self):
        temp_dir = tempfile.mkdtemp()
        form = GitRepoForm({
            'name': 'test-repo',
            'path': temp_dir,
            'description': 'Test description'
        })
        self.assertTrue(form.is_valid())

    def test_invalid_name(self):
        temp_dir = tempfile.mkdtemp()
        form = GitRepoForm({
            'name': 'a',
            'path': temp_dir,
            'description': 'Test'
        })
        self.assertFalse(form.is_valid())
        self.assertIn('name', form.errors)


class TestGitRemoteForm(TestCase):

    def test_valid_form(self):
        form = GitRemoteForm({
            'name': 'origin',
            'url': 'https://github.com/user/repo.git',
            'branch': 'main',
            'use_force': False,
        })
        self.assertTrue(form.is_valid())

    def test_auto_sync_flags_are_optional(self):
        form = GitRemoteForm({
            'name': 'origin',
            'url': 'https://github.com/user/repo.git',
            'branch': 'main',
            'auto_pull': True,
            'auto_push': True,
        })
        self.assertTrue(form.is_valid())
        self.assertTrue(form.cleaned_data['auto_pull'])
        self.assertTrue(form.cleaned_data['auto_push'])

    def test_invalid_branch_name(self):
        form = GitRemoteForm({
            'name': 'origin',
            'url': 'https://github.com/user/repo.git',
            'branch': '--upload-pack=evil',
        })
        self.assertFalse(form.is_valid())
        self.assertIn('branch', form.errors)

    def test_invalid_remote_name(self):
        form = GitRemoteForm({
            'name': 'invalid@name',
            'url': 'https://github.com/user/repo.git',
            'branch': 'main',
        })
        self.assertFalse(form.is_valid())
        self.assertIn('name', form.errors)

    def test_invalid_url(self):
        form = GitRemoteForm({
            'name': 'origin',
            'url': 'not-a-url',
            'branch': 'main',
        })
        self.assertFalse(form.is_valid())
        self.assertIn('url', form.errors)


class TestCloneRepoForm(TestCase):
    def test_valid_form(self):
        form = CloneRepoForm({
            'remote_url': 'git@github.com:user/projet.git',
            'name': 'mon-projet',
            'description': 'Mon projet cloné',
        })
        self.assertTrue(form.is_valid())

    def test_name_derived_from_ssh_url(self):
        form = CloneRepoForm({
            'remote_url': 'git@github.com:user/mon-projet.git',
            'name': '',
        })
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data['name'], 'mon-projet')

    def test_name_derived_from_https_url(self):
        form = CloneRepoForm({
            'remote_url': 'https://github.com/user/mon-projet.git',
            'name': '',
        })
        self.assertTrue(form.is_valid())
        self.assertEqual(form.cleaned_data['name'], 'mon-projet')

    def test_name_derived_from_url_without_dot_git(self):
        form = CloneRepoForm({
            'remote_url': 'git@github.com:user/mon-projet',
            'name': '',
        })
        self.assertTrue(form.is_valid())
        self.assertEqual(form.cleaned_data['name'], 'mon-projet')

    def test_name_derived_ssh_url_without_path(self):
        form = CloneRepoForm({
            'remote_url': 'git@github.com:user/projet.git',
            'name': '',
        })
        self.assertTrue(form.is_valid())
        self.assertEqual(form.cleaned_data['name'], 'projet')

    def test_empty_url_without_name(self):
        form = CloneRepoForm({
            'remote_url': '',
            'name': '',
        })
        self.assertFalse(form.is_valid())
        self.assertIn('name', form.errors)

    def test_invalid_url(self):
        form = CloneRepoForm({
            'remote_url': 'not-a-url',
            'name': 'mon-projet',
        })
        self.assertFalse(form.is_valid())
        self.assertIn('remote_url', form.errors)

    def test_invalid_name(self):
        form = CloneRepoForm({
            'remote_url': 'git@github.com:user/projet.git',
            'name': 'a',
        })
        self.assertFalse(form.is_valid())
        self.assertIn('name', form.errors)

    def test_empty_url(self):
        form = CloneRepoForm({
            'remote_url': '',
            'name': 'mon-projet',
        })
        self.assertFalse(form.is_valid())
        self.assertIn('remote_url', form.errors)


class TestCreateRepoForm(TestCase):
    def test_valid_form(self):
        import tempfile
        temp_dir = tempfile.mkdtemp()
        new_path = os.path.join(temp_dir, 'new-repo')
        form = CreateRepoForm({
            'name': 'new-repo',
            'path': new_path,
            'description': 'Mon nouveau dépôt'
        })
        self.assertTrue(form.is_valid())

    def test_invalid_name(self):
        import tempfile
        temp_dir = tempfile.mkdtemp()
        form = CreateRepoForm({
            'name': 'a',
            'path': os.path.join(temp_dir, 'new-repo'),
        })
        self.assertFalse(form.is_valid())
        self.assertIn('name', form.errors)

    def test_clean_path_existing_git_repo(self):
        import tempfile
        import os
        temp_dir = tempfile.mkdtemp()
        os.chdir(temp_dir)
        os.system('git init -q')
        form = CreateRepoForm({
            'name': 'test',
            'path': temp_dir,
        })
        self.assertFalse(form.is_valid())
        self.assertIn('path', form.errors)
        self.assertIn('existe déjà', form.errors['path'][0])