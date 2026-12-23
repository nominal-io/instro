from collections.abc import Iterable
from datetime import timedelta
from os import PathLike
from types import TracebackType
from typing import Never, Self, TypeAlias, TypeVar, final
from uuid import UUID

from .device import (
    OpcUaAnonymousAuth as OpcUaAnonymousAuth,
)
from .device import (
    OpcUaConnectionConfig as OpcUaConnectionConfig,
)
from .device import (
    OpcUaDevice as OpcUaDevice,
)
from .device import (
    OpcUaDeviceConfig as OpcUaDeviceConfig,
)
from .device import (
    OpcUaSubscriptionConfig as OpcUaSubscriptionConfig,
)
from .device import (
    OpcUaUsernameAuth as OpcUaUsernameAuth,
)
from .types import (
    AccessLevelExType,
    AccessLevelType,
    AccessRestrictionType,
    AttributeId,
    AttributePayload,
    AttributeValue,
    AttributeWriteMask,
    BrowsePath,
    DataType,
    EndpointDescription,
    EnumDefinition,
    EnumField,
    EventNotifierType,
    ExpandedNodeId,
    LocalizedText,
    MessageSecurityMode,
    NodeClass,
    NodeId,
    QualifiedName,
    RelativePath,
    RolePermissionType,
    SecurityPolicy,
    StatusCode,
    StructureDefinition,
    Value,
    XmlElement,
)

_T = TypeVar("_T")
_ScalarOrArray: TypeAlias = _T | list[_T] | tuple[_T, ...]
_WriteableValue: TypeAlias = (
    _ScalarOrArray[bool]
    | _ScalarOrArray[int]
    | _ScalarOrArray[float]
    | _ScalarOrArray[str]
    | _ScalarOrArray[bytes]
    | _ScalarOrArray[UUID]
    | _ScalarOrArray[NodeId]
    | _ScalarOrArray[ExpandedNodeId]
    | _ScalarOrArray[StatusCode]
    | _ScalarOrArray[QualifiedName]
    | _ScalarOrArray[LocalizedText]
    | _ScalarOrArray[XmlElement]
    | _ScalarOrArray[EnumField]
)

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
    def get_node(self, path: RelativePath | str) -> Node: ...
    def _resolve_node(self, node_or_path: Node | RelativePath | str) -> Node: ...
    def _resolve_nodes(self, nodes_or_paths: Iterable[Node | RelativePath | str]) -> list[Node]: ...
    @property
    def root(self) -> Node: ...
    @property
    def objects(self) -> Node: ...
    @property
    def types(self) -> Node: ...
    @property
    def views(self) -> Node: ...
    def read_nodes(
        self,
        nodes: Iterable[Node | RelativePath | str],
        attribute: AttributeId | int | str | None = None,
    ) -> list[AttributeValue[AttributePayload]]: ...
    def subscribe(
        self,
        nodes: Iterable[Node | RelativePath | str],
        publishing_interval_ms: float,
        *,
        attribute: AttributeId | int | str | None = None,
        lifetime_count: int = 60,
        max_keep_alive_count: int = 20,
        max_notifications_per_publish: int = 0,
        priority: int = 0,
        publishing_enabled: bool = True,
        sampling_interval_ms: float = ...,  # Defaults to -1.0 (inherit the publishing interval).
        queue_size: int = 0,
        discard_oldest: bool = False,
        poll_interval_ms: float | None = 2000.0,
    ) -> Subscription: ...
    def __enter__(self) -> OpcUaClient: ...
    def __exit__(
        self,
        _kind: type[BaseException] | None,
        value: BaseException | None,
        _traceback: TracebackType | None,
    ) -> None: ...

@final
class Node:
    def __new__(cls, _unavailable: Never) -> Self: ...
    @property
    def node_id(self) -> NodeId: ...
    @property
    def browse_path(self) -> BrowsePath: ...
    def get_child(self, path: RelativePath | str) -> Node: ...
    @property
    def children(self) -> list[Node]: ...
    def get_attribute(self, attr: AttributeId | int | str) -> AttributeValue[AttributePayload]: ...
    def set_attribute(
        self, attr: AttributeId | str | int, value: _WriteableValue, *, dtype: DataType | None = None
    ) -> None: ...
    @property
    def node_class(self) -> AttributeValue[NodeClass]: ...
    @property
    def browse_name(self) -> AttributeValue[QualifiedName]: ...
    @property
    def display_name(self) -> AttributeValue[LocalizedText]: ...
    @display_name.setter
    def display_name(self, value: LocalizedText) -> None: ...
    @property
    def description(self) -> AttributeValue[LocalizedText]: ...
    @property
    def write_mask(self) -> AttributeValue[AttributeWriteMask]: ...
    @property
    def user_write_mask(self) -> AttributeValue[AttributeWriteMask]: ...
    @property
    def is_abstract(self) -> AttributeValue[bool]: ...
    @property
    def symmetric(self) -> AttributeValue[bool]: ...
    @property
    def inverse_name(self) -> AttributeValue[LocalizedText]: ...
    @property
    def contains_no_loops(self) -> AttributeValue[bool]: ...
    @property
    def event_notifier(self) -> AttributeValue[EventNotifierType]: ...
    @property
    def value(self) -> AttributeValue[Value]: ...
    @value.setter
    def value(self, value: _WriteableValue) -> None: ...
    @property
    def data_type(self) -> AttributeValue[NodeId]: ...
    @property
    def value_rank(self) -> AttributeValue[int]: ...
    @property
    def array_dimensions(self) -> AttributeValue[list[int]]: ...
    @property
    def access_level(self) -> AttributeValue[AccessLevelType]: ...
    @property
    def user_access_level(self) -> AttributeValue[AccessLevelType]: ...
    @property
    def minimum_sampling_interval(self) -> AttributeValue[timedelta]: ...
    @property
    def historizing(self) -> AttributeValue[bool]: ...
    @property
    def executable(self) -> AttributeValue[bool]: ...
    @property
    def user_executable(self) -> AttributeValue[bool]: ...
    @property
    def data_type_definition(self) -> AttributeValue[StructureDefinition | EnumDefinition]: ...
    @property
    def role_permissions(self) -> AttributeValue[list[RolePermissionType]]: ...
    @property
    def user_role_permissions(self) -> AttributeValue[list[RolePermissionType]]: ...
    @property
    def access_restrictions(self) -> AttributeValue[AccessRestrictionType]: ...
    @property
    def access_level_ex(self) -> AttributeValue[AccessLevelExType]: ...

@final
class Subscription:
    def __new__(cls, _unavailable: Never) -> Self: ...
    def __iter__(self) -> Subscription: ...
    def __next__(self) -> tuple[Node, AttributeValue[AttributePayload]]: ...
    def close(self) -> None: ...
    def __enter__(self) -> Subscription: ...
    def __exit__(
        self,
        _kind: type[BaseException] | None,
        value: BaseException | None,
        _traceback: TracebackType | None,
    ) -> None: ...

def get_endpoints(endpoint_url: str, *, pki_dir: str | PathLike[str] | None = None) -> list[EndpointDescription]: ...

__all__ = [
    "IdentityToken",
    "Node",
    "OpcUaAnonymousAuth",
    "OpcUaClient",
    "OpcUaConnectionConfig",
    "OpcUaDevice",
    "OpcUaDeviceConfig",
    "OpcUaError",
    "OpcUaSubscriptionConfig",
    "OpcUaUsernameAuth",
    "Subscription",
    "get_endpoints",
]
