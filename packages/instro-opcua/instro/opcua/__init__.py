"""Synchronous OPC UA client primitives backed by ``async-opcua``."""

from pkgutil import extend_path

from ._opcua import IdentityToken, Node, OpcUaClient, OpcUaError, Subscription, get_endpoints
from .device import (
    OpcUaAnonymousAuth,
    OpcUaConnectionConfig,
    OpcUaDevice,
    OpcUaDeviceConfig,
    OpcUaSubscriptionConfig,
    OpcUaUsernameAuth,
)

# The explorer's editable install contributes instro.opcua.explorer from another directory.
__path__ = extend_path(__path__, __name__)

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
