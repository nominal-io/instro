"""Shared Pydantic config blocks for JSON config-driven instrument construction."""

from __future__ import annotations

import json
from datetime import timedelta
from pathlib import Path
from typing import TYPE_CHECKING, Annotated, ClassVar, Literal, TypeVar

from pydantic import BaseModel, ConfigDict, Field, field_validator

from instro.lib.transports.visa import VisaConfig

if TYPE_CHECKING:
    from instro.lib.publishers import Publisher
    from instro.lib.registry import DriverEntry

__all__ = [
    "FilePublisherConfig",
    "NominalCorePublisherConfig",
    "PublisherConfigType",
    "TimingConfig",
    "build_publisher",
    "load_config",
]

ConfigT = TypeVar("ConfigT", bound=BaseModel)


def load_config(config: ConfigT | dict | Path | str, model_cls: type[ConfigT]) -> ConfigT:
    """Validate ``config`` (a dict, file path, or existing ``model_cls`` instance, which gets deep-copied) into ``model_cls``."""
    if isinstance(config, dict):
        return model_cls.model_validate(config)
    if isinstance(config, (Path, str)):
        with open(Path(config)) as f:
            return model_cls.model_validate(json.load(f))
    return config.model_copy(deep=True)


class TimingConfig(BaseModel):
    """Timing configuration for instrument background polling."""

    model_config = ConfigDict(extra="forbid")
    poll_interval: float = Field(ge=0.01, description="Polling interval in seconds")


class NominalCorePublisherConfig(BaseModel):
    """Publisher config for streaming to a Nominal Core dataset."""

    model_config = ConfigDict(extra="forbid")
    type: Literal["NominalCorePublisher"] = "NominalCorePublisher"
    dataset_rid: str = Field(description="Target Nominal Core dataset RID.")
    batch_size: int | None = Field(default=None, description="Publish batch size override.")
    profile: str | None = Field(
        default=None, description="On-disk Nominal credential profile name; defaults to 'default'."
    )
    max_wait_s: float | None = Field(
        default=None, gt=0, description="Max seconds a batch can age before being flushed."
    )
    file_fallback: str | None = Field(
        default=None, description="Path of an .avro file written to when Nominal can't be reached."
    )


class FilePublisherConfig(BaseModel):
    """Publisher config for writing measurements to a local file."""

    model_config = ConfigDict(extra="forbid")
    type: Literal["FilePublisher"] = "FilePublisher"
    directory: str = Field(description="Output directory for the written file.")
    format: Literal["json", "jsonl", "csv", "avro"] = "avro"
    custom_file_name: str | None = Field(default=None, description="Filename without extension.")


PublisherConfigType = Annotated[NominalCorePublisherConfig | FilePublisherConfig, Field(discriminator="type")]


def build_publisher(config: NominalCorePublisherConfig | FilePublisherConfig) -> Publisher:
    """Construct the runtime Publisher described by a publisher config block."""
    from instro.lib.publishers import FilePublisher, NominalCorePublisher

    if isinstance(config, NominalCorePublisherConfig):
        return NominalCorePublisher(
            dataset_rid=config.dataset_rid,
            batch_size=config.batch_size,
            max_wait=timedelta(seconds=config.max_wait_s) if config.max_wait_s is not None else None,
            file_fallback=Path(config.file_fallback) if config.file_fallback is not None else None,
            profile=config.profile,
        )
    return FilePublisher(directory=config.directory, format=config.format, custom_file_name=config.custom_file_name)


def resolve_publishers_and_poll_interval(
    publishers: list[PublisherConfigType], timing: TimingConfig | None
) -> tuple[list[Publisher], float | None]:
    """Build the config publishers and read the poll interval (``None`` when there is no timing block)."""
    return [build_publisher(p) for p in publishers], timing.poll_interval if timing is not None else None


class VisaDriverConfigBase(BaseModel):
    """Base for a category's ``VisaDriverConfig``.

    Subclasses set ``registry`` and ``virtual_drivers``, and may redeclare ``name`` to give it a description.
    ``virtual_hint_extra`` adds extra keys to the "use a virtual config" error hint.
    """

    model_config = ConfigDict(extra="forbid")
    registry: ClassVar[dict[str, DriverEntry]]
    virtual_drivers: ClassVar[tuple[str, ...]] = ()
    virtual_hint_extra: ClassVar[str] = ""
    connection_type: Literal["visa"] = "visa"
    name: str
    visa: VisaConfig

    @field_validator("name")
    @classmethod
    def name_must_be_registered(cls, v: str) -> str:
        if v not in cls.registry:
            raise ValueError(f"unknown driver {v!r}")
        if v in cls.virtual_drivers:
            raise ValueError(
                f'{v} has no connection; use {{"connection_type": "virtual", "name": "{v}"{cls.virtual_hint_extra}}}'
            )
        return v
