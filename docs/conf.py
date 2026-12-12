"""Sphinx config for the instro docs: the guides (this folder) and the API reference (ref/)."""

import sys
from pathlib import Path

from nominal_sphinx_theme import theme_options

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE / "_ext"))

# Vendor workspace packages aren't installed in the dev env; put their sources on
# the path so autodoc can import them. instro's drivers packages
# use pkgutil.extend_path, so these merge into instro.daq.drivers / instro.i2c.drivers.
for pkg in ("instro-daq-ni", "instro-daq-labjack", "instro-daq-mcc", "instro-i2c-aardvark"):
    sys.path.insert(0, str(HERE.parent / "packages" / pkg))

project = "instro"
copyright = "Nominal, Inc."

extensions = [
    "myst_nb",  # MyST Markdown, plus executed notebooks
    "sphinx.ext.autodoc",
    "sphinx.ext.autosummary",
    "sphinx.ext.napoleon",
    "sphinx.ext.intersphinx",
    "sphinx.ext.viewcode",
    "sphinxcontrib.autodoc_pydantic",
    "sphinx_design",
    "sphinx_copybutton",
    "sphinx_sitemap",
    "pysummary",
    "driver_cards",
    "driver_docs",
    "instrument_db",
    "examples",
    "nominal_sphinx_theme",
]

templates_path = ["_templates"]
exclude_patterns = [
    "_build",
    "guides",  # the Mintlify site, live until the domain moves (DOCS_MIGRATION.md)
    # contributor docs, at the top level and in any folder
    *[
        f"{prefix}{name}"
        for prefix in ("", "**/")
        for name in ("README.md", "AGENTS.md", "CLAUDE.md", "CONTRIBUTING.md")
    ],
    "DOCS_MIGRATION.md",
    "NEW_DOCS_CHANGES.md",
]

# Single backticks in docstrings (`Measurement`) link to the named object when it
# resolves and render as code otherwise.
default_role = "py:obj"

# -- MyST ---------------------------------------------------------------------
myst_enable_extensions = ["colon_fence", "deflist", "attrs_inline", "attrs_block", "fieldlist"]
myst_heading_anchors = 6

# Run each notebook in examples/notebooks/ on build; the cache (in _build) re-runs only notebooks that changed.
nb_execution_mode = "cache"
nb_execution_cache_path = str(HERE / "_build" / ".jupyter_cache")
nb_execution_raise_on_error = True
nb_execution_show_tb = True  # print a failing cell's traceback, not only the log file's path
nb_execution_timeout = 120

# -- autodoc -------------------------------------------------------------------
autodoc_default_options = {
    "members": True,
    "undoc-members": True,  # show_if_no_docstring
    # stop at these bases so pydantic/enum/exception/builtin internals stay out
    "inherited-members": "BaseModel,object,BaseException,Enum,str,int,float",
    "member-order": "bysource",
    "show-inheritance": True,
}
autoclass_content = "both"  # merge_init_into_class
autodoc_typehints = "signature"
autodoc_preserve_defaults = True
python_maximum_signature_line_length = 72  # separate_signature + line_length
python_use_unqualified_type_names = True  # show_root_full_path: false
toc_object_entries_show_parents = "hide"

# Native vendor SDKs (Windows DLLs / hardware drivers). mcculw itself is installed
# for its pure-Python enums, which appear in annotations; only its DLL-backed
# modules are mocked.
autodoc_mock_imports = [
    "nidaqmx",
    "labjack",
    "mcculw.ul",
    "mcculw.device_info",
    "pyaardvark",
    "pythoncom",
    "win32com",
]

# Class pages list members in summary tables linking to their details further down
# the same page. Class stubs (instro.*.rst) are written next to the page listing them.
autosummary_generate = True
autosummary_generate_overwrite = True
autosummary_context = {
    # private methods documented alongside the public ones (supported extension points)
    "extra_methods": {
        "instro.lib.instrument.Instrument": ["_package_command", "_package_measurement"],
    },
}

