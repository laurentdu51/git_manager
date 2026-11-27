from django.test import RequestFactory, TestCase, override_settings

from git_manager.utils import detect_server_ip, get_client_ip


class TestClientIp(TestCase):
    def setUp(self):
        self.factory = RequestFactory()

    def test_x_forwarded_for_ignored_by_default(self):
        request = self.factory.get(
            '/', REMOTE_ADDR='1.2.3.4', HTTP_X_FORWARDED_FOR='9.9.9.9'
        )
        self.assertEqual(get_client_ip(request), '1.2.3.4')

    @override_settings(TRUST_X_FORWARDED_FOR=True,
                       TRUSTED_PROXY_IPS=['10.0.0.0/8'])
    def test_x_forwarded_for_used_from_trusted_proxy(self):
        request = self.factory.get(
            '/', REMOTE_ADDR='10.1.2.3',
            HTTP_X_FORWARDED_FOR='9.9.9.9, 10.1.2.3',
        )
        self.assertEqual(get_client_ip(request), '9.9.9.9')

    @override_settings(TRUST_X_FORWARDED_FOR=True,
                       TRUSTED_PROXY_IPS=['10.0.0.0/8'])
    def test_x_forwarded_for_ignored_from_untrusted_proxy(self):
        request = self.factory.get(
            '/', REMOTE_ADDR='8.8.8.8', HTTP_X_FORWARDED_FOR='9.9.9.9'
        )
        self.assertEqual(get_client_ip(request), '8.8.8.8')

    @override_settings(ALLOWED_HOSTS=['example.com'])
    def test_server_ip_comes_from_validated_host(self):
        request = self.factory.get('/', HTTP_HOST='example.com:8000',
                                   HTTP_X_FORWARDED_FOR='evil.example')
        self.assertEqual(detect_server_ip(request), 'example.com')

    @override_settings(SERVER_HOST='relay.example.com', ALLOWED_HOSTS=['testserver'])
    def test_server_host_setting_wins(self):
        request = self.factory.get('/', HTTP_X_FORWARDED_FOR='evil.example')
        self.assertEqual(detect_server_ip(request), 'relay.example.com')
