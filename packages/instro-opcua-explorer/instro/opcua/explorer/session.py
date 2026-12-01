"""Discover OPC UA endpoints and own the explorer's native client session."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import TypeVar
from urllib.parse import urlsplit

from instro.opcua import IdentityToken, Node, OpcUaClient, OpcUaError, get_endpoints
from instro.opcua.types import MessageSecurityMode, NodeId, SecurityPolicy, UserTokenType

_T = TypeVar("_T")
_MODES = {
    MessageSecurityMode.NONE: "None",
    MessageSecurityMode.SIGN: "Sign",
    MessageSecurityMode.SIGN_AND_ENCRYPT: "SignAndEncrypt",
}
IDENTITY_LABELS = {
    UserTokenType.ANONYMOUS: "Anonymous",
    UserTokenType.USER_NAME: "Username and password",
    UserTokenType.CERTIFICATE: "X.509 user certificate",
}


class _SetupError(ValueError):
    """A connection setting the operator can correct."""


def _validate_url(text: str) -> None:
    """Validate the entered URL before discovery sends a request."""
    try:
        url = urlsplit(text)
        valid = url.scheme == "opc.tcp" and url.hostname and url.username is None and not (url.query or url.fragment)
        _ = url.port

    except ValueError:
        valid = False

    if not valid or any(char.isspace() or not char.isprintable() for char in text):
        raise _SetupError("Enter an opc.tcp://host:port URL without embedded credentials.")


@dataclass(frozen=True)
class Endpoint:
    """An advertised channel and the user identities it supports."""

    url: str
    mode: str
    policy: str
    identities: tuple[UserTokenType, ...]


def discover_endpoints(url: str, pki: str) -> list[Endpoint]:
    """Collect the mode, policy and identities advertised together for each channel."""
    _validate_url(url)

    address = urlsplit(url)
    descriptions = get_endpoints(url, pki_dir=Path(pki).expanduser() if pki else None)
    choices: dict[tuple[str, str, str], tuple[int, int, Endpoint]] = {}

    for item in descriptions:
        try:
            _validate_url(item.endpoint_url)
            policy = SecurityPolicy(item.security_policy)

        except ValueError:
            continue

        mode = _MODES.get(item.security_mode)

        if mode is None or (mode == "None") != (policy == SecurityPolicy.NONE):
            continue

        # The native matcher uses the advertised path and dials the caller's host and port.
        path = urlsplit(item.endpoint_url).path
        target = address._replace(path=path).geturl()
        key = (path.rstrip("/"), mode, policy.name)

        if key in choices:
            continue

        advertised = {token.token_type for token in item.user_identity_tokens}

        identities = tuple(
            kind
            for kind in IDENTITY_LABELS
            if kind in advertised and (mode != "None" or kind == UserTokenType.ANONYMOUS)
        )

        endpoint = Endpoint(target, mode, policy.name, identities)
        choices[key] = (int(item.security_mode), item.security_level, endpoint)

    if not choices:
        raise _SetupError("The server returned no OPC TCP endpoints with a supported mode and policy.")

    ordered = sorted(
        choices.values(), key=lambda choice: (bool(choice[2].identities), choice[0], choice[1]), reverse=True
    )

    return [endpoint for _, _, endpoint in ordered]


@dataclass(repr=False)
class ConnectionSettings:
    """Channel, user identity, and application credentials for one connection attempt."""

    channel: Endpoint
    identity: UserTokenType
    username: str
    password: str
    user_cert: str
    user_key: str
    app_cert: str
    app_key: str
    pki: str
    uri: str


def _file(text: str, label: str) -> Path:
    """Resolve a credential file named in the connection form."""
    if not text or not (path := Path(text).expanduser().absolute()).is_file():
        raise _SetupError(f"Choose an existing {label} file.")

    return path


class Session:
    """Serialize synchronous native calls and retain ownership during screen changes."""

    def __init__(self) -> None:
        self.executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="opcua")
        self.client: OpcUaClient | None = None

    async def call(self, fn: Callable[[], _T]) -> _T:
        """Run a native operation off the terminal event loop."""
        return await asyncio.get_running_loop().run_in_executor(self.executor, fn)

    def connect(self, settings: ConnectionSettings) -> Node:
        """Connect with the selected user identity and resolve the real Root folder."""
        if settings.identity not in settings.channel.identities:
            raise _SetupError("Choose an identity supported by the selected endpoint.")

        if bool(settings.app_cert) != bool(settings.app_key):
            raise _SetupError("Supply both application credential files or use the pair in the PKI store.")

        cert = _file(settings.app_cert, "application certificate") if settings.app_cert else None
        key = _file(settings.app_key, "application private key") if settings.app_key else None

        if settings.identity == UserTokenType.ANONYMOUS:
            identity = IdentityToken.anonymous()

        elif settings.identity == UserTokenType.USER_NAME:
            if not settings.username:
                raise _SetupError("Enter the OPC UA username.")

            identity = IdentityToken.user_name(settings.username, settings.password)

        else:
            identity = IdentityToken.x509(
                _file(settings.user_cert, "user certificate"), _file(settings.user_key, "user private key")
            )

        self.client = OpcUaClient.connect(
            settings.channel.url,
            identity=identity,
            security_mode=settings.channel.mode,
            security_policy=settings.channel.policy,
            allow_plaintext_creds=False,
            trust_server_certs=False,
            verify_server_certs=True,
            certificate_path=cert,
            private_key_path=key,
            pki_dir=Path(settings.pki).expanduser() if settings.pki else None,
            application_uri=settings.uri or "urn:nominal:opcua-client",
            session_retry_limit=0,
            request_timeout_s=5,
        )

        try:
            self.client.disable_reconnects()

            # The public API exposes Objects but has no Root getter or empty-path lookup.
            root = self.client.objects.get_child("<!Organizes>Root")

            if root.node_id != NodeId("i=84"):
                raise _SetupError("The server did not resolve the standard Root folder (i=84).")

            return root

        except BaseException:
            self.close()
            raise

    def close(self) -> None:
        """Release the native session, including one that finished connecting during exit."""
        client, self.client = self.client, None
        if client is not None:
            client.disconnect()


def error_message(error: Exception) -> str:
    """Report protocol status and local setup errors without echoing credentials."""
    if isinstance(error, _SetupError):
        return str(error)
    if isinstance(error, OpcUaError):
        return f"{error.status_code.name()} (0x{error.status_code.code:08X})"
    if isinstance(error, (OSError, ValueError)):
        return "Check the application certificate, private key, application URI and PKI directory."
    return type(error).__name__