napoleon_google_docstring = True
napoleon_numpy_docstring = False
napoleon_use_rtype = False
napoleon_use_ivar = True  # Attributes: sections as a field list, not duplicate targets

autodoc_pydantic_model_show_json = False
autodoc_pydantic_model_show_config_summary = False
autodoc_pydantic_model_show_validator_summary = False
autodoc_pydantic_model_show_validator_members = False
autodoc_pydantic_model_show_field_summary = False
autodoc_pydantic_field_list_validators = False
autodoc_pydantic_model_member_order = "bysource"

# -- instrument_db: the Instruments tab ---------------------------------------------------------
# When the instrument list is re-discovered: "build" (every docs build) or "release" (read the committed
# _data/instrument_snapshot.json, refreshed with `just update-instrument-db`). A dict sets it per source, e.g.
# {"instro": "build", "pymeasure": "release", "default": "build"}. INSTRO_DOCS_INSTRUMENT_DB overrides it.
instrument_db_refresh = "build"
# Sources to list, in order, with their options. Add a library by writing a source in _ext/instrument_db/sources.py.
instrument_db_sources = {
    "instro": {},
    # pymeasure has no instrument categories: class name -> category for ones the keyword rules miss
    "pymeasure": {
        "category_overrides": {
            "AgilentB2981": "dmm",
            "AgilentB2983": "dmm",
            "AgilentB2985": "dmm",
            "AgilentB2987": "dmm",
            "Keithley2306": "psu",
            "Keysight81160A": "awg",
            "AFG3152C": "awg",
            "YokogawaGS200": "psu",
            "SG380": "rf",
            "SR510": "lockin",
            "SR570": "lockin",
            "SR830": "lockin",
            "SR860": "lockin",
            "SFM": "rf",
            "ATS525": "temperature",
            "ATS545": "temperature",
            "ECO560": "temperature",
            "ThorlabsMBXSeries": "laser",
            "ND287": "motion",
            "Danfysik8500": "psu",
            "SQM160": "pressure",
        }
    },
    # QCoDeS has no instrument categories either: class name -> category for ones the keyword rules miss
    "qcodes": {
        "category_overrides": {
            "AcquisitionController": "daq",
            "AlazarTechATS9360": "daq",
            "AlazarTechATS9373": "daq",
            "AlazarTechATS9440": "daq",
            "AlazarTechATS9870": "daq",
            "DemodulationAcquisitionController": "daq",
            "HP83650A": "rf",
            "HarvardDecadac": "daq",
            "Keithley6500": "dmm",
            "Keithley7510": "dmm",
            "KeithleyS46": "rf",
            "KeysightN5222B": "vna",
            "KeysightN5230C": "vna",
            "KeysightN5232B": "vna",
            "KeysightN5245A": "vna",
            "KeysightP9374A": "vna",
            "KeysightB2200": "daq",
            "KeysightB2201": "daq",
            "KeysightN6705B": "psu",
            "KeysightN9030B": "spectrum",
            "KeysightM960x": "dmm",
            "QDevQDac": "daq",
            "DynaCool": "temperature",
            "Agilent34401A": "dmm",
            "Agilent34410A": "dmm",
            "Agilent34411A": "dmm",
            "AMIModel430": "psu",
            "AMIModel4303D": "psu",
            "OxfordTriton": "temperature",
            "RigolDG1062": "awg",
            "RohdeSchwarzZNB8": "vna",
            "RohdeSchwarzZNB20": "vna",
            "RohdeSchwarzZNLE3": "vna",
            "RohdeSchwarzZNLE4": "vna",
            "RohdeSchwarzZNLE6": "vna",
            "RohdeSchwarzZNLE14": "vna",
            "RohdeSchwarzZNLE18": "vna",
            "SignalHoundUSBSA124B": "spectrum",
            "Stahl": "psu",
            "Advantech_PCIE_1751": "daq",
            "AttocubeAMC100": "motion",
            "ANC300": "motion",
            "ANC350": "motion",
            "AviosysIPPower9258S": "psu",
            "Aviosys_IP_Power_9258S": "psu",
            "ERASynth": "rf",
            "ERASynthPlus": "rf",
            "ERASynthPlusPlus": "rf",
            "Keysight_J7211": "rf",
            "M81_SSM": "lockin",
            "Model_331": "temperature",
            "MiniCircuitsModularSystem": "rf",
            "QDac2": "daq",
            "IVVI": "daq",
            "ZVL13": "vna",
            "Siglent_SDG_2042X": "awg",
            "Siglent_SDG_20xx": "awg",
            "Siglent_SDG_6022X": "awg",
            "Siglent_SDG_60xx": "awg",
            "SiglentSDGx": "awg",
            "Siglent_SDS_120NxE": "scope",
            "SC5521A": "rf",
            "Standa_10MWA168": "motion",
            "DG645": "awg",
            "FCA3100": "other",
            "Thorlabs_K10CR1": "motion",
            "Thorlabs_PRM1Z8": "motion",
            "Thorlabs_KLS1550": "laser",
            "Vaunix_LDA": "rf",
            "LDA": "rf",
            "Ithaco1211": "other",
            "SR560": "other",
        }
    },
}

