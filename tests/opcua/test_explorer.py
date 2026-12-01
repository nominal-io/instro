import asyncio
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from pathlib import Path
from threading import Event

import pytest
from asyncua import ua
from asyncua.server.server import Server
from textual.pilot import Pilot
from textual.widgets import DataTable, Input, Select, Tree

from instro.opcua import Node, OpcUaClient
from instro.opcua.explorer.app import ExplorerApp
from instro.opcua.explorer.inspection import NodeLocation
from instro.opcua.types import UserTokenType
from tests.opcua.conftest import AsyncRunner, ServerNode


async def wait_until(condition: Callable[[], bool]) -> None:
    async with asyncio.timeout(5):
        while not condition():
            await asyncio.sleep(0.01)


async def discover(app: ExplorerApp, pilot: Pilot, endpoint: str, pki: Path) -> None:
    app.query_one("#pki", Input).value = str(pki)
    app.query_one("#endpoint", Input).value = endpoint
    await pilot.press("f5")
    await wait_until(lambda: app.query_one("#configuration").display)


@asynccontextmanager
async def connected(endpoint: str, pki: Path) -> AsyncIterator[tuple[ExplorerApp, Pilot]]:
    app = ExplorerApp()
    async with app.run_test() as pilot:
        await discover(app, pilot, endpoint, pki)
        channel = next(i for i, option in enumerate(app.channels) if option.mode == "None")
        app.query_one("#channel", Select).value = channel
        await pilot.press("f5")
        await wait_until(lambda: bool(app.screen.query("#tree")))
        yield app, pilot


def test_discovery_discards_a_reply_for_an_edited_url(
    endpoint: str, server: Server, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    entered, release = Event(), Event()
    get_endpoints = server.iserver.get_endpoints

    async def delayed(
        params: ua.GetEndpointsParameters | None = None, sockname: tuple[str, int] | None = None
    ) -> list[ua.EndpointDescription]:
        entered.set()
        await asyncio.to_thread(release.wait, 5)
        return await get_endpoints(params, sockname)

    monkeypatch.setattr(server.iserver, "get_endpoints", delayed)

    async def scenario() -> None:
        app = ExplorerApp()
        async with app.run_test() as pilot:
            address = app.query_one("#endpoint", Input)
            app.query_one("#pki", Input).value = str(tmp_path)
            address.value = endpoint
            await pilot.press("f5")
            try:
                await wait_until(entered.is_set)
                address.value = endpoint + "different/"
            finally:
                release.set()
            await app.workers.wait_for_complete()
            assert not app.query_one("#configuration").display

            await discover(app, pilot, endpoint, tmp_path)
            assert app.channel is not None and app.channel.url == endpoint

    asyncio.run(scenario())


def test_unsecured_channel_clears_password_and_restricts_identity(endpoint: str, tmp_path: Path) -> None:
    async def scenario() -> None:
        app = ExplorerApp()
        async with app.run_test() as pilot:
            await discover(app, pilot, endpoint, tmp_path)
            identity = app.query_one("#identity", Select)
            identity.value = int(UserTokenType.USER_NAME)
            await wait_until(lambda: app.query_one("#user-fields").display)
            password = app.query_one("#password", Input)
            password.value = "fixture-only"
            selector = app.query_one("#channel", Select)
            selector.value = next(i for i, option in enumerate(app.channels) if option.mode == "None")
            await wait_until(lambda: not app.query_one("#user-fields").display)
            assert password.value == ""
            assert identity.value == int(UserTokenType.ANONYMOUS)
            identity.focus()
            await pilot.press("enter", "j", "enter")
            assert identity.value == int(UserTokenType.ANONYMOUS)

    asyncio.run(scenario())


def test_filter_reveals_unexpanded_node_and_inspector_refreshes(
    endpoint: str, tmp_path: Path, server_node: ServerNode, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def scenario() -> None:
        async with connected(endpoint, tmp_path) as (app, pilot):
            tree = app.screen.query_one("#tree", Tree)
            assert tree.root.is_collapsed and not tree.root.children
            copied: list[str] = []
            monkeypatch.setattr(app, "copy_to_clipboard", copied.append)
            await pilot.press("y", "c")
            assert copied == ["client.root", "root = client.root"]
            copied.clear()
            table = app.screen.query_one(DataTable)
            await pilot.press("slash", "t", "m", "p", "r")
            await wait_until(lambda: "Value" in table.rows and str(table.get_row("Value")[1]) == "23.5")
            await pilot.press("enter")
            await wait_until(lambda: tree.cursor_node is not None and str(tree.cursor_node.label) == "2:Temperature")
            await pilot.press("y", "c", "tab", "c")
            assert copied == [
                "/0:Objects/2:Rig/2:Temperature",
                "temperature = client.get_node('/0:Objects/2:Rig/2:Temperature')",
                "temperature = client.get_node('/0:Objects/2:Rig/2:Temperature')\ntemperature_value = temperature.value.value",
            ]
            server_node.set_attr(ua.AttributeIds.Value, ua.DataValue(ua.Variant(71.125, ua.VariantType.Double)))
            await wait_until(lambda: str(table.get_row("Value")[1]) == "71.125")
            assert str(table.get_row("Value")[2]) == "Good"

    asyncio.run(scenario())


def test_snippet_resolves_browse_name_with_emoji(client: OpcUaClient, server: Server, run: AsyncRunner) -> None:
    probe = run(server.nodes.objects.add_variable(2, "Probe🔥", 42.5))
    try:
        node = client.get_node("/Objects/2:Probe🔥")
        snippet = NodeLocation.of(node).snippet("Value")
        namespace: dict[str, object] = {"client": client}
        exec(snippet, namespace)
        selected = namespace["probe"]
        assert isinstance(selected, Node) and selected.node_id == node.node_id
        assert namespace["probe_value"] == 42.5
    finally:
        run(probe.delete())


def test_late_read_cannot_repopulate_inspector_after_filter_loses_match(
    endpoint: str, server: Server, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    entered, release = Event(), Event()
    read = server.iserver.attribute_service.read
    temperature = ua.NodeId.from_string("ns=2;s=Temperature")

    def delayed(params: ua.ReadParameters) -> list[ua.DataValue]:
        if any(item.NodeId == temperature and item.AttributeId == ua.AttributeIds.Value for item in params.NodesToRead):
            entered.set()
            release.wait(5)
        return read(params)

    monkeypatch.setattr(server.iserver.attribute_service, "read", delayed)

    async def scenario() -> None:
        async with connected(endpoint, tmp_path) as (app, pilot):
            await pilot.press("slash", "t", "m", "p", "r")
            try:
                await wait_until(entered.is_set)
                app.screen.query_one("#query", Input).value = "no-such-fixture-tag"
                await wait_until(lambda: app.screen.query_one("#no-matches").display)
            finally:
                release.set()
            await app.workers.wait_for_complete()
            assert app.screen.query_one(DataTable).row_count == 0
            await pilot.press("escape")
            table = app.screen.query_one(DataTable)
            await wait_until(lambda: "BrowseName" in table.rows)
            assert str(table.get_row("BrowseName")[1]) == "Root"

    asyncio.run(scenario())
