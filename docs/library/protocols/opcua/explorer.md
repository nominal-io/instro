---
orphan: true
myst:
  html_meta:
    description: "Find OPC UA nodes in the terminal, inspect live attributes, and copy their Python lookup code."
---

# OPC UA terminal explorer

{.lead}
Use the explorer to find a node by name, inspect its live values, and copy its qualified browse path or Python snippet.

## Launch the explorer

Run the explorer with either `uvx` or `pipx`.

```bash
uvx instro-opcua-explorer
```

```bash
pipx run instro-opcua-explorer
```

To install the explorer in a project, run `uv add "instro[opcua-explorer]"`, then `uv run instro-opcua-explorer`.
From an instro checkout, run `uv run --package instro-opcua-explorer instro-opcua-explorer`.

## Connect and find a node

1. Press Enter to edit **Discovery URL**. Enter the server URL and press Enter again to discover its endpoints.
2. Use `j` and `k` to move between controls. Choose the **Mode / policy** and **User identity** advertised by your server. Expand **Advanced configuration** to set the application certificate, key, or trust store. Select **Connect**.
3. In **Address space**, press `l` to expand a node or `h` to collapse it. Press `/` and type part of a browse name to filter the tree. Enter reveals the highlighted match. Esc returns to your previous selection.
4. With a node highlighted, press `y` to copy its qualified browse path or `c` to copy its Python lookup. To include an attribute read in the snippet, press Tab to focus **Attributes**, highlight the attribute, and press `c` again.
