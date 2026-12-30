import json
from datetime import datetime, timezone
from pathlib import Path
from threading import Event
from unittest.mock import AsyncMock, Mock, call

import pytest
from asyncua import ua
from asyncua.server.server import Server
from asyncua.server.subscription_service import SubscriptionService
from asyncua.ua.attribute_ids import AttributeIds
from asyncua.ua.status_codes import StatusCodes
from pydantic import ValidationError

from instro.lib.catalog import Catalog
from instro.lib.methods import methods
from instro.lib.publishers import Publisher
from instro.lib.types import Command, Measurement
from instro.opcua import (
    OpcUaClient,
    OpcUaConnectionConfig,
    OpcUaDevice,
    OpcUaDeviceConfig,
    OpcUaError,
    OpcUaSubscriptionConfig,
    OpcUaUsernameAuth,
)
from instro.opcua import device as device_module
from instro.opcua.types import DataType, RelativePath
from tests.opcua.conftest import AsyncRunner, ServerNode

TEMPERATURE = "/Objects/2:Rig/2:Temperature"
DRIVER_ID = "instro-opcua.opcua.OpcUaDevice"


@pytest.mark.parametrize(
    ("overrides", "field"),
    [
        ({"connection": {"endpoint_url": "https://localhost"}}, ("connection", "endpoint_url")),
        (
            {"connection": {"endpoint_url": "opc.tcp://localhost", "request_timeout_s": 0}},
            ("connection", "request_timeout_s"),
        ),
        ({"nodes": {"temperature": ""}}, ("nodes",)),
        ({"nodes": {"temperature": "/Objects/<"}}, ("nodes",)),
        (
            {"sampling": {"kind": "subscription", "sampling_interval_ms": 100, "attribute": "Historizing"}},
            ("sampling", "subscription", "attribute"),
        ),
        ({"node": {}}, ("node",)),
    ],
)
def test_invalid_device_config_fails_before_connect(overrides: dict[str, object], field: tuple[str, ...], monkeypatch):
    connect = Mock()
    monkeypatch.setattr(device_module, "OpcUaClient", connect)
    config = {"connection": {"endpoint_url": "opc.tcp://localhost"}, **overrides}

    with pytest.raises(ValidationError) as failure:
        OpcUaDevice("rig", config)

    assert failure.value.errors()[0]["loc"] == field
    connect.connect.assert_not_called()


def test_catalog_requires_a_channel_prefix_and_explicit_union_tags() -> None:
    catalog = Catalog()
    schema = catalog.drivers[DRIVER_ID].config_schema
    assert schema is not None
    assert "name" in schema["required"]
    assert "kind" in schema["properties"]["sampling"]["required"]
    connection = schema["$defs"]["OpcUaConnectionConfig"]
    assert "mode" in connection["properties"]["authentication"]["required"]

    with pytest.raises(ValidationError, match="name"):
        catalog.validate(DRIVER_ID, {"connection": {"endpoint_url": "opc.tcp://localhost"}})


def test_catalog_creates_an_unopened_device(endpoint: str, tmp_path: Path) -> None:
    catalog = Catalog()
    config = {"name": "rig", "connection": {"endpoint_url": endpoint, "pki_dir": str(tmp_path)}}

    device = catalog.create(DRIVER_ID, config)
    assert isinstance(device, OpcUaDevice)
    description = catalog.describe(device)
    assert description["driver_id"] == DRIVER_ID
    read = next(method for method in description["methods"] if method["name"] == "read")
    assert read["arguments_schema"]["properties"]["node_or_path"]["type"] == "string"

    with pytest.raises(RuntimeError, match="Call open"):
        _ = device.client

    with device:
        result = methods(device)["read"].invoke({"node_or_path": TEMPERATURE})
        assert result["channel_data"] == {"rig./0:Objects/2:Rig/2:Temperature": [23.5]}


def test_device_revalidates_existing_config_before_connect():
    connection = OpcUaConnectionConfig(endpoint_url="opc.tcp://localhost")
    config = OpcUaDeviceConfig(connection=connection)
    connection.authentication = OpcUaUsernameAuth(username="operator", password_env="RIG_PASSWORD")

    with pytest.raises(ValidationError, match="Username authentication requires SignAndEncrypt"):
        OpcUaDevice("rig", config)