# -- driver_docs: names exported by instro.<category>.drivers that skip a check --
driver_docs_exempt = {
    # Device class that vends the EAPSB10000VisaSource / EAPSB10000VisaSink drivers
    "psu.EAPSB10000Visa": {"ref", "guide"},
    "eload.EAPSB10000Visa": {"ref", "guide"},
    # Simulators and helpers: documented on the Reference page only
    "psu.SimulatedPSU": {"guide"},
    "psu.VirtualPSU": {"guide"},
    "dmm.SimulatedDMM": {"guide"},
    "dmm.VirtualDMM": {"guide"},
    "eload.VirtualELoad": {"guide"},
    "scope.VirtualScope": {"guide"},
    "daq.HWTimestamper": {"guide"},
}

intersphinx_mapping = {"python": ("https://docs.python.org/3", None)}

# -- HTML: the shared Nominal theme (nominal-io/nominal-sphinx-theme) ----------
html_theme = "shibuya"
html_title = "instro"
# canonical URLs name the docs hub's copy; instro.nominal.io serves the same build
html_baseurl = "https://dev.nominal.io/instro/"
html_static_path = ["_static"]
# 404.html at the site root: sends links from when the docs were under /python/ to their new paths
html_extra_path = ["_extra"]
html_css_files = ["custom.css"]
html_favicon = "_static/favicon.png"
html_copy_source = False
nominal_ga_id = "G-LR7QM29GGQ"

# sitemap.xml at the site root; robots.txt (_extra/) points crawlers at it
sitemap_url_scheme = "{link}"  # html_baseurl has no language/version folders
sitemap_excludes = ["404/", "search/", "genindex/", "_modules/*"]  # _modules: viewcode source listings

html_context = {
    "source_type": "github",
    "source_user": "nominal-io",
    "source_repo": "instro",
    "source_version": "main",
    "source_docs_path": "/docs/",
}

# Right sidebar: on-page contents and edit link, no GitHub repo-stats box.
html_sidebars = {"**": ["sidebars/localtoc.html", "sidebars/edit-this-page.html"]}

