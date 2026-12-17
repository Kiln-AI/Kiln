import os
import sys
from unittest.mock import patch

import certifi
import pytest

from app.desktop.studio_server import setup_certs as setup_certs_module
from app.desktop.studio_server.setup_certs import frozen_ca_bundle, setup_certs


@pytest.fixture(autouse=True)
def restore_environ():
    with patch.dict(os.environ):
        yield


@pytest.fixture
def mock_inject_into_ssl():
    with patch(
        "app.desktop.studio_server.setup_certs.truststore.inject_into_ssl"
    ) as mock_inject:
        yield mock_inject


@pytest.fixture
def frozen(monkeypatch):
    monkeypatch.setattr(sys, "frozen", True, raising=False)


@pytest.fixture
def no_ssl_cert_file(monkeypatch):
    monkeypatch.delenv("SSL_CERT_FILE", raising=False)


@pytest.fixture
def linux_candidates(tmp_path, monkeypatch):
    """Three candidate bundle paths under tmp_path, none of which exist yet."""
    candidates = tuple(str(tmp_path / f"bundle_{i}.pem") for i in range(3))
    monkeypatch.setattr(setup_certs_module, "LINUX_CA_BUNDLE_CANDIDATES", candidates)
    return candidates


@pytest.mark.parametrize("is_frozen", [True, False])
def test_trusts_the_os_store(
    mock_inject_into_ssl, monkeypatch, no_ssl_cert_file, is_frozen
):
    monkeypatch.setattr(sys, "frozen", is_frozen, raising=False)

    setup_certs()

    mock_inject_into_ssl.assert_called_once_with()


@pytest.mark.parametrize("ssl_cert_file", [None, ""])
def test_frozen_app_sets_the_platform_bundle(
    mock_inject_into_ssl, frozen, monkeypatch, ssl_cert_file
):
    if ssl_cert_file is None:
        monkeypatch.delenv("SSL_CERT_FILE", raising=False)
    else:
        monkeypatch.setenv("SSL_CERT_FILE", ssl_cert_file)

    setup_certs()

    assert os.environ["SSL_CERT_FILE"] == frozen_ca_bundle(sys.platform)


def test_frozen_app_keeps_the_users_cert_file(
    mock_inject_into_ssl, frozen, monkeypatch
):
    monkeypatch.setenv("SSL_CERT_FILE", "/etc/company/root-ca.pem")

    setup_certs()

    assert os.environ["SSL_CERT_FILE"] == "/etc/company/root-ca.pem"


def test_unfrozen_run_leaves_cert_file_unset(
    mock_inject_into_ssl, monkeypatch, no_ssl_cert_file
):
    monkeypatch.delattr(sys, "frozen", raising=False)

    setup_certs()

    assert "SSL_CERT_FILE" not in os.environ


@pytest.mark.parametrize("platform", ["darwin", "win32"])
def test_bundle_is_certifi_off_linux(linux_candidates, platform):
    for candidate in linux_candidates:
        open(candidate, "w").close()

    assert frozen_ca_bundle(platform) == certifi.where()


@pytest.mark.parametrize("existing", [[0, 1, 2], [1, 2], [2]])
def test_linux_bundle_is_the_first_existing_system_bundle(linux_candidates, existing):
    for index in existing:
        open(linux_candidates[index], "w").close()

    assert frozen_ca_bundle("linux") == linux_candidates[existing[0]]


def test_linux_bundle_skips_a_directory(linux_candidates):
    os.mkdir(linux_candidates[0])
    open(linux_candidates[1], "w").close()

    assert frozen_ca_bundle("linux") == linux_candidates[1]


def test_linux_bundle_falls_back_to_certifi(linux_candidates):
    assert frozen_ca_bundle("linux") == certifi.where()