def test_subscription_config_requires_sampling_interval():
    with pytest.raises(ValidationError) as failure:
        OpcUaSubscriptionConfig.model_validate({})

    assert failure.value.errors()[0]["loc"] == ("sampling_interval_ms",)


@pytest.mark.parametrize(
    ("sampling_interval_ms", "publishing_interval_ms", "wire_interval_ms"),
    [(50, None, 50), (-1, None, 0), (50, 0, 0)],
)
def test_autostart_subscription_publishes_fallback_samples(
    endpoint: str,
    service: SubscriptionService,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    sampling_interval_ms: float,
    publishing_interval_ms: float | None,
    wire_interval_ms: float,
):
    create_subscription = AsyncMock(wraps=service.create_subscription)
    create_items = AsyncMock(wraps=service.create_monitored_items)
    monkeypatch.setattr(service, "create_subscription", create_subscription)
    monkeypatch.setattr(service, "create_monitored_items", create_items)
    published = Event()
    publisher = Mock(spec=Publisher)
    publisher.publish.side_effect = lambda _: published.set()
    settings = OpcUaSubscriptionConfig(
        sampling_interval_ms=sampling_interval_ms,
        publishing_interval_ms=publishing_interval_ms,
        publishing_enabled=False,
    )
    assert settings.poll_interval_ms == 1000.0
    config = OpcUaDeviceConfig(
        connection=OpcUaConnectionConfig(endpoint_url=endpoint, pki_dir=tmp_path),
        nodes={"temperature": TEMPERATURE},
        sampling=settings,
    )

    device = OpcUaDevice("rig", config, publishers=[publisher], autostart=True)
    try:
        assert len(service.subscriptions) == 1
        assert published.wait(timeout=5)
        measurement = publisher.publish.call_args.args[0]
        assert isinstance(measurement, Measurement)
        assert measurement.channel_data == {"rig./0:Objects/2:Rig/2:Temperature": [23.5]}
        device.open()
    finally:
        device.close()

    assert service.subscriptions == {}
    assert publisher.method_calls[-1] == call.close()
    create_subscription.assert_awaited_once()
    assert create_subscription.call_args.args[0].RequestedPublishingInterval == wire_interval_ms
    create_items.assert_awaited_once()
    item = create_items.call_args.args[0].ItemsToCreate[0]
    assert item.ItemToMonitor.AttributeId == AttributeIds.Value
    requested = item.RequestedParameters
    assert (requested.SamplingInterval, requested.QueueSize) == (sampling_interval_ms, 2)


def test_username_password_is_required_at_open(monkeypatch):
    monkeypatch.delenv("RIG_PASSWORD", raising=False)
    connect = Mock()
    monkeypatch.setattr(device_module, "OpcUaClient", connect)
    config = OpcUaDeviceConfig(
        connection=OpcUaConnectionConfig(
            endpoint_url="opc.tcp://localhost",
            security_mode="SignAndEncrypt",
            security_policy="Basic256Sha256",
            authentication=OpcUaUsernameAuth(username="operator", password_env="RIG_PASSWORD"),
        )
    )
    device = OpcUaDevice("rig", config)

    with pytest.raises(RuntimeError, match="RIG_PASSWORD"):
        device.open()

    connect.connect.assert_not_called()


def test_device_opens_from_json_and_batches_two_paths_in_order(
    endpoint: str, server: Server, tmp_path: Path, monkeypatch
):
    view = server.iserver.view_service
    translate = Mock(wraps=view.translate_browsepaths_to_nodeids)
    monkeypatch.setattr(view, "translate_browsepaths_to_nodeids", translate)
    path = tmp_path / "device.json"
    path.write_text(
        json.dumps(
            {
                "connection": {"endpoint_url": endpoint, "pki_dir": str(tmp_path)},
                "nodes": {"temperature": "/Objects/2:Rig/2:Temperature", "float": "/Objects/2:Rig/2:Float"},
            }
        ),
        encoding="utf-8",
    )

    with OpcUaDevice("rig", path) as device:
        translate.assert_called_once()
        browse_paths = translate.call_args.args[0]
        assert [item.RelativePath.Elements[-1].TargetName.Name for item in browse_paths] == ["Temperature", "Float"]
        assert device.client.get_node("/Objects/2:Rig/2:Temperature").value.value == 23.5

    with pytest.raises(RuntimeError):
        _ = device.client


