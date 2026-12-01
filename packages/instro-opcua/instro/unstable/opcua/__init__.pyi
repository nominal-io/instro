from os import PathLike
from types import TracebackType
from typing import Never, Self, final

from .types import EndpointDescription, MessageSecurityMode, SecurityPolicy, StatusCode

class OpcUaError(Exception):
    status_code: StatusCode

@final
class IdentityToken:
    def __new__(cls, _unavailable: Never) -> Self: ...
    @staticmethod
    def anonymous() -> IdentityToken: ...
    @staticmethod
    def user_name(username: str, password: str) -> IdentityToken: ...
    @staticmethod
    def x509(certificate_path: str | PathLike[str], private_key_path: str | PathLike[str]) -> IdentityToken: ...

@final
class OpcUaClient:
    def __new__(cls, _unavailable: Never) -> Self: ...
    @staticmethod
    def connect(
        endpoint_url: str,
        *,
        identity: IdentityToken | None = None,
        security_policy: SecurityPolicy | str = ...,
        security_mode: MessageSecurityMode | str = ...,
        application_name: str = ...,
        application_uri: str = ...,
        product_uri: str = "",
        create_sample_keypair: bool = False,
        ignore_clock_skew: bool = False,
        recreate_subscriptions: bool = True,
        trust_server_certs: bool = False,
        verify_server_certs: bool = True,
        certificate_path: str | PathLike[str] | None = None,
        private_key_path: str | PathLike[str] | None = None,
        pki_dir: str | PathLike[str] | None = None,
        preferred_locales: list[str] | None = None,
        channel_lifetime: int | None = None,
        session_retry_limit: int | None = None,
        session_retry_initial_s: float | None = None,
        session_retry_max_s: float | None = None,
        keep_alive_interval_s: float | None = None,
        max_array_length: int | None = None,
        max_byte_string_length: int | None = None,
        max_chunk_count: int | None = None,
        max_chunk_size: int | None = None,
        max_incoming_chunk_size: int | None = None,
        max_message_size: int | None = None,
        max_string_length: int | None = None,
        max_failed_keep_alive_count: int | None = None,
        request_timeout_s: float | None = None,
        publish_timeout_s: float | None = None,
        min_publish_interval_ms: float | None = None,
        recreate_monitored_items_chunk: int | None = None,
        session_name: str | None = "Instro OPC UA Client",
        session_timeout: int | None = None,
        session_nonce_length: int | None = None,
        allow_plaintext_creds: bool = False,
    ) -> OpcUaClient: ...
    def disconnect(self) -> None: ...
    def enable_reconnects(self) -> None: ...
    def disable_reconnects(self) -> None: ...
    def __enter__(self) -> OpcUaClient: ...
    def __exit__(
        self,
        _kind: type[BaseException] | None,
        value: BaseException | None,
        _traceback: TracebackType | None,
    ) -> None: ...

def get_endpoints(endpoint_url: str, *, pki_dir: str | PathLike[str] | None = None) -> list[EndpointDescription]: ...

__all__ = ["OpcUaError", "OpcUaClient", "get_endpoints", "IdentityToken"]
