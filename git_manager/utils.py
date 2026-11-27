import os
import ipaddress
from django.conf import settings


def detect_server_ip(request) -> str:
    """Retourne l'hôte public du relai, sans faire confiance à l'en-tête client."""
    configured = getattr(settings, 'SERVER_HOST', None)
    if configured:
        return configured

    host = request.get_host()
    if host.startswith('['):  # IPv6 littéral, ex. [::1]:8000
        return host.split(']', 1)[0] + ']'
    return host.split(':', 1)[0]


def detect_ssh_port() -> int:
    """Détecte le port SSH à partir des variables d'environnement."""
    try:
        return int(os.environ.get('SSH_PORT', 2222))
    except ValueError:
        return 2222


def get_client_ip(request) -> str:
    """IP utilisée pour le rate limiting.

    X-Forwarded-For n'est pris en compte que si TRUST_X_FORWARDED_FOR est
    activé ET que REMOTE_ADDR correspond à un proxy de confiance.
    """
    remote_addr = request.META.get('REMOTE_ADDR', 'unknown')
    if not getattr(settings, 'TRUST_X_FORWARDED_FOR', False):
        return remote_addr

    for trusted in getattr(settings, 'TRUSTED_PROXY_IPS', []):
        try:
            if ipaddress.ip_address(remote_addr) in ipaddress.ip_network(trusted):
                forwarded = request.META.get('HTTP_X_FORWARDED_FOR', '')
                if forwarded:
                    return forwarded.split(',')[0].strip()
        except ValueError:
            continue
    return remote_addr
