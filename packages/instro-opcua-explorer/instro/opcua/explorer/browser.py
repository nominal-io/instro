"""Display the connected address space, live inspector, and Python snippet."""

from __future__ import annotations

import asyncio
from functools import partial
from threading import Event
from urllib.parse import urlsplit
from weakref import WeakSet

from rich.text import Text
from textual import events, work
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.screen import Screen
from textual.widgets import DataTable, Footer, Header, Input, Label, Static, Tree
from textual.widgets.tree import TreeNode

from instro.opcua import Node, OpcUaError
from instro.opcua.types import NodeId

from .inspection import AttributeSample, NodeLocation, plain_text, read_attributes
from .session import Endpoint, Session, error_message
from .tree import AddressTree, SearchHit, TreeFilter


class AttributeTable(DataTable):
    """Use Vim motion keys in the attribute inspector."""

    BINDINGS = [
        Binding("j", "cursor_down", "Down", show=False),
        Binding("k", "cursor_up", "Up", show=False),
        Binding("h", "scroll_left", "Left", show=False),
        Binding("l", "scroll_right", "Right", show=False),
    ]


class BrowserScreen(Screen[str]):
    """Inspect the selected node and generate its equivalent Python lookup."""

    BINDINGS = [
        Binding("escape", "escape", "Back", show=False),
        ("slash,f", "find", "Filter"),
        ("c", "copy_code", "Copy code"),
        ("y", "copy_path", "Copy path"),
        ("d", "disconnect", "Disconnect"),
        ("q", "quit", "Quit"),
    ]

    def __init__(self, session: Session, root: Node, channel: Endpoint) -> None:
        super().__init__()
        self.session, self.root, self.channel = session, root, channel
        self.finder: TreeFilter | None = None
        self.selected: Node | None = None
        self.location = NodeLocation.of(root)
        self.samples: list[AttributeSample] = []
        self.stop_read: Event | None = None
        self.closing = False
        self.attribute_focus = False
        self.browse_lock = asyncio.Lock()
        self.loaded: WeakSet[TreeNode[Node]] = WeakSet()

    def compose(self) -> ComposeResult:
        yield Header()
        yield Static(
            Text(
                f"● Connected   {self.channel.url}   ·   {self.channel.policy} / {self.channel.mode}",
                no_wrap=True,
                overflow="ellipsis",
            ),
            id="session-bar",
        )
        with Horizontal(id="panes"):
            with Vertical(id="address", classes="pane"):
                yield Label("Address space", classes="pane-title")
                yield AddressTree("Root", self.root, id="tree")
            with Vertical(id="inspector", classes="pane"):
                yield Label("Attributes", classes="pane-title")
                yield Static(id="location", markup=False)
                yield AttributeTable(cursor_type="row", zebra_stripes=True, id="attributes")
                yield Static(id="timestamps", markup=False)
        with Vertical(id="code-panel", classes="pane"):
            yield Label("Python   ·   C to copy", classes="pane-title")
            with VerticalScroll(id="code-scroll"):
                yield Static(id="code", markup=False)
        yield Static("hjkl / arrows  Navigate    / Filter    Tab  Change pane", id="browse-status", markup=False)
        yield Footer()

    def on_mount(self) -> None:
        self.query_one(DataTable).add_columns("Attribute", "Value", "Status")
        tree = self.query_one(AddressTree)
        tree.guide_depth = 2
        tree.root.collapse()
        tree.focus()
        self.show_node(self.root)
        self.set_interval(1, self.poll)

    def on_resize(self, event: events.Resize) -> None:
        narrow = event.size.width < 72
        self.set_class(narrow, "narrow")
        if self.is_mounted:
            endpoint = urlsplit(self.channel.url).netloc if narrow else self.channel.url
            suffix = f" · {self.channel.mode}" if narrow else f"   ·   {self.channel.policy} / {self.channel.mode}"
            self.query_one("#session-bar", Static).update(Text(f"● Connected   {endpoint}{suffix}"))

    @property
    def address_tree(self) -> AddressTree:
        return self.query_one("#tree", AddressTree)

    def status(self, message: str) -> None:
        self.query_one("#browse-status", Static).update(Text(message, no_wrap=True, overflow="ellipsis"))

    def show_node(self, node: Node | None) -> None:
        """Immediately invalidate the previous node's samples and snippet."""
        if node is self.selected:
            return
        if self.stop_read is not None:
            self.stop_read.set()
        self.selected = node
        self.samples = []
        self.query_one(DataTable).clear()
        if node is None:
            self.query_one("#location", Static).update("No matching node")
            self.query_one("#timestamps", Static).update("")
        else:
            self.location = NodeLocation.of(node)
            self.query_one("#location", Static).update(
                Text(
                    f"{plain_text(self.location.path or 'Root')}\n{plain_text(str(node.node_id))}",
                    no_wrap=True,
                    overflow="ellipsis",
                )
            )
            self.query_one("#timestamps", Static).update("Reading attributes…")
        self.update_snippet()
        self.poll()

    def on_tree_node_highlighted(self, event: Tree.NodeHighlighted[Node]) -> None:
        if self.finder is None and event.node is self.address_tree.cursor_node and event.node.data is not None:
            self.show_node(event.node.data)

    def poll(self) -> None:
        """Keep at most one inspection outstanding across ticks and cursor changes."""
        if not self.closing and self.stop_read is None and self.selected is not None:
            self.stop_read = Event()
            self.read_samples(self.selected, self.stop_read)

    @work
    async def read_samples(self, node: Node, stop: Event) -> None:
        try:
            rows = await self.session.call(partial(read_attributes, node, stop))
            if not stop.is_set():
                self.render_samples(rows)
        except Exception as error:
            if not stop.is_set():
                self.samples = []
                self.query_one(DataTable).clear()
                self.query_one("#timestamps", Static).update("Read failed · " + error_message(error))
                self.update_snippet()
                self.operation_error("Read", error)
        finally:
            self.stop_read = None
            if stop.is_set() and not self.closing and self.is_mounted:
                self.poll()

    def render_samples(self, rows: list[AttributeSample]) -> None:
        """Update cells in place so refresh preserves the inspector cursor."""
        table = self.query_one(DataTable)
        rebuild = [row.attribute for row in self.samples] != [row.attribute for row in rows]
        previous, self.samples = self.samples, rows
        if rebuild:
            table.clear()
        for i, row in enumerate(rows):
            cells = (
                Text(row.attribute),
                Text(row.value),
                Text(row.status, style="green" if row.status == "Good" else "yellow"),
            )
            if rebuild:
                table.add_row(*cells, key=row.attribute)
            elif row != previous[i]:
                for col, cell in zip(table.columns, cells):
                    table.update_cell(row.attribute, col, cell, update_width=True)
        self.update_detail()
        self.update_snippet()

    def on_data_table_row_highlighted(self) -> None:
        self.update_detail()
        self.update_snippet()

    def update_detail(self) -> None:
        index = self.query_one(DataTable).cursor_row
        if 0 <= index < len(self.samples):
            row = self.samples[index]
            self.query_one("#timestamps", Static).update(f"Source  {row.source}\nServer  {row.server}")

    def on_descendant_focus(self, event: events.DescendantFocus) -> None:
        if isinstance(event.widget, (AddressTree, DataTable, Input)):
            self.attribute_focus = isinstance(event.widget, DataTable)
            self.call_after_refresh(self.update_snippet)

    def snippet(self) -> str:
        if self.selected is None:
            return ""
        table = self.query_one(DataTable)
        index = table.cursor_row
        attr = self.samples[index].attribute if self.attribute_focus and 0 <= index < len(self.samples) else None
        return self.location.snippet(attr)

    def update_snippet(self) -> None:
        self.query_one("#code", Static).update(Text(self.snippet(), no_wrap=True))

    def action_copy_code(self) -> None:
        self.app.copy_to_clipboard(self.snippet())
        self.status("Copied Python snippet")

    def action_copy_path(self) -> None:
        if self.selected is None:
            return
        if self.location.structured_path:
            self.app.copy_to_clipboard(self.location.structured_path)
            self.status("Copied structured Python path")
        elif self.location.path:
            self.app.copy_to_clipboard(self.location.path)
            self.status("Copied Instro browse path")
        else:
            self.app.copy_to_clipboard("client.root")
            self.status("Copied Root lookup")

    def on_tree_node_expanded(self, event: Tree.NodeExpanded[Node]) -> None:
        self.run_worker(self.load(event.node))

    async def load(self, branch: TreeNode[Node], target: NodeId | None = None) -> bool:
        """Load a branch lazily, refreshing it if search found a new child."""
        async with self.browse_lock:
            node = branch.data
            if self.closing or node is None:
                return False
            if branch in self.loaded and target is None:
                return True
            existing = {item.data.node_id: item for item in branch.children if item.data is not None}
            if target in existing:
                return True
            self.status(f"Browsing {plain_text(str(branch.label))}…")
            try:
                children = await self.session.call(lambda: node.children)
            except Exception as error:
                branch.collapse()
                self.operation_error("Browse", error)
                return False
            if self.closing:
                return False
            ancestors = set()
            ancestor: TreeNode[Node] | None = branch
            while ancestor is not None and ancestor.data is not None:
                ancestors.add(ancestor.data.node_id)
                ancestor = ancestor.parent
            for child in children:
                if existing.pop(child.node_id, None) is not None:
                    continue
                name = child.browse_path.relative_path.elements[-1].target_name
                branch.add(Text(plain_text(str(name))), child, allow_expand=child.node_id not in ancestors)
            for removed in existing.values():
                removed.remove()
            self.loaded.add(branch)
            branch.allow_expand = bool(children)
            self.status(f"{len(children)} children    ·    hjkl / arrows  Navigate    / Filter    Tab  Change pane")
            return True

    def operation_error(self, action: str, error: Exception) -> None:
        self.status(f"{action} failed · {error_message(error)}")
        if isinstance(error, OpcUaError) and error.status_code.name() in {
            "BadCommunicationError",
            "BadSecureChannelIdInvalid",
            "BadDisconnect",
            "BadNotConnected",
            "BadConnectionClosed",
            "BadSecureChannelClosed",
            "BadServerNotConnected",
            "BadSessionClosed",
            "BadSessionIdInvalid",
            "BadShutdown",
            "BadNoCommunication",
        }:
            self.disconnect(f"Connection lost · {error_message(error)}")

    def action_find(self) -> None:
        if self.closing:
            return
        if self.finder is not None:
            self.finder.query_one(Input).focus()
            return
        origin = self.address_tree.cursor_node or self.address_tree.root
        self.finder = TreeFilter(self, origin)
        self.address_tree.display = False
        self.query_one("#address").mount(self.finder)

    def finish_filter(self, hit: SearchHit | None) -> None:
        finder, self.finder = self.finder, None
        if finder is None:
            return
        finder.remove()
        tree = self.address_tree
        tree.display = True
        tree.focus()
        self.show_node(finder.origin.data)
        self.status("hjkl / arrows  Navigate    / Filter    Tab  Change pane")
        if hit is not None:
            self.reveal(tree.root, hit)

    def action_escape(self) -> None:
        self.finish_filter(None)

    @work
    async def reveal(self, branch: TreeNode[Node], hit: SearchHit) -> None:
        """Follow the chosen search result's NodeIds in the address tree."""
        selection = self.selected
        for node in hit.trail:
            node_id = node.node_id
            if branch.data is not None and branch.data.node_id == node_id:
                continue
            if not await self.load(branch, target=node_id) or selection is not self.selected or self.finder is not None:
                return
            branch.expand()
            child = next((n for n in branch.children if n.data is not None and n.data.node_id == node_id), None)
            if child is None:
                self.status("The search result moved. Find again to update the index.")
                return
            branch = child
        tree = self.address_tree
        tree.focus()
        self.call_after_refresh(tree.move_cursor, branch)

    def action_disconnect(self) -> None:
        self.disconnect("Disconnected")

    def disconnect(self, reason: str) -> None:
        if self.closing:
            return
        self.closing = True
        if self.stop_read is not None:
            self.stop_read.set()
        self.status("Disconnecting…")
        self.finish_disconnect(reason)

    @work
    async def finish_disconnect(self, reason: str) -> None:
        try:
            await self.session.call(self.session.close)
        except Exception as error:
            reason += f" · close returned {error_message(error)}"
        self.dismiss(reason)

    def on_unmount(self) -> None:
        self.closing = True
        if self.stop_read is not None:
            self.stop_read.set()

    def action_quit(self) -> None:
        self.app.exit()
