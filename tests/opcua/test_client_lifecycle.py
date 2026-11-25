import asyncio
import signal
import sys
from asyncio.streams import StreamReader, StreamWriter
from pathlib import Path

import pytest
from asyncua import ua
from asyncua.common.utils import ServiceError
from asyncua.crypto.permission_rules import User, UserRole
from asyncua.server.internal_server import InternalServer
from asyncua.server.internal_session import InternalSession
from asyncua.server.server import Server
from asyncua.ua.status_codes import StatusCodes
from typing_extensions import Any, TypeAlias

from instro.unstable.opcua import IdentityToken, OpcUaClient, OpcUaError, get_endpoints
from instro.unstable.opcua.types import MessageSecurityMode, NodeId, SecurityPolicy
from tests.opcua.conftest import AsyncRunner, DefaultConnectionOptions

from .server import start_server

Endpoint: TypeAlias = tuple[str, int]

ENDPOINTS: set[Endpoint] = {
    (SecurityPolicy.NONE.uri, int(MessageSecurityMode.NONE)),
    (SecurityPolicy.BASIC256_SHA256.uri, int(MessageSecurityMode.SIGN)),
    (SecurityPolicy.BASIC256_SHA256.uri, int(MessageSecurityMode.SIGN_AND_ENCRYPT)),
}


def test_client_context_disconnects_network_but_retains_local_node_metadata(endpoint, connection_options):
    with OpcUaClient.connect(endpoint, **connection_options) as client:
        node = client.get_node("/Objects/2:Rig/2:Temperature")
        assert node.value.value == 23.5

    assert node.node_id == NodeId("ns=2;s=Temperature")
    assert node.browse_path.starting_node == NodeId("i=84")
    with pytest.raises(OpcUaError) as failure:
        _ = node.value

    assert failure.value.status_code.code == StatusCodes.BadServerNotConnected


def test_node_retains_client_after_original_reference_is_deleted(endpoint, connection_options):
    client = OpcUaClient.connect(endpoint, **connection_options)
    try:
        node = client.get_node("/Objects/2:Rig/2:Temperature")
    finally:
        del client

    try:
        assert node.value.value == 23.5
    finally:
        del node


def test_discovery_returns_advertised_security_modes(endpoint: str, tmp_path: Path):
    store = tmp_path / "certificates"
    endpoints = get_endpoints(endpoint, pki_dir=store)
    assert {(item.security_policy, int(item.security_mode)) for item in endpoints} == ENDPOINTS
    assert store.is_dir()


