"""Expose the configured OPC UA device to the Instro driver catalog."""

import pydantic

from instro.lib.catalog import Driver

from .device import OpcUaDevice, OpcUaDeviceConfig


class _CatalogConfig(OpcUaDeviceConfig):
    """OPC UA configuration with the instrument name used for published channels."""

    name: str = pydantic.Field(default="OpcUaDevice", min_length=1, title="Instrument name")


DRIVER = Driver(
    id="instro-opcua.opcua.OpcUaDevice",
    category="opcua",
    display_name="OpcUaDevice",
    implementation="instro.opcua.device.OpcUaDevice",
    config_model=_CatalogConfig,
    construct=lambda config: OpcUaDevice(config.name, config.model_dump(exclude={"name"})),
)