def test_failed_path_binding_disconnects_session(
    endpoint: str, server: Server, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    baseline_sessions = set(server.iserver._external_sessions)
    view = server.iserver.view_service
    translate = view.translate_browsepaths_to_nodeids
    binding_sessions = set()

    def capture_session_and_translate(paths):
        binding_sessions.update(set(server.iserver._external_sessions) - baseline_sessions)
        return translate(paths)

    monkeypatch.setattr(view, "translate_browsepaths_to_nodeids", capture_session_and_translate)
    device = OpcUaDevice(
        "rig",
        {
            "connection": {"endpoint_url": endpoint, "pki_dir": tmp_path},
            "nodes": {"temperature": "/Objects/2:Rig/2:Temperature", "missing": "/Objects/2:Missing"},
        },
    )

    with pytest.raises(OpcUaError) as failure:
        device.open()

    assert failure.value.status_code.code == StatusCodes.BadNoMatch
    assert len(binding_sessions) == 1
    assert binding_sessions.isdisjoint(server.iserver._external_sessions)
    with pytest.raises(RuntimeError):
        _ = device.client


@pytest.fixture
def publishing_device(endpoint: str, tmp_path: Path):
    publisher = Mock(spec=Publisher)
    config = OpcUaDeviceConfig(connection=OpcUaConnectionConfig(endpoint_url=endpoint, pki_dir=tmp_path))
    with OpcUaDevice("rig", config, publishers=[publisher]) as device:
        yield device, publisher


def test_device_read_publishes_the_source_timestamp(publishing_device, server_node: ServerNode):
    device, publisher = publishing_device
    sample = ua.DataValue(
        ua.Variant(18.5, ua.VariantType.Double),
        SourceTimestamp=datetime(1970, 1, 1, tzinfo=timezone.utc),
        ServerTimestamp=datetime(2026, 1, 1, tzinfo=timezone.utc),
    )
    server_node.set_attr(AttributeIds.Value, sample)

    measurement = device.read(RelativePath(TEMPERATURE))

    assert isinstance(measurement, Measurement)
    assert measurement.channel_data == {"rig./0:Objects/2:Rig/2:Temperature": [18.5]}
    assert measurement.timestamps == [0]
    publisher.publish.assert_called_once_with(measurement)


def test_device_write_with_a_node_changes_the_server_value(publishing_device, server: Server, run: AsyncRunner):
    device, publisher = publishing_device
    temperature = server.get_node("ns=2;s=Temperature")
    node = device.client.get_node(TEMPERATURE)
    run(temperature.set_writable())
    try:
        assert device.write(node, 42, dtype=DataType.DOUBLE) is None
        assert run(temperature.read_value()) == 42.0
    finally:
        run(temperature.write_value(23.5))
        run(temperature.set_read_only())

    publisher.publish.assert_called_once()
    command = publisher.publish.call_args.args[0]
    assert isinstance(command, Command)
    assert command.channel_data == {"rig./0:Objects/2:Rig/2:Temperature.cmd": 42.0}


def test_device_publishes_intent_before_a_rejected_write(
    publishing_device, server: Server, monkeypatch: pytest.MonkeyPatch
):
    device, publisher = publishing_device

    async def reject(_params: ua.WriteParameters, **_kwargs: object) -> list[ua.StatusCode]:
        publisher.publish.assert_called_once()
        return [ua.StatusCode(ua.UInt32(StatusCodes.BadUserAccessDenied))]

    monkeypatch.setattr(server.iserver.attribute_service, "write", reject)

    with pytest.raises(OpcUaError) as failure:
        device.write(TEMPERATURE, 42.0)

    assert failure.value.status_code.code == StatusCodes.BadUserAccessDenied


def test_device_write_rejects_a_node_from_another_client(publishing_device, client: OpcUaClient):
    device, publisher = publishing_device
    node = client.get_node(TEMPERATURE)

    with pytest.raises(ValueError, match="must belong to this client"):
        device.write(node, 42.0)

    publisher.publish.assert_not_called()


def test_device_write_rejects_lossy_integer_before_publication_or_submission(
    publishing_device, server: Server, monkeypatch: pytest.MonkeyPatch
):
    device, publisher = publishing_device
    write = AsyncMock()
    monkeypatch.setattr(server.iserver.attribute_service, "write", write)

    with pytest.raises(ValueError, match="represent this integer exactly"):
        device.write(TEMPERATURE, 2**53 + 1)

    publisher.publish.assert_not_called()
    write.assert_not_awaited()
