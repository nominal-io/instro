from datetime import timedelta
from pathlib import Path

import pytest
from typing_extensions import Any

from instro.unstable.opcua import OpcUaClient
from instro.unstable.opcua.types import SecurityPolicy
from tests.opcua.conftest import DefaultConnectionOptions

UNREACHABLE_ENDPOINT = "opc.tcp://127.0.0.1:1"


@pytest.mark.parametrize(
    ("spelling", "canonical", "uri_suffix"),
    [
        ("None", "None", "None"),
        ("Basic128Rsa15", "Basic128Rsa15", "Basic128Rsa15"),
        ("basic256", "Basic256", "Basic256"),
        ("bAsIc256ShA256", "Basic256Sha256", "Basic256Sha256"),
        ("http://opcfoundation.org/UA/SecurityPolicy#Basic256Sha256", "Basic256Sha256", "Basic256Sha256"),
        ("Aes128-Sha256-RsaOaep", "Aes128-Sha256-RsaOaep", "Aes128_Sha256_RsaOaep"),
        ("Aes128Sha256RsaOaep", "Aes128-Sha256-RsaOaep", "Aes128_Sha256_RsaOaep"),
        ("Aes256Sha256RsaPss", "Aes256-Sha256-RsaPss", "Aes256_Sha256_RsaPss"),
    ],
)
def test_security_policy_normalizes_public_spellings(spelling: str, canonical: str, uri_suffix: str):
    policy = SecurityPolicy(spelling)
    assert policy.name == canonical
    assert policy.uri == f"http://opcfoundation.org/UA/SecurityPolicy#{uri_suffix}"


def test_security_policy_rejects_unknown_name():
    with pytest.raises(ValueError):
        SecurityPolicy("Basic512")


@pytest.mark.parametrize(
    ("invalid_opt", "error"),
    [
        ({"identity": "anonymous"}, TypeError),
        ({"security_policy": 1}, TypeError),
        ({"security_policy": "unknown"}, ValueError),
        ({"security_mode": 1}, TypeError),
        ({"security_mode": "unknown"}, ValueError),
        ({"request_timeout_s": "2"}, TypeError),
        ({"request_timeout_s": -1}, ValueError),
        ({"request_timeout_s": float("nan")}, ValueError),
        ({"request_timeout_s": float("inf")}, ValueError),
        ({"request_timeout_s": timedelta(seconds=2)}, TypeError),
        ({"request_timeout_s": 1e19}, ValueError),
        ({"keep_alive_interval_s": 0}, ValueError),
        ({"min_publish_interval_ms": 1e22}, ValueError),
        ({"session_retry_limit": -2}, ValueError),
        ({"session_timeout": 2**32}, OverflowError),
        ({"max_chunk_count": -1}, OverflowError),
        ({"max_chunk_size": 1.5}, TypeError),
        ({"certificate_path": None}, ValueError),
        ({"private_key_path": None}, ValueError),
        ({"unknown_option": 1}, TypeError),
    ],
)
def test_invalid_connection_arguments_fail_before_network(
    invalid_opt: dict[str, Any], error: type[Exception], connection_options: DefaultConnectionOptions
):
    options: dict[str, Any] = connection_options | invalid_opt

    with pytest.raises(error):
        OpcUaClient.connect(UNREACHABLE_ENDPOINT, **options)


def test_secure_connect_rejects_missing_application_certificate(
    tmp_path: Path, connection_options: DefaultConnectionOptions
) -> None:
    connection_options["certificate_path"] = tmp_path / "missing-cert.pem"

    with pytest.raises(ValueError, match=r"missing-cert\.pem"):
        OpcUaClient.connect(
            UNREACHABLE_ENDPOINT,
            security_policy="Basic256Sha256",
            security_mode="SignAndEncrypt",
            **connection_options,
        )