html_theme_options = theme_options(
    github_url="https://github.com/nominal-io/instro",
    light_logo="_static/logo/instro-logo-solid-black.svg",
    dark_logo="_static/logo/instro-logo-solid-white.svg",
    discord_url="https://discord.gg/nN4RzhQkr",
    # section tabs; the sidebar follows them (nominal_sphinx_theme)
    nav_links=[
        {"title": "Guides", "url": "index"},
        {"title": "Instruments", "url": "instruments/index"},
        {"title": "Examples", "url": "examples/index"},
        {"title": "Reference", "url": "ref/index"},
        {"title": "GitHub", "url": "https://github.com/nominal-io/instro"},
    ],
    # header icons, before the theme's buttons
    nav_socials=[
        "github",
        "discord",
        {"name": "Forum", "url": "https://community.instro.nominal.io", "icon": "lucide:messages-square"},
    ],
    # left nav lists pages only; generated class pages are reached from their tables
    toctree_maxdepth=1,
)
add_module_names = False


def _drop_basemodel_init_doc(app, what, name, obj, options, lines):
    """Drop pydantic's generic ``__init__`` docstring from model pages.

    autoclass_content="both" appends __init__'s docstring; for pydantic models
    that don't define one, that's BaseModel's generic "Create a new model…" text.
    """
    from pydantic import BaseModel
    from sphinx.util.docstrings import prepare_docstring

    if what == "pydantic_model" and "__init__" not in vars(obj):
        base = [ln.strip() for ln in prepare_docstring(BaseModel.__init__.__doc__) if ln.strip()]
        if [ln.strip() for ln in lines if ln.strip()] == base:
            lines.clear()


def _alias_reexports(app, env):
    """Resolve re-exported names to the documented original.

    Points instro.dmm.config.TimingConfig at instro.lib.config.TimingConfig, for
    example. Without this, a type annotation in the re-exporting module falls back
    to a fuzzy match and can pick an unrelated class of the same name
    (instro.modbus.types.TimingConfig).
    """
    py = env.get_domain("py")
    for modname, mod in list(sys.modules.items()):
        if not modname.startswith("instro") or mod is None:
            continue
        for attr, obj in list(vars(mod).items()):
            origin = getattr(obj, "__module__", None)
            qualname = getattr(obj, "__qualname__", None)
            if attr.startswith("_") or not origin or not qualname or origin == modname:
                continue
            target, alias = f"{origin}.{qualname}", f"{modname}.{attr}"
            if target in py.objects and alias not in py.objects:
                py.objects[alias] = py.objects[target]._replace(aliased=True)


def _drop_unread_viewcode_modules(app, env):
    """Keep modules viewcode couldn't read out of its ``_modules/`` index.

    viewcode writes no source page for a module without Python source, such as the
    compiled ``instro.opcua._opcua``, but still links it from the index, so the link
    404s. Its contents stay documented under the public module that re-exports them.
    """
    modules = getattr(env, "_viewcode_modules", {})
    for modname in [name for name, entry in modules.items() if not entry]:
        del modules[modname]


def _hide_edit_link_on_stubs(app, pagename, templatename, context, doctree):
    """Autosummary stubs (ref/**/instro.*) are gitignored, so "Edit this page" would 404."""
    if pagename.startswith("ref/") and pagename.rpartition("/")[2].startswith("instro."):
        context["page_source_suffix"] = ""


def _clip(text, limit=160):
    """``text`` on one line, cut to ``limit`` characters at a word."""
    text = " ".join(text.split())
    if len(text) > limit:
        text = text[: limit - 1].rsplit(" ", 1)[0].rstrip(",;:") + "…"
    return text


def _description(doctree, min_length):
    """The page's first paragraph of prose, skipping ones shorter than ``min_length``."""
    from docutils import nodes
    from sphinx import addnodes

    skip = (
        addnodes.desc_signature,
        nodes.admonition,
        nodes.field_list,
        nodes.table,
        nodes.sidebar,
        nodes.list_item,
    )
    for para in doctree.findall(nodes.paragraph):
        if any(isinstance(a, skip) for a in _ancestors(para)):
            continue
        text = " ".join(para.astext().split())
        # autodoc's "Bases: ..." line
        if text.startswith("Bases: ") or len(text) < max(min_length, 1):
            continue
        return text
    return None


