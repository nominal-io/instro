"""Typed descriptions of the methods an instrument offers, with JSON-validated invocation.

A described method is a public method of an :class:`~instro.lib.instrument.Instrument` subclass
whose parameters are all annotated and whose return annotation names
:class:`~instro.lib.types.Measurement` or :class:`~instro.lib.types.Command`. Tools such as
applications and agents use these descriptions to call an instrument's methods without code for
that instrument.
"""

from __future__ import annotations

import dataclasses
import inspect
import json
import logging
import math
import weakref
from collections.abc import Mapping
from dataclasses import dataclass
from types import NoneType
from typing import Any, Literal, get_args, get_type_hints

from pydantic import BaseModel, ConfigDict, TypeAdapter, create_model

from instro.lib.instrument import Instrument
from instro.lib.types import Command, Measurement

__all__ = ["Method", "methods"]

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Method:
    """One instrument method, its typed arguments, and its typed result.

    Attributes:
        name: The method name.
        kind: ``"write"`` when the result carries a ``Command``, otherwise ``"read"``.
        arguments: Strict Pydantic model of the method's parameters.
        result: Adapter for the method's return annotation.
        instrument: The instrument the method belongs to.
    """

    name: str
    kind: Literal["read", "write"]
    arguments: type[BaseModel]
    result: TypeAdapter[Any]
    instrument: Instrument

    @property
    def arguments_schema(self) -> dict[str, Any]:
        """JSON Schema of the arguments object."""
        return self.arguments.model_json_schema()

    @property
    def result_schema(self) -> dict[str, Any]:
        """JSON Schema of the JSON-compatible result."""
        return self.result.json_schema(mode="serialization")

    def describe(self) -> dict[str, Any]:
        """Return ``name``, ``kind``, ``arguments_schema`` and ``result_schema`` as JSON data."""
        return {
            "name": self.name,
            "kind": self.kind,
            "arguments_schema": self.arguments_schema,
            "result_schema": self.result_schema,
        }

    def invoke(self, arguments: Mapping[str, Any]) -> Any:
        """Validate JSON-compatible ``arguments``, call the method, and return its result as JSON data.

        Arguments are validated strictly with JSON semantics: enums by value, no string-to-number
        coercion, no unknown names. The method runs on the calling thread under the instrument's
        own locking, exactly as a direct call would.

        Args:
            arguments: Argument names to JSON values.

        Returns:
            Any: The result, converted to JSON-compatible data matching ``result_schema``. Non-finite
            floats, such as high-Z load, become the strings ``"Infinity"``, ``"-Infinity"`` and ``"NaN"``.

        Raises:
            pydantic.ValidationError: The arguments do not match ``arguments_schema``.
            TypeError: An argument value is not JSON data, such as an enum member.
            ValueError: An argument value is not finite, such as ``float("inf")``.
        """
        checked = self.arguments.model_validate_json(json.dumps(dict(arguments), allow_nan=False))
        method = getattr(self.instrument, self.name)
        result = method(**{field: getattr(checked, field) for field in self.arguments.model_fields})
        return _finite(self.result.dump_python(result, mode="json"))


def methods(instrument: Instrument) -> dict[str, Method]:
    """Describe the methods ``instrument`` offers, keyed by name.

    Discovery reads type annotations only; it never calls the instrument or its driver. Methods
    defined on :class:`~instro.lib.instrument.Instrument` itself, and methods whose annotations
    cannot be resolved or expressed as JSON Schema, are not described. Discovery preserves
    ``Annotated`` metadata so a method can specify which arguments it accepts as JSON.
    Whether the connected hardware supports a method is only known when it is invoked.

    Args:
        instrument: Any instrument, however it was constructed.

    Returns:
        dict[str, Method]: Methods bound to ``instrument``, in name order.

    Example::

        from instro import InstroPSU
        from instro.drivers import VirtualPSU
        from instro.lib.methods import methods

        psu = InstroPSU(name="bench", driver=VirtualPSU(num_channels=1), num_channels=1)
        psu.open()
        command = methods(psu)["set_voltage"].invoke({"voltage": 2.5, "channel": 1})
    """
    return {
        name: Method(name, kind, arguments, result, instrument)
        for name, (kind, arguments, result) in _class_methods(type(instrument)).items()
    }


