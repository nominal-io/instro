"""Navigate the address space and filter a bounded set of nodes by browse name."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from typing import TYPE_CHECKING

from rich.text import Text
from textual import on, work
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Vertical
from textual.widgets import Input, Static, Tree
from textual.widgets.tree import TreeNode

from instro.opcua import Node, OpcUaError
from instro.opcua.types import NodeId

from .inspection import plain_text

if TYPE_CHECKING:
    from .browser import BrowserScreen


_MAX_NODES = 512
_MAX_BRANCHES = 32
_MAX_DEPTH = 4


class AddressTree(Tree[Node]):
    """Navigate one address-space branch at a time with the arrow keys."""

    BINDINGS = [
        Binding("j", "cursor_down", "Down", show=False),
        Binding("k", "cursor_up", "Up", show=False),
        Binding("right,l", "open_branch", "Expand", show=False),
        Binding("left,h", "close_branch", "Collapse", show=False),
    ]

    def action_open_branch(self) -> None:
        """Expand this branch or move to its first child."""
        node = self.cursor_node
        if node and node.allow_expand:
            if node.is_expanded and node.children:
                self.move_cursor(node.children[0])
            else:
                node.expand()

    def action_close_branch(self) -> None:
        """Collapse this branch or move to its parent."""
        node = self.cursor_node
        if node and node.is_expanded:
            node.collapse()
        else:
            self.action_cursor_parent()

    def action_toggle_expand_all(self) -> None:
        """Keep expansion scoped to the focused branch."""
        self.action_toggle_node()


@dataclass(frozen=True)
class SearchHit:
    """A matching node and its route through the address tree."""

    name: str
    node: Node
    trail: tuple[Node, ...]


def _rank(query: str, name: str) -> tuple[int, int, int] | None:
    """Rank exact, prefix, substring and ordered-letter matches."""
    name = name.casefold()
    start = name.find(query)
    if start >= 0:
        return (0 if name == query else 1 if start == 0 else 2, start, len(name))
    first = end = -1
    for char in query:
        end = name.find(char, end + 1)
        if end < 0:
            return None
        if first < 0:
            first = end
    return (3, end - first, len(name))


class TreeFilter(Vertical):
    """Show matching browse names and their ancestors inside the address pane."""

    BINDINGS = [
        Binding("ctrl+n,ctrl+j,down", "step(1)", "Next match", show=False),
        Binding("ctrl+p,ctrl+k,up", "step(-1)", "Previous match", show=False),
        Binding("escape", "cancel", "Back"),
    ]

    def __init__(self, explorer: BrowserScreen, origin: TreeNode[Node]) -> None:
        super().__init__(id="filter")
        self.explorer, self.origin = explorer, origin
        self.index: dict[NodeId, SearchHit] = {}
        self.matches: list[SearchHit] = []
        self.rows: dict[NodeId, TreeNode[Node]] = {}
        self.active: SearchHit | None = None
        self.progress = "Indexing"
        self.query_text: str | None = None

    def compose(self) -> ComposeResult:
        yield Input(placeholder="Filter names…", id="query", max_length=128)
        yield AddressTree("Root", self.explorer.root, id="filtered-tree")
        yield Static("No matching names", id="no-matches", classes="hint")

    def on_mount(self) -> None:
        tree = self.query_one(AddressTree)
        tree.guide_depth = 2
        tree.auto_expand = False
        self.query_one(Input).focus()
        self.index_nodes()

    def remember(self, node: Node, trail: tuple[Node, ...]) -> SearchHit:
        node_id = node.node_id
        if node_id not in self.index:
            name = node.browse_path.relative_path.elements[-1].target_name.name if trail else "Root"
            self.index[node_id] = SearchHit(name, node, trail)
        return self.index[node_id]

    @work
    async def index_nodes(self) -> None:
        """Search cached branches first, then browse a bounded neighborhood."""
        root = self.remember(self.explorer.root, ())
        path: list[Node] = []
        branch: TreeNode[Node] | None = self.origin
        while branch is not None and branch.parent is not None and branch.data is not None:
            path.append(branch.data)
            branch = branch.parent
        origin = root
        for node in reversed(path):
            origin = self.remember(node, (*origin.trail, node))

        known = deque([(self.explorer.address_tree.root, root)])
        cached: dict[NodeId, TreeNode[Node]] = {}
        while known and len(self.index) < _MAX_NODES:
            branch, parent = known.popleft()
            if branch in self.explorer.loaded:
                cached[parent.node.node_id] = branch
            for child in branch.children:
                if len(self.index) >= _MAX_NODES:
                    break
                if child.data is None or child.data.node_id in cached:
                    continue
                hit = self.remember(child.data, (*parent.trail, child.data))
                known.append((child, hit))
        self.filter_results()

        queue = deque([(origin, 0), (root, 0)])
        visited: set[NodeId] = set()
        browsed = skipped = 0
        while queue and len(self.index) < _MAX_NODES and browsed < _MAX_BRANCHES:
            parent, depth = queue.popleft()
            node_id = parent.node.node_id
            if node_id in visited:
                continue
            visited.add(node_id)
            if node_id in cached and node_id != origin.node.node_id:
                children = [child.data for child in cached[node_id].children if child.data is not None]
            else:
                browsed += 1
                try:
                    children = await self.explorer.session.call(lambda: parent.node.children)
                except OpcUaError:
                    skipped += 1
                    continue
            if self.explorer.finder is not self or self.explorer.closing:
                return
            for child_node in children:
                if len(self.index) >= _MAX_NODES:
                    break
                hit = self.remember(child_node, (*parent.trail, child_node))
                if depth + 1 < _MAX_DEPTH and child_node.node_id not in visited:
                    if child_node.node_id.namespace_index:
                        queue.appendleft((hit, depth + 1))
                    else:
                        queue.append((hit, depth + 1))
            self.filter_results()

        limited = len(self.index) >= _MAX_NODES or (bool(queue) and browsed >= _MAX_BRANCHES)
        self.progress = "Limit reached" if limited else "Indexed"
        if skipped:
            self.progress += f" · {skipped} unreadable"
        self.filter_results()

    @on(Input.Changed, "#query")
    def filter_results(self) -> None:
        """Keep the highest-ranked matches and the branches needed to see them."""
        if self.explorer.finder is not self:
            return
        query = self.query_one(Input).value.strip().casefold()
        ranked = [(score, hit) for hit in self.index.values() if (score := _rank(query, hit.name)) is not None]
        ranked.sort(key=lambda item: item[0])
        matches = [hit for _, hit in ranked[:30]]
        self.explorer.status(
            f"{len(ranked)} matches · {len(self.index)} nodes · {self.progress} · ↑↓ Pick · Enter Open · Esc Back"
        )
        if matches == self.matches and query == self.query_text:
            return

        previous = self.active if query == self.query_text else None
        self.query_text, self.matches = query, matches
        tree = self.query_one(AddressTree)
        tree.clear()
        tree.root.expand()
        self.rows = {self.explorer.root.node_id: tree.root}
        tree.display = bool(matches)
        self.query_one("#no-matches").display = not matches
        matched_ids = {hit.node.node_id for hit in matches}
        for hit in matches:
            row = tree.root
            for node in hit.trail:
                if node.node_id not in self.rows:
                    name = str(node.browse_path.relative_path.elements[-1].target_name)
                    label = Text(plain_text(name), style="bold" if node.node_id in matched_ids else "dim")
                    row.allow_expand = True
                    self.rows[node.node_id] = row.add(label, node, expand=True, allow_expand=False)
                row = self.rows[node.node_id]
        if not matches:
            self.active = None
            self.explorer.show_node(None)
            return
        self.preview(previous if previous in matches and previous is not None else matches[0])

    def preview(self, hit: SearchHit) -> None:
        self.active = hit
        self.explorer.show_node(hit.node)
        self.call_after_refresh(self.move_to_active)

    def move_to_active(self) -> None:
        if self.explorer.finder is not self or self.active is None:
            return
        row = self.rows[self.active.node.node_id]
        parent = row.parent
        while parent is not None:
            if parent.is_collapsed:
                parent.expand()
                self.call_after_refresh(self.move_to_active)
                return
            parent = parent.parent
        self.query_one(AddressTree).move_cursor(row)

    def action_step(self, direction: int) -> None:
        if self.matches:
            index = self.matches.index(self.active) if self.active in self.matches else -1
            self.preview(self.matches[(index + direction) % len(self.matches)])

    def on_tree_node_highlighted(self, event: Tree.NodeHighlighted[Node]) -> None:
        event.stop()
        if self.explorer.finder is not self:
            return
        if event.control.has_focus and event.control.cursor_node is event.node and event.node.data is not None:
            if self.rows.get(event.node.data.node_id) is event.node:
                self.active = self.index[event.node.data.node_id]
                self.explorer.show_node(self.active.node)

    def on_tree_node_expanded(self, event: Tree.NodeExpanded[Node]) -> None:
        event.stop()

    @on(Input.Submitted)
    @on(Tree.NodeSelected)
    def accept(self) -> None:
        if self.active is not None:
            self.explorer.finish_filter(self.active)

    def action_cancel(self) -> None:
        self.explorer.finish_filter(None)
