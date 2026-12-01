"""Read OPC UA attributes and format node locations, samples, and Python snippets."""

from __future__ import annotations

import json
import keyword
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from threading import Event

from instro.opcua import Node, OpcUaError
from instro.opcua.types import LocalizedText, RelativePath

_COMMON = ("BrowseName", "DisplayName", "NodeClass", "Description", "WriteMask", "UserWriteMask")
_VARIABLE = ("Value", "DataType", "ValueRank", "ArrayDimensions")
_SPECIFIC = {
    "variable": (
        *_VARIABLE,
        "AccessLevel",
        "UserAccessLevel",
        "MinimumSamplingInterval",
        "Historizing",
        "AccessLevelEx",
    ),
    "variabletype": (*_VARIABLE, "IsAbstract"),
    "object": ("EventNotifier",),
    "objecttype": ("IsAbstract",),
    "method": ("Executable", "UserExecutable"),
    "view": ("ContainsNoLoops", "EventNotifier"),
    "datatype": ("IsAbstract", "DataTypeDefinition"),
    "referencetype": ("IsAbstract", "Symmetric", "InverseName"),
}


def plain_text(text: str) -> str:
    """Render terminal controls in server-supplied strings as visible escapes."""
    return "".join(char if char.isprintable() else ascii(char)[1:-1] for char in text)


def _snake(name: str) -> str:
    """Convert a browse name or protocol attribute to a Python identifier."""
    name = re.sub(r"([A-Z]+)([A-Z][a-z])", r"\1_\2", name)
    name = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", name)
    name = re.sub(r"[^a-zA-Z0-9]+", "_", name).strip("_").lower() or "node"
    if name[0].isdigit() or keyword.iskeyword(name) or name == "client":
        return f"node_{name}"
    return name


def _format_value(value: object) -> str:
    """Format a sample for the inspector, with bounded array and string previews."""
    if value is None:
        return "—"
    if isinstance(value, LocalizedText):
        value = value.text or ""
    if isinstance(value, list):
        items = [_format_value(item) for item in value[:12]]
        if len(value) > 12:
            items.append(f"… ({len(value)} items)")
        return "[" + ", ".join(items) + "]"
    if isinstance(value, bytes):
        return value[:32].hex(" ") + (f" … ({len(value)} bytes)" if len(value) > 32 else "")
    text = str(value)
    return plain_text(text[:512]) + ("…" if len(text) > 512 else "")


def _utc(nanos: int | None) -> str:
    """Format Unix nanoseconds without dropping fractional seconds."""
    if nanos is None:
        return "—"
    seconds, fraction = divmod(nanos, 10**9)
    try:
        stamp = datetime.fromtimestamp(seconds, timezone.utc)
    except (OverflowError, OSError, ValueError):
        return f"{nanos} ns since epoch"
    return f"{stamp:%Y-%m-%d %H:%M:%S}.{fraction:09d}Z"


@dataclass(frozen=True)
class NodeLocation:
    """The display path and executable Python expression for a node."""

    name: str
    path: str
    expression: str
    structured: bool

    @classmethod
    def of(cls, node: Node, root: Node) -> NodeLocation:
        """Describe this node using its retained qualified browse names."""
        route = node.browse_path.relative_path
        prefix = root.browse_path.relative_path

        if node.node_id == root.node_id:
            path = str(prefix)
            return cls("Root", path, json.dumps(path), False)

        elements = route.elements

        if str(route).startswith(str(prefix)):
            elements = elements[len(prefix.elements) :]

        names = [element.target_name for element in elements]
        canonical = RelativePath.from_qualified_names(names)
        path = str(canonical)

        try:
            if RelativePath(path) == canonical:
                return cls(names[-1].name, path, json.dumps(path, ensure_ascii=True), False)
        except ValueError:
            pass

        # The native text parser cannot round-trip every qualified name.
        args = ", ".join(f"QualifiedName({name.namespace_index}, {name.name!r})" for name in names)
        return cls(names[-1].name, path, f"RelativePath.from_qualified_names([{args}])", True)

    def snippet(self, attribute: str | None) -> str:
        """Build the Python lookup for the current tree or inspector focus."""
        name = _snake(self.name)
        lines = ["from instro.opcua.types import QualifiedName, RelativePath"] if self.structured else []
        lines.append(f"{name} = client.get_node({self.expression})")
        if attribute:
            prop = _snake(attribute)
            lines.append(f"{name}_{prop} = {name}.{prop}.value")
        return "\n".join(lines)


@dataclass(frozen=True)
class AttributeSample:
    """One attribute read, with its display value, status, and timestamps."""

    attribute: str
    value: str
    status: str
    source: str
    server: str


def read_attributes(node: Node, stop: Event) -> list[AttributeSample]:
    """Read class-specific attributes until the selection or session changes."""
    samples: list[AttributeSample] = []
    if stop.is_set():
        return samples
    kind = node.node_class
    try:
        category = str(kind.value).replace("_", "").lower()
    except OpcUaError:
        category = ""
    attributes = (
        *_SPECIFIC.get(category, ()),
        *_COMMON,
        "RolePermissions",
        "UserRolePermissions",
        "AccessRestrictions",
    )

    for attribute in attributes:
        if stop.is_set():
            break

        try:
            sample = kind if attribute == "NodeClass" else node.get_attribute(attribute)

        except OpcUaError as error:
            status = error.status_code.name()

            if status not in {"BadAttributeIdInvalid", "BadNotReadable", "BadNotSupported", "BadUserAccessDenied"}:
                raise

            samples.append(AttributeSample(attribute, "—", status, "—", "—"))

            continue

        try:
            value = _format_value(sample.value)

        except OpcUaError as error:
            value = f"Decode error · {error.status_code.name()}"

        samples.append(
            AttributeSample(
                attribute,
                value,
                sample.status.name(),
                _utc(sample.source_unix_timestamp),
                _utc(sample.server_unix_timestamp),
            )
        )

    return samples