_Described = tuple[Literal["read", "write"], type[BaseModel], TypeAdapter]
_described_classes: weakref.WeakKeyDictionary[type, dict[str, _Described]] = weakref.WeakKeyDictionary()


def _class_methods(cls: type[Instrument]) -> dict[str, _Described]:
    cached = _described_classes.get(cls)
    if cached is not None:
        return cached
    found: dict[str, _Described] = {}
    seen: set[str] = set()
    for owner in cls.__mro__[: cls.__mro__.index(Instrument)]:
        for name, member in vars(owner).items():
            if name.startswith("_") or name in seen:
                continue
            seen.add(name)
            if not inspect.isfunction(member):
                continue
            described = _describe(member)
            if described is not None:
                found[name] = described
    _described_classes[cls] = dict(sorted(found.items()))
    return _described_classes[cls]


def _describe(function: Any) -> _Described | None:
    try:
        return _described(function)
    except Exception:
        logger.warning(
            "Not describing method '%s': its annotations could not be used.", function.__qualname__, exc_info=True
        )
        return None


def _described(function: Any) -> _Described | None:
    hints = get_type_hints(function, include_extras=True)
    returned: Any = hints.get("return")
    if not _names(returned, Measurement) and not _names(returned, Command):
        return None
    fields: dict[str, Any] = {}
    for parameter in list(inspect.signature(function).parameters.values())[1:]:
        if parameter.kind is inspect.Parameter.VAR_KEYWORD:
            continue
        if (
            parameter.kind in (inspect.Parameter.VAR_POSITIONAL, inspect.Parameter.POSITIONAL_ONLY)
            or parameter.name.startswith("_")
            or parameter.name not in hints
        ):
            return None
        default = ... if parameter.default is inspect.Parameter.empty else parameter.default
        fields[parameter.name] = (hints[parameter.name], default)
    if any(_ambiguous_union(annotation) for annotation, _ in fields.values()):
        return None
    arguments = create_model(
        f"{function.__name__}_arguments",
        __config__=ConfigDict(extra="forbid", strict=True),
        **fields,
    )
    result: TypeAdapter[Any] = TypeAdapter(returned)
    arguments.model_json_schema()
    result.json_schema(mode="serialization")
    return ("write" if _names(returned, Command) else "read"), arguments, result


def _finite(data: Any) -> Any:
    """Replace non-finite floats in JSON data with the strings ``Infinity``, ``-Infinity`` and ``NaN``."""
    if isinstance(data, float) and not math.isfinite(data):
        return "NaN" if math.isnan(data) else ("Infinity" if data > 0 else "-Infinity")
    if isinstance(data, dict):
        return {key: _finite(value) for key, value in data.items()}
    if isinstance(data, list):
        return [_finite(value) for value in data]
    return data


def _ambiguous_union(annotation: Any) -> bool:
    """Whether a union has members whose JSON shapes match, so JSON cannot say which one was meant."""
    members = [member for member in get_args(annotation) if member is not NoneType]
    shapes: list[tuple[Any, Any]] = []
    for member in members:
        if not (isinstance(member, type) and (dataclasses.is_dataclass(member) or issubclass(member, BaseModel))):
            continue
        schema = TypeAdapter(member).json_schema()
        shape = (schema.get("properties"), schema.get("required"))
        if shape in shapes:
            return True
        shapes.append(shape)
    return any(_ambiguous_union(member) for member in members)


def _names(annotation: Any, target: type) -> bool:
    return annotation is target or any(_names(argument, target) for argument in get_args(annotation))