def _ancestors(node):
    while node.parent is not None:
        node = node.parent
        yield node


# Driver pages (a `card:` in front matter) by folder: the instrument noun and what the
# driver does, for their generated search-result title and description.
_DRIVER_CATEGORIES = {
    "psu": ("power supply", "set voltage and current, enable outputs, read measurements"),
    "dmm": ("multimeter", "set functions and ranges, measure voltage, current, resistance"),
    "eload": ("electronic load", "set the mode and level, enable the input, read voltage and current"),
    "awg": ("function generator", "set waveforms, amplitude, and offset, run modulation and bursts"),
    "scope": ("oscilloscope", "set channels, timebase, and triggers, fetch waveforms"),
    "daq": ("DAQ", "configure analog, digital, and relay channels, read and write data"),
    "flowcontroller": ("flow controller", "set flow setpoints, read flow and pressure"),
    "i2c": ("I2C adapter", "read and write I2C devices"),
}


# Reference pages written by hand, by folder: one per instrument category, protocol, or library module.
_REFERENCE_FOLDERS = {"ref/instruments", "ref/protocols", "ref/library"}


def _add_seo(app, pagename, templatename, context, doctree):
    """Set the page's search-result title (``seo_title``) and meta description.

    Front matter wins: ``seo_title:``, and ``myst: html_meta: description:``.
    A hand-written Reference page's title gains "API reference".
    Shibuya renders the ``description`` metadata as ``<meta name="description">``
    and ``og:description`` but drops docutils ``<meta>`` tags unless
    sphinxext-opengraph is loaded, so html_meta's is copied over. Driver and API
    pages get generated ones; other pages fall back to their first paragraph,
    with a 40-character floor that skips image- and badge-only paragraphs.
    """
    from docutils import nodes
    from markupsafe import Markup

    meta = context.get("meta") or {}
    if pagename.startswith("_modules/"):
        # viewcode's source listings have no doctree
        module = pagename.removeprefix("_modules/").replace("/", ".")
        description = (
            "Source code of the instro Python library's modules."
            if module == "index"
            else f"Source code of the {module} module, part of the instro Python library."
        )
        context["meta"] = {**meta, "description": description}
        return
    if doctree is None:
        return
    folder, _, name = pagename.rpartition("/")
    title, description = meta.get("seo_title"), meta.get("description")
    if not description:
        tag = next((n for n in doctree.findall(nodes.meta) if n.get("name") == "description"), None)
        description = tag["content"] if tag else None

    if "card" in meta and folder in _DRIVER_CATEGORIES:
        card, noun, does = meta["card"], *_DRIVER_CATEGORIES[folder]
        article = "an" if card[0] in "AEIOU" else "a"
        title = title or f"{card} Python Driver ({name}) - instro"
        description = description or (
            f"Control {article} {card} {noun} from Python with the instro {name} driver: {does}."
        )
    elif pagename.startswith("ref/") and name.startswith("instro."):
        module, _, obj = name.rpartition(".")
        title = title or f"{obj} ({module}) - instro"
        description = description or _description(doctree, min_length=0)
        description = description or f"API reference for {obj} in {module}, part of the instro Python library."
    elif folder in _REFERENCE_FOLDERS and not title:
        # a guide or an examples page often has the same heading, such as "Modbus" or "Publishers"
        title = f"{Markup(context['title']).striptags()} API reference - instro"
    description = description or _description(doctree, min_length=40)

    if title:
        context["seo_title"] = title
    if description:
        context["meta"] = {**meta, "description": _clip(description)}


def setup(app):
    app.connect("autodoc-process-docstring", _drop_basemodel_init_doc)
    app.connect("env-updated", _alias_reexports)
    app.connect("env-updated", _drop_unread_viewcode_modules)
    app.connect("html-page-context", _hide_edit_link_on_stubs, priority=600)
    app.connect("html-page-context", _add_seo)
