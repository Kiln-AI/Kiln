# Must run before anything creates an SSL context: litellm, aiohttp and the
# provider SDKs build clients and default contexts at import time.

import os
import sys

import certifi
import truststore

# System CA bundles, in truststore's search order (truststore/_openssl.py).
LINUX_CA_BUNDLE_CANDIDATES = (
    # Alpine, Arch, Fedora 34-43, OpenWRT, RHEL 9-10, BSD
    "/etc/ssl/cert.pem",
    # Fedora 44+, RHEL 11+
    "/etc/pki/ca-trust/extracted/pem/tls-ca-bundle.pem",
    # Fedora <= 34, RHEL <= 9, CentOS <= 9
    "/etc/pki/tls/cert.pem",
    # Debian, Ubuntu
    "/etc/ssl/certs/ca-certificates.crt",
    # SUSE
    "/etc/ssl/ca-bundle.pem",
)


def setup_certs() -> None:
    """Make every SSL context in this process trust the OS certificate store.

    Corporate networks and AI security proxies install their root CA in the OS
    store, which Python's ssl module ignores unless truststore is injected. In
    the frozen app, `SSL_CERT_FILE` is also set (see `frozen_ca_bundle`) unless
    the user set it.
    """
    truststore.inject_into_ssl()

    # A PyInstaller app's OpenSSL default CA paths come from the build machine and
    # may not exist on the user's, leaving no roots. A user's own bundle wins.
    if getattr(sys, "frozen", False) and not os.environ.get("SSL_CERT_FILE"):
        os.environ["SSL_CERT_FILE"] = frozen_ca_bundle(sys.platform)


def frozen_ca_bundle(platform: str) -> str:
    """The CA bundle the frozen app gives OpenSSL when the user names none.

    On Linux, the system bundle: truststore and libgit2's OpenSSL both load
    `SSL_CERT_FILE` as their default CA file, so certifi there would hide the OS
    store from both. Elsewhere, and on a Linux without a known system bundle,
    certifi's bundle.
    """
    if platform.startswith("linux"):
        for candidate in LINUX_CA_BUNDLE_CANDIDATES:
            if os.path.isfile(candidate):
                return candidate
    return certifi.where()
