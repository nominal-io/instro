# instro docs: agent instructions

Scope: `docs/`, one Sphinx site holding the guides (this folder) and the API reference (`ref/`), deployed from `main` to GitHub Pages. Docstring rules: root [`AGENTS.md`](../AGENTS.md#doc-string-style). `docs/guides/` is the retired Mintlify site, excluded from the build and frozen until the domain moves ([`DOCS_MIGRATION.md`](./DOCS_MIGRATION.md)); never edit it.

## Build

- `just build-docs`: clean build into `_build/dirhtml`, warnings are errors. PR CI (`docs-check.yml`) runs it and uploads the site as a `docs-site` artifact, which the renderdoc Worker serves as a preview that the PR's "docs preview" status links to; `deploy-docs.yml` publishes on merge.
- `just serve-docs`: live preview on http://127.0.0.1:8000; rebuilds on page, example, and docstring edits.
- The deploy publishes `_build/dirhtml` as is, at the root of `instro.nominal.io`. The same build also goes to the Nominal developer docs hub at `/instro/`, which the canonical URLs name (`html_baseurl`), so keep every link relative (the build does): the docs must work under any prefix.
- Toolchain: the `docs` dependency group (Python >=3.12).
- URLs are folder-style (`/psu/`), so a finished build needs a server to browse: `python -m http.server -d docs/_build/dirhtml`.
- Sidebar changes only reach unchanged pages on a clean build (`-E`, which `build-docs` does).

## Structure

| Path | Contents |
|---|---|
| `conf.py`, `_ext/`, `_templates/`, `_static/` | Shared config, extensions, templates, CSS/JS, logos. |
| `_extra/404.html` | Copied to the site root. Sends links from when the docs were under `/python/` to their new paths; otherwise a not-found page. |
| `index.md` | Home page, and every sidebar group: one hidden `toctree` per caption, for all three sections. |
| `quickstart.md`, `installation.md`, `cli.md`, `using-instro.md`, `instruments.md` | Overview pages. |
| `<category>.md` | One guide per category (`psu`, `dmm`, `scope`, `daq`, `awg`, `eload`, `flowcontroller`, `sdr`). |
| `<category>/<Driver>.md` + `<Driver>.png` | One page per vendor driver, with its card in front matter. Protocol drivers live in `library/protocols/<protocol>/`. |
| `library/` | Concepts and reference: publishers, config files, custom instruments (all "Driver Development" sections), contrib, protocols, transports. |
| `instruments/` | The **Instruments** tab: a searchable, browsable database of every supported instrument. Generated at build time by `_ext/instrument_db/` (gitignored, never edit), except `instruments/images/`. |
| `_data/instrument_snapshot.json` | Committed snapshot of the instrument list, read when `instrument_db_refresh` is `"release"`. |
| `images/` | Shared images. |
| `examples/` | Generated at build time by `_ext/examples.py` (gitignored), from `examples/` at the repo root. Never edit. |
| `ref/` | API reference: category pages, library modules, protocols, changelog. |

- **Sections:** the header tabs (Guides, Examples, Reference) are sections; `nominal_sphinx_theme` trims the sidebar to the current one by the tab's folder (`ref/`, `examples/`, else guides), from `nav_links` in `conf.py`.
- **Theme:** styling comes from `nominal_sphinx_theme` (nominal-io/nominal-sphinx-theme); change it there, and the daily bump PR (`.github/workflows/bump-theme.yml`) takes it here. To take it now, run that workflow by hand, or run `uv lock --upgrade-package nominal-sphinx-theme` and open a PR. Keep `_static/custom.css` to instro-only styles.
- **Hidden pages:** pages outside the sidebar set `orphan: true` in front matter. Driver pages and protocol sub-pages are orphans.
- **Page head:** `# Title`, then an optional `{.lead}` paragraph (grey subtitle), with `myst: html_meta: description:` (and optionally `seo_title:`) in front matter for search engines; see the README's "Search engines".

## Guides pages (MyST Markdown)

- Link pages as `/path.md` or `/path.md#anchor`; link API objects with `` {py:class}`~instro.psu.InstroPSU` `` (checked at build time), never by URL.
- Components: `:::{note}` / `tip` / `warning` admonitions; `::::{grid}` + `:::{grid-item-card}` cards (`{octicon}` icons); `::::{tab-set}` + `:::{tab-item}` tabs; `::::{container} steps` with `:::{container} step` numbered steps; `` {abbr}`channel (explanation)` `` tooltips. An outer directive needs more colons than the ones it contains.
- `:::{driver-cards} <folder>` renders the card grid of every driver page in `<folder>/`, sorted by card title.

## API pages (`ref/`)

- Each `ref/instruments/<category>.md`: `# Title` + description; `## Instrument and Abstract Driver` (autosummary of `Instro<Category>`, `<Category>DriverBase`); `## Vendor Drivers` (hand-written Vendor / Model / Description table, Description as `` {pysummary}`<path>` ``); `## Simulated Driver` if any; `## Types & Configuration`; `---` then the Exceptions notice.
- Autodoc emits reST, so API directives go in `{eval-rst}` blocks. Autosummary writes a gitignored stub (`instro.*.rst`) per table entry next to the Reference page that lists it, so class URLs read `/ref/<section>/instro.psu.InstroPSU/`; `_templates/autosummary/class.rst` puts each class on one page: data types (pydantic, dataclass, enum) with their fields inline, other classes with member summary tables linking down to each member's details.
- `conf.py`: vendor packages load from `packages/` source with native SDKs in `autodoc_mock_imports` (a new vendor package needs both); `autosummary_context["extra_methods"]` opts private methods in; a hook resolves re-exported names to their documented original, so document each object once, where defined.

## Tasks

### Add a vendor driver

1. `docs/<category>/<Driver>.md` and `<Driver>.png`. Copy a sibling: front matter `orphan: true`, `card: <Vendor Model>`, `image: <Driver>.png`; no description (it is generated from `card:`); `# <Driver>`, a `{.lead}` line ("Control the <card> <instrument> from Python through [`Instro<Category>`](/<category>.md)."), the image, a `## Creating an Instro<Category> with <Driver>` example. The category's `driver-cards` grid picks it up. Optionally, add `keywords: [<model>, <family>, ...]` to the front matter for the models, families, or product names the driver covers that its name doesn't (the LabJack T-series page lists `T4, T7, T7-Pro, T8`). The instrument search on `/instruments/` finds them, and the instrument page lists them under **Covers**. Drivers without a hand-written page (pymeasure, QCoDeS) take theirs from `_data/instrument_keywords.yaml`.
2. In `ref/instruments/<category>.md`, add a Vendor Drivers table row and the class path to the hidden `.. only:: autosummary_stubs` list beneath it (the table is hand-written, so this block is what generates the class page).
3. `just build-docs`. `_ext/driver_docs.py` warns, and so fails the build, for each name in `instro.<category>.drivers.__all__` (except `*DriverBase`) that has no step 1 page or no dotted `instro.` reference on its step 2 page. For a name that cannot meet a check (a simulator, a multi-category device class), add `"<category>.<Name>": {"ref", "guide"}` (or one of the two) to `driver_docs_exempt` in `conf.py`, with a comment that gives the reason. An exemption that no longer applies is also a warning.

### Add a notebook

1. Add `examples/notebooks/<name>.md`, a Jupytext MyST notebook: front matter with `jupytext: text_representation: format_name: myst` and a `kernelspec`, then a `#` title and a lead paragraph, which become its page title, card and meta description. Edit it in JupyterLab with `just notebook`.
2. `_ext/examples.py` copies it to `docs/examples/notebooks/`, adds a card to the Examples page, and the **Notebooks** toctree in `index.md` lists it. myst-nb runs it on every build (`nb_execution_mode = "cache"` in `conf.py`), and a cell that raises fails the build.
3. It must run in docs CI, which has no hardware and no Nominal credentials. A notebook may use the `default` profile when one exists, but needs an offline path without it (`notebook_display.md` falls back to a stand-in dataset). A local build with a `default` profile streams to that profile's workspace. Tag setup cells a reader doesn't need with `:tags: [hide-input]`.

### Instrument database (Instruments tab)

`_ext/instrument_db/` finds drivers and writes `instruments/`: a home page with search (`_static/instrument-db.js`, over JSON embedded in the page) and type/manufacturer grouping, a stub per instrument (`instruments/<driver_type>/<id>/`), and `type/` and `manufacturer/` pages that work without JavaScript.

- **instro drivers are found in the package, not the docs.** `InstroSource` walks `instro`, `instro.unstable`, and `instro.contrib` for every `<category>/drivers/` module and lists each concrete `*DriverBase` subclass; a new driver appears with no docs change. Manufacturer and channel count come from the `*IDN?` patterns in the category's `<CAT>_VENDOR_REGISTRY`, and the model from the class name, so register the driver there.
- **Refresh.** `instrument_db_refresh` in `conf.py` is `"build"` (discover on every build) or `"release"` (read `_data/instrument_snapshot.json`), or a dict per source (`{"instro": "build", "pymeasure": "release", "default": "build"}`). `INSTRO_DOCS_INSTRUMENT_DB` overrides it. Run `just update-instrument-db` at release time (or after bumping a library) and commit the snapshot.
- **pymeasure** has no instrument categories, so `pymeasure_category` guesses one from the class name and docstring. Fix a wrong or `other` guess in `instrument_db_sources["pymeasure"]["category_overrides"]` in `conf.py`.
- **Add a library** (QCoDeS is the latest example): write a source class in `sources.py` with a `name` and a `discover()` that yields `InstrumentRecord`s, add it to `SOURCES` and `instrument_db_sources`, and add a code-example template for its `driver_type` to `EXAMPLES` and `DRIVER_TYPES` in `render.py`. Search, filters, and browsing pick up the new type.
- **The home page is a gallery.** Each instrument is a card (photo, manufacturer, model, type and driver), with a brick per type that filters the cards, ranked search, and a type/manufacturer grouping. Everything is in the HTML, so it works without JavaScript; `_static/instrument-db.js` adds search and filtering, a manufacturer dropdown (`?maker=`), and a grid | list toggle (`?layout=list`) that shows the cards as table rows.
- **Each type's brick has an icon** from `SHAPES` in `type_icons.py`, drawn on a 24×24 grid in `currentColor`. Give a new category its own entry there; without one, its brick shows the generic instrument's.
- **Each library has a page** (`instruments/library/<driver_type>/`, from `library_pages` in `render.py`, listed under "By library"): its count, a one-paragraph description (`LIBRARY_BLURBS`), links to its instruments by type, and the same cards. The home page's **Python library** chips filter by library, with each library's count; `?driver=<driver_type>` selects one. A new source gets its chip, its page and its count with no other change, once it has a `DRIVER_TYPES` entry.
- **Each instrument page ends with "Send the data to Nominal":** code that creates the asset, dataset, run and workbook and publishes the instrument's readings (`_nominal_section`), then an illustrative mock of the workbook (`mock.py`). The mock's channels and traces come from the instrument's category (`SPECS`), and from the property a pymeasure record reads (`QUANTITIES`); the traces are drawn from a seeded generator, so a build is reproducible. The workbook link under it is made up. To change what a category's mock plots, edit its entry in `SPECS`.
- **A YouTube short** can end the pages of a vendor's instruments of one type: add `{manufacturer, category, youtube_id, title, caption}` to `_data/instrument_videos.json`. It matches on vendor and type, not model, so the caption says what the video shows. The page carries a thumbnail, and the player loads (from `youtube-nocookie.com`) only when it is clicked.
- **Pictures** are optional and found by name: put `instruments/images/<driver_type>/<id>.webp` (also `.png`, `.jpg`; `.svg` on the instrument's own page) next to the page's id, which is the slug in its URL. A picture is a cut-out with no background, about 480 px on its long side. Make one from a photo with `just instrument-thumbnail <photo> <driver_type> <id>`, which removes the background and trims it. An instrument with no picture shows its type's line drawing from `_static/instrument-types/<category>.svg`. instro drivers also reuse `<category>/<Driver>.png`. Record where each photo came from, with its credit or license, in `instruments/images/sources.json`.
- Use `-D nb_execution_mode=off` to build without running the example notebooks.

### Add an instrument category

1. `docs/<category>.md` in the shape of the existing guides (intro, minimal `## Creating an Instro<Category>` example, `## Supported Vendors` with `driver-cards`, example link, `## Details`), plus its driver pages.
2. Add it to the HAL toctree in `index.md`, and a heading plus `driver-cards` block to `instruments.md`.
3. Add a section to `library/custom-instruments.md`, and to `library/config-files.md` if it accepts `config=`.
4. Examples: add scripts under `examples/<category>/`; add a title and icon to `CATEGORIES` in `_ext/examples.py`.
5. API: `ref/instruments/<category>.md` in the layout above, added to the Reference section's Instruments toctree in `index.md`.

## Terminology and style

- Call the library **`instro`**; reserve *Nominal* for the platform (Nominal Core, Nominal Connect, the Nominal publishers). Keep HAL casing: `InstroScope`, `InstroPSU`, `InstroDMM`, `InstroDAQ`, `InstroAWG`, `InstroELoad`, `InstroFlowController`, `InstroSDR`, `I2CInterface`.
- A *channel* is a named signal for a series of measurements or computed values.
- Concise, one idea per sentence; active voice and the imperative ("Configure the check"). No em or en dashes. Nominal in the third person, never *we*. Sentence-case headings, **bold** UI elements, `code` for files, commands, and identifiers. Lowercase data primitives (*channel*, *source*).
- Document `instro` only; link out for Nominal Core, Nominal Connect, and the dashboard.

