"""Configure and open explorer sessions in the terminal."""

from __future__ import annotations

from functools import partial
from urllib.parse import urlsplit

from rich.text import Text
from textual import on, work
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.widgets import Button, Collapsible, Footer, Header, Input, Label, Select, Static

from instro.opcua import OpcUaError
from instro.opcua.types import UserTokenType

from .browser import BrowserScreen
from .forms import ChoiceSelect, ConnectionForm, FormField, PasswordInput
from .inspection import plain_text
from .session import IDENTITY_LABELS, ConnectionSettings, Endpoint, Session, discover_endpoints, error_message


class ExplorerApp(App[None]):
    """Connect to one endpoint and browse its address space."""

    TITLE = "Instro  /  OPC UA Explorer"
    ENABLE_COMMAND_PALETTE = False
    BINDINGS = [
        Binding("f5", "continue_session", "Continue"),
        Binding("ctrl+d,ctrl+q", "quit", "Quit", priority=True),
    ]
    CSS_PATH = "explorer.tcss"

    def __init__(self) -> None:
        super().__init__()
        self.session = Session()
        self.channels: list[Endpoint] = []
        self.discovered_url = ""
        self.discovering = False
        self.connecting = False

    def compose(self) -> ComposeResult:
        yield Header()
        with VerticalScroll(id="login-scroll"):
            with ConnectionForm(id="form"):
                yield Label("Connect to a server", classes="section")
                yield FormField("Discovery URL", Input("opc.tcp://localhost:4840", id="endpoint"))
                yield Button("Discover endpoints", id="discover")
                with Vertical(id="configuration"):
                    yield Label("Session", classes="section")
                    with Horizontal(classes="field"):
                        yield Label("Mode / policy")
                        yield ChoiceSelect("Choose an endpoint", id="channel")
                    yield Static("", id="channel-info", classes="hint", markup=False)
                    with Horizontal(classes="field"):
                        yield Label("User identity")
                        yield ChoiceSelect("Unavailable", id="identity")
                    with Vertical(id="user-fields"):
                        yield FormField("Username", Input(id="username"))
                        yield FormField("Password", PasswordInput())
                    with Vertical(id="cert-fields"):
                        for label, key in (("User certificate", "user-cert"), ("User private key", "user-key")):
                            yield FormField(label, Input(placeholder="File path", id=key))
                    with Collapsible(title="Advanced configuration", collapsed=True, id="advanced"):
                        for label, key, hint in (
                            ("PKI directory", "pki", "Default client trust store"),
                            ("Application cert", "app-cert", "Certificate file or PKI default"),
                            ("Application key", "app-key", "Private key file or PKI default"),
                            ("Application URI", "uri", "urn:nominal:opcua-client"),
                        ):
                            yield FormField(label, Input(placeholder=hint, id=key))
                    yield Button("Connect", id="connect", variant="primary")
        yield Static(ConnectionForm.NAV_HINT, id="login-keys", markup=False)
        yield Static("Choose a discovery URL to list the server’s endpoints.", id="login-status", markup=False)
        yield Footer()

    def on_mount(self) -> None:
        self.query_one(FormField).focus()

    @property
    def channel(self) -> Endpoint | None:
        index = self.query_one("#channel", Select).value
        if (
            self.discovered_url != self.field("endpoint")
            or not isinstance(index, int)
            or not 0 <= index < len(self.channels)
        ):
            return None
        return self.channels[index]

    def field(self, key: str) -> str:
        return self.query_one(f"#{key}", Input).value.strip()

    def login_status(self, message: str) -> None:
        self.query_one("#login-status", Static).update(message)

    def check_action(self, action: str, parameters: tuple[object, ...]) -> bool | None:
        if action == "continue_session":
            return self.screen is self.screen_stack[0] and not (self.discovering or self.connecting)
        return super().check_action(action, parameters)

    def action_continue_session(self) -> None:
        if self.channel is None:
            self.discover()
        else:
            self.connect()

    def clear_configuration(self) -> None:
        self.channels.clear()
        self.discovered_url = ""
        self.query_one("#configuration").display = False
        self.query_one("#advanced", Collapsible).collapsed = True
        self.query_one("#password", Input).value = ""

    @on(Input.Changed, "#endpoint")
    def url_changed(self) -> None:
        if self.discovered_url and self.field("endpoint") != self.discovered_url:
            self.clear_configuration()
            self.login_status("URL changed · discover endpoints to continue.")

    @on(Button.Pressed, "#discover")
    def discover(self) -> None:
        if self.connecting or self.discovering:
            return
        self.clear_configuration()
        self.discovering = True
        self.query_one("#discover", Button).disabled = True
        self.login_status("Discovering endpoints…")
        self.fetch_channels(self.field("endpoint"), self.field("pki"))

    @work
    async def fetch_channels(self, url: str, pki: str) -> None:
        try:
            channels = await self.session.call(partial(discover_endpoints, url, pki))
            if self.field("endpoint") != url:
                return
            self.channels, self.discovered_url = channels, url
            show_paths = len({channel.url for channel in channels}) > 1
            options = []
            for index, channel in enumerate(channels):
                label = f"{channel.mode}  /  {channel.policy}"
                if show_paths:
                    label += f"  ·  {urlsplit(channel.url).path or '/'}"
                options.append((Text(plain_text(label)), index))
            selector = self.query_one("#channel", Select)
            with selector.prevent(Select.Changed):
                selector.set_options(options)
                selector.value = 0
            self.query_one("#configuration").display = True
            self.channel_changed()
            selector.focus()
            self.login_status(f"{len(channels)} available · choose a channel and user identity.")
        except Exception as error:
            self.login_status("Discovery failed · " + error_message(error))
        finally:
            self.discovering = False
            self.query_one("#discover", Button).disabled = False
            if url != self.field("endpoint"):
                self.login_status("URL changed · discover endpoints to continue.")

    @on(Select.Changed, "#channel")
    def channel_changed(self) -> None:
        channel = self.channel
        if channel is None:
            return
        hints = {
            "None": "Unsecured channel · server identity is unverified. Anonymous access only.",
            "Sign": "Signed channel · verifies server identity. Session data is unencrypted.",
            "SignAndEncrypt": "Signed and encrypted channel · verifies server identity using your PKI store.",
        }
        hint = hints[channel.mode]
        if not channel.identities:
            hint += " No compatible user identity is advertised."
        self.query_one("#channel-info", Static).update(hint)
        selector = self.query_one("#identity", Select)
        options = [(IDENTITY_LABELS[kind], int(kind)) for kind in channel.identities]
        previous = selector.value
        with selector.prevent(Select.Changed):
            selector.set_options(options or [("Unavailable", -1)])
            if any(value == previous for _, value in options):
                selector.value = previous
        selector.disabled = not options
        self.query_one("#connect", Button).disabled = not options
        self.change_identity()

    @on(Select.Changed, "#identity")
    def change_identity(self) -> None:
        kind = self.query_one("#identity", Select).value
        password = kind == int(UserTokenType.USER_NAME)
        self.query_one("#user-fields").display = password
        self.query_one("#cert-fields").display = kind == int(UserTokenType.CERTIFICATE)
        if not password:
            self.query_one("#password", Input).value = ""

    @on(Button.Pressed, "#connect")
    def connect(self) -> None:
        channel = self.channel
        if channel is None or self.connecting or self.discovering:
            return
        value = self.query_one("#identity", Select).value
        kind = next((token for token in channel.identities if int(token) == value), None)
        if kind is None:
            self.login_status("Choose a channel with a compatible user identity.")
            return
        secret = self.query_one("#password", Input)
        settings = ConnectionSettings(
            channel,
            kind,
            self.query_one("#username", Input).value,
            secret.value,
            self.field("user-cert"),
            self.field("user-key"),
            self.field("app-cert"),
            self.field("app-key"),
            self.field("pki"),
            self.field("uri"),
        )
        secret.value = ""
        self.connecting = True
        self.query_one("#form").disabled = True
        self.login_status(f"Connecting · {channel.mode} / {channel.policy} · {IDENTITY_LABELS[kind]}")
        self.open_session(settings)

    @work
    async def open_session(self, settings: ConnectionSettings) -> None:
        try:
            root = await self.session.call(partial(self.session.connect, settings))
        except Exception as error:
            self.login_status("Connection failed · " + error_message(error))
            self.screen.query_one("#connect", Button).focus()
        else:
            self.push_screen(BrowserScreen(self.session, root, settings.channel), self.disconnected)
        finally:
            settings.password = ""
            self.connecting = False
            self.screen_stack[0].query_one("#form").disabled = False

    def disconnected(self, message: str | None) -> None:
        self.login_status(message or "Disconnected")
        self.query_one(FormField).focus()

    async def on_unmount(self) -> None:
        try:
            await self.session.call(self.session.close)
        except OpcUaError:
            pass
        finally:
            self.session.executor.shutdown()