def test_connect_uses_requested_port_when_discovery_advertises_another(
    endpoint: str, run: AsyncRunner, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    monkeypatch.setenv("HOME", str(tmp_path))

    discovery_server = run(start_server())
    try:
        assert discovery_server.bserver is not None
        requested_url = f"opc.tcp://127.0.0.1:{discovery_server.bserver.port}/instro-tests/"

        async def advertise_other_server() -> None:
            discovery_server.set_match_discovery_endpoint_url(False)
            discovery_server.set_match_discovery_client_ip(False)
            for description in discovery_server.iserver.endpoints:
                description.EndpointUrl = endpoint

        async def has_active_session() -> bool:
            return any(session.is_activated() for session in discovery_server.iserver._external_sessions.values())

        run(advertise_other_server())
        advertised = get_endpoints(requested_url, pki_dir=tmp_path)
        assert {description.endpoint_url for description in advertised} == {endpoint}

        with OpcUaClient.connect(requested_url):
            assert run(has_active_session())
    finally:
        run(discovery_server.stop())


@pytest.mark.parametrize("operation", ["discovery", "connect"])
def test_default_certificate_store_uses_local_data_directory(
    endpoint: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, operation: str
):
    cwd = tmp_path / "cwd"
    cwd.mkdir()
    monkeypatch.chdir(cwd)
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    monkeypatch.setenv("HOME", str(tmp_path))

    if operation == "discovery":
        get_endpoints(endpoint)
    else:
        OpcUaClient.connect(endpoint).disconnect()

    assert not (cwd / "pki").exists()
    if sys.platform == "linux":
        assert (tmp_path / "data/instro/opcua").is_dir()
    elif sys.platform == "darwin":
        assert (tmp_path / "Library/Application Support/instro/opcua").is_dir()


@pytest.mark.parametrize(
    ("mode", "wire_mode", "policy"),
    [
        ("None", ua.MessageSecurityMode.None_, "None"),
        ("Sign", ua.MessageSecurityMode.Sign, "Basic256Sha256"),
        ("SignAndEncrypt", ua.MessageSecurityMode.SignAndEncrypt, "Basic256Sha256"),
    ],
)
def test_username_authentication_accepts_token_or_channel_encryption(
    endpoint: str,
    connection_options: DefaultConnectionOptions,
    server: Server,
    run: AsyncRunner,
    monkeypatch: pytest.MonkeyPatch,
    mode: str,
    wire_mode: ua.MessageSecurityMode,
    policy: str,
):
    def operator_only(
        iserver: InternalServer,
        username: str | None = None,
        password: str | None = None,
        certificate: Any | None = None,
    ):
        if (username, password) == ("operator", "secret"):
            return User(role=UserRole.User, name="operator")
        return None

    endpoints = [item for item in server.iserver.endpoints if item.SecurityMode == wire_mode]
    monkeypatch.setattr(server.iserver, "endpoints", endpoints)
    monkeypatch.setattr(server.iserver.user_manager, "get_user", operator_only)

    async def operator_is_connected() -> bool:
        return any(
            session.is_activated() and session.user.name == "operator"
            for session in server.iserver._external_sessions.values()
        )

    with OpcUaClient.connect(
        endpoint,
        identity=IdentityToken.user_name("operator", "secret"),
        security_policy=policy,
        security_mode=mode,
        **connection_options,
    ):
        assert run(operator_is_connected())


@pytest.mark.parametrize("token_policy", ["", "http://opcfoundation.org/UA/SecurityPolicy#None"])
def test_plaintext_username_requires_opt_in_before_session_creation(
    endpoint: str,
    connection_options: DefaultConnectionOptions,
    server: Server,
    monkeypatch: pytest.MonkeyPatch,
    token_policy: str,
):
    description = next(item for item in server.iserver.endpoints if item.SecurityMode == ua.MessageSecurityMode.None_)
    username_token = next(
        token for token in description.UserIdentityTokens if token.TokenType == ua.UserTokenType.UserName
    )
    monkeypatch.setattr(username_token, "SecurityPolicyUri", token_policy)

    async def reject_create_session(
        self: InternalSession, params: ua.CreateSessionParameters, sockname: tuple[str, int] | None = None
    ) -> ua.CreateSessionResult:
        raise ServiceError(StatusCodes.BadTooManySessions)

    monkeypatch.setattr(InternalSession, "create_session", reject_create_session)
    identity = IdentityToken.user_name("operator", "test-password")

    with pytest.raises(OpcUaError) as blocked:
        OpcUaClient.connect(endpoint, identity=identity, **connection_options)

    assert blocked.value.status_code.code == StatusCodes.BadSecurityPolicyRejected

    with pytest.raises(OpcUaError) as reached_server:
        OpcUaClient.connect(endpoint, identity=identity, allow_plaintext_creds=True, **connection_options)

    assert reached_server.value.status_code.code == StatusCodes.BadTooManySessions


@pytest.mark.parametrize("operation", ["discovery", "connect"])
def test_interrupted_handshake_closes_transport(
    run: AsyncRunner, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, operation: str
):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    monkeypatch.setenv("HOME", str(tmp_path))
    closed = asyncio.Event()

    async def blackhole(reader: StreamReader, writer: StreamWriter):
        try:
            if await reader.read(1):
                signal.raise_signal(signal.SIGINT)

            await reader.read()

        finally:
            writer.close()
            await writer.wait_closed()

            closed.set()

    listener = run(asyncio.start_server(blackhole, "127.0.0.1", 0))
    port = listener.sockets[0].getsockname()[1]
    url = f"opc.tcp://127.0.0.1:{port}"

    try:
        with pytest.raises(KeyboardInterrupt):
            if operation == "discovery":
                get_endpoints(url, pki_dir=tmp_path)

            else:
                with OpcUaClient.connect(url):
                    pytest.fail("blackhole accepted a session")

        run(asyncio.wait_for(closed.wait(), timeout=2))

    finally:

        async def close_listener():
            listener.close()
            await listener.wait_closed()

        run(close_listener())
