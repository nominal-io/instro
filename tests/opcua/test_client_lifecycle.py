import asyncio
import signal
import sys
from asyncio.streams import StreamReader, StreamWriter
from pathlib import Path

import pytest
from typing_extensions import TypeAlias

from instro.unstable.opcua import OpcUaClient, get_endpoints
from instro.unstable.opcua.types import MessageSecurityMode, SecurityPolicy
from tests.opcua.conftest import AsyncRunner

from .server import start_server

Endpoint: TypeAlias = tuple[str, int]

ENDPOINTS: set[Endpoint] = {
    (SecurityPolicy.NONE.uri, int(MessageSecurityMode.NONE)),
    (SecurityPolicy.BASIC256_SHA256.uri, int(MessageSecurityMode.SIGN)),
    (SecurityPolicy.BASIC256_SHA256.uri, int(MessageSecurityMode.SIGN_AND_ENCRYPT)),
}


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
