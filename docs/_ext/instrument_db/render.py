"""Turn records into MyST pages: driver stubs, the type and manufacturer indexes, and the searchable home.

Code examples come from one template per ``driver_type`` (``EXAMPLES``). A new library adds a template here;
records of a type with no template still get a stub, with the import line and a pointer to the library.
"""

from __future__ import annotations

import ast
import html
import json
import posixpath
import re
from collections import defaultdict
from collections.abc import Callable
from pathlib import Path

import yaml

from .mock import QUANTITIES, workbook_svg
from .records import InstrumentRecord, category_title, slug
from .type_icons import type_icon

ROOT = "instruments"  # docs folder of the whole section
IMAGE_SUFFIXES = (".png", ".jpg", ".jpeg", ".webp", ".svg")

# driver_type -> (badge label, docs URL of the library, "" for instro itself)
DRIVER_TYPES: dict[str, tuple[str, str]] = {
    "instro": ("instro", ""),
    "pymeasure": ("pymeasure", "https://pymeasure.readthedocs.io"),
    "qcodes": ("QCoDeS", "https://microsoft.github.io/Qcodes/"),
}

# driver_type -> what to say about the library on its landing page. A library with no entry still gets a page.
LIBRARY_BLURBS: dict[str, str] = {
    "instro": "instro is Nominal's open-source Python library for test and measurement: typed instrument classes "
    "that publish their readings to Nominal, a file, or a destination of your own.",
    "pymeasure": "PyMeasure is an open-source Python package of instrument drivers and measurement tools.",
    "qcodes": "QCoDeS is an open-source Python framework for instrument control and data acquisition in "
    "physics experiments.",
}

CATEGORY_NOUN = {
    "psu": "power supply",
    "dmm": "multimeter",
    "eload": "electronic load",
    "scope": "oscilloscope",
    "awg": "function generator",
    "daq": "data acquisition system",
    "i2c": "I2C adapter",
    "flowcontroller": "flow controller",
    "sdr": "software defined radio",
    "vna": "network analyzer",
    "spectrum": "spectrum analyzer",
    "temperature": "temperature controller",
    "lockin": "lock-in amplifier",
    "motion": "motion controller",
    "laser": "laser instrument",
    "pressure": "pressure or vacuum instrument",
    "rf": "RF instrument",
}
_CHANNEL_CATEGORIES = {"psu", "scope", "awg"}  # instrument classes that take num_channels


def doc_for(record: InstrumentRecord) -> str:
    return f"{ROOT}/{record.driver_type}/{record.id}"


def url_for(doc: str) -> str:
    """Folder-style (dirhtml) URL of a docname, relative to the site root."""
    return posixpath.dirname(doc) + "/" if doc.endswith("/index") else doc + "/"


def rel_url(from_doc: str, to_doc: str) -> str:
    """Relative link between two pages of a dirhtml build."""
    start = posixpath.dirname(url_for(from_doc).rstrip("/") + "/x")
    return posixpath.relpath(url_for(to_doc), start or ".") + "/"


def noun(record: InstrumentRecord) -> str:
    return CATEGORY_NOUN.get(record.category, "instrument")


def summary_of(record: InstrumentRecord) -> str:
    s = record.summary
    if not s or s.lower().startswith(("the base class", "mixin", "abstract")):
        return f"{record.manufacturer} {record.model} {noun(record)}"
    return s


# -- code examples ---------------------------------------------------------------------------------------


def _placeholder(param: str) -> str:
    return f'"<{param}>"'


def _instro_example(r: InstrumentRecord) -> list[tuple[str, str]]:
    x = r.extra
    channels = x.get("num_channels") or 1
    args = [_placeholder(p) for p in x.get("required_params", [])]
    if "num_channels" in x.get("param_names", []) and "num_channels" not in x.get("required_params", []):
        args.append(f"num_channels={channels}")
    driver = f"{r.name}({', '.join(args)})"
    module = x.get("import_from") or "instro.drivers"
    cls, inst_module = x.get("instrument_class"), x.get("instrument_module")
    if not cls:
        return [("python", f"from {module} import {r.name}\n\ndriver = {driver}\n")]
    var = cls.removeprefix("Instro").lower() if cls.startswith("Instro") else "device"
    label = cls.removeprefix("Instro") if cls.startswith("Instro") else "Device"
    lines = [f"from {inst_module} import {cls}", f"from {module} import {r.name}", ""]
    call = [f'    name="my{label}",', f"    driver={driver},"]
    if r.category in _CHANNEL_CATEGORIES:
        call.append(f"    num_channels={channels},")
    lines += [f"{var} = {cls}(", *call, ")"]
    return [("python", "\n".join(lines) + "\n")]


def _pymeasure_example(r: InstrumentRecord) -> list[tuple[str, str]]:
    x = r.extra
    package = x["package_import"]
    rest = (x.get("required_params") or ["adapter"])[1:]
    args = ", ".join(['"<visa_resource>"', *[_placeholder(p) for p in rest]])
    var = slug(r.name).replace("-", "_")
    direct = [f"from {package} import {r.name}", "", f"{var} = {r.name}({args})"]
    if x.get("read_example"):
        direct.append(f"print({var}.{x['read_example']})")
    publish = [
        f"from {package} import {r.name}",
        "",
        "from instro.pymeasure import PymeasureInstrument",
        "",
        "with PymeasureInstrument(",
        f'    name="{var}",',
        f"    instrument={r.name}({args}),",
        '    dataset_rid="<dataset rid>",',
        ") as instrument:",
        *(
            [f"    print(instrument.device.{x['read_example']})"]
            if x.get("read_example")
            else ["    instrument.start()"]
        ),
    ]
    return [("python", "\n".join(direct) + "\n"), ("python", "\n".join(publish) + "\n")]


def _qcodes_example(r: InstrumentRecord) -> list[tuple[str, str]]:
    x = r.extra
    package = x["package_import"]
    var = slug(r.name).replace("-", "_")
    args = ", ".join([f'"{var}_driver"', *[_placeholder(p) for p in (x.get("required_params") or ["name"])[1:]]])
    direct = [f"from {package} import {r.name}", "", f"{var} = {r.name}({args})"]
    publish = [
        f"from {package} import {r.name}",
        "",
        "from instro.qcodes import QcodesInstrument",
        "",
        "with QcodesInstrument(",
        f'    name="{var}",',
        f"    instrument={r.name}({args}),",
        '    dataset_rid="<dataset rid>",',
        ") as instrument:",
        "    instrument.start()  # publishes every get and set on instrument.device",
        "    # read or set parameters here, e.g. instrument.device.<parameter>()",
    ]
    return [("python", "\n".join(direct) + "\n"), ("python", "\n".join(publish) + "\n")]


EXAMPLES: dict[str, Callable[[InstrumentRecord], list[tuple[str, str]]]] = {
    "instro": _instro_example,
    "pymeasure": _pymeasure_example,
    "qcodes": _qcodes_example,
}


def _constructs(node: ast.stmt, class_name: str) -> str | None:
    """The variable name when ``node`` is ``var = ClassName(...)``, else None."""
    if not (isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name)):
        return None
    call = node.value
    if not isinstance(call, ast.Call):
        return None
    func = call.func
    named = func.id if isinstance(func, ast.Name) else func.attr if isinstance(func, ast.Attribute) else None
    return node.targets[0].id if named == class_name else None


def with_instro(r: InstrumentRecord, code: str) -> str | None:
    """A pymeasure docstring example rewritten to publish through instro.

    ``attach()`` goes right after the line that builds the instrument and ``recorder.close()`` at the end, so
    everything else is the pymeasure example as written. None when the example does not construct the
    driver at its top level (or is not valid Python), since there is nowhere to attach.
    """
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return None
    built = next(((n, v) for n in tree.body if (v := _constructs(n, r.name))), None)
    if built is None:
        return None
    node, var = built
    lines = code.splitlines()
    imports = [n for n in tree.body if isinstance(n, ast.Import | ast.ImportFrom)]
    new_imports = ["from instro.lib import NominalCorePublisher", "from instro.pymeasure import attach"]
    if not any(isinstance(n, ast.ImportFrom) and any(a.name == r.name for a in n.names) for n in imports):
        new_imports.insert(0, f"from {r.extra['package_import']} import {r.name}")
    at = max((n.end_lineno or 0 for n in imports), default=0)
    attach = f'recorder = attach({var}, "{var}", [NominalCorePublisher(dataset_rid="<dataset rid>")])'
    out: list[tuple[str, bool]] = []
    for i, line in enumerate(lines, start=1):
        out.append((line, False))
        if i == at:
            out += [(imp, True) for imp in new_imports]
        if i == node.end_lineno:
            out.append((attach, True))
    if at == 0:
        out = [(imp, True) for imp in new_imports] + [("", False)] + out
    out += [("", False), ("recorder.close()  # flush and close the publishers", True)]
    return "\n".join(line for line, _ in out) + "\n"


def with_wrapper(r: InstrumentRecord, code: str) -> str | None:
    """A pymeasure docstring example rewritten as new instro code.

    The line that builds the instrument becomes ``with PymeasureInstrument(...) as var:``, the rest of the
    example moves inside it, and each use of ``var`` becomes ``var.device``, pymeasure's own instrument. None
    when ``with_instro`` would also return None.
    """
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return None
    built = next(((n, v) for n in tree.body if (v := _constructs(n, r.name))), None)
    if built is None:
        return None
    node, var = built
    lines = code.splitlines()
    imports = [n for n in tree.body if isinstance(n, ast.Import | ast.ImportFrom) and (n.end_lineno or 0) < node.lineno]
    new_imports = ["from instro.pymeasure import PymeasureInstrument"]
    if not any(isinstance(n, ast.ImportFrom) and any(a.name == r.name for a in n.names) for n in tree.body):
        new_imports.insert(0, f"from {r.extra['package_import']} import {r.name}")
    at = max((n.end_lineno or 0 for n in imports), default=0)
    segment = ast.get_source_segment(code, node.value) or ""
    instrument = ast.unparse(node.value) if "\n" in segment else segment
    head = [
        "with PymeasureInstrument(",
        f'    name="{var}",',
        f"    instrument={instrument},",
        '    dataset_rid="<dataset rid>",',
        f") as {var}:",
    ]
    if not any(line.strip() for line in lines[node.end_lineno or 0 :]):
        return None  # nothing to run inside the with block
    uses: dict[int, list[int]] = {}
    for n in ast.walk(tree):
        if isinstance(n, ast.Name) and n.id == var and n.lineno > (node.end_lineno or 0):
            uses.setdefault(n.lineno, []).append(n.col_offset)  # col_offset counts UTF-8 bytes

    out: list[tuple[str, bool]] = []
    for i, line in enumerate(lines, start=1):
        if i < node.lineno:
            out.append((line, False))
            if i == at:
                out += [(imp, True) for imp in new_imports]
        elif i == node.lineno:
            out += [(h, True) for h in head]
        elif i > (node.end_lineno or 0):
            raw = line.encode()
            for col in sorted(uses.get(i, []), reverse=True):
                raw = raw[: col + len(var)] + b".device" + raw[col + len(var) :]
            text = raw.decode()
            out.append(("    " + text if text.strip() else "", i in uses))
    if at == 0:
        out = [(imp, True) for imp in new_imports] + [("", False)] + out
    return "\n".join(line for line, _ in out) + "\n"


def _fence(code: str) -> str:
    return f"```python\n{code}```\n"


def _pymeasure_api_url(r: InstrumentRecord) -> str:
    """URL of the driver class in the pymeasure API reference."""
    module = r.import_path.rsplit(".", 1)[0]
    return (
        f"https://pymeasure.readthedocs.io/en/latest/api/instruments/{r.extra['vendor_package']}"
        f"/{module.rsplit('.', 1)[1]}.html#{r.import_path}"
    )


def _reference_link(r: InstrumentRecord) -> str:
    """Link to the driver class in its library's API reference: instro's own, or pymeasure's."""
    if r.driver_type == "pymeasure":
        return f"[`{r.name}`]({_pymeasure_api_url(r)})"
    return f"{{py:obj}}`{r.name} <{r.import_path}>`"


def _body(r: InstrumentRecord, srcdir: Path) -> str:
    if r.driver_type == "instro":
        out = ["## Creating the instrument\n", _fence(_instro_example(r)[0][1])]
        guide = r.extra.get("instrument_class")
        if guide and (srcdir / f"{r.category}.md").is_file():
            out.append(f"{r.name} drives an [`{guide}`](/{r.category}.md).\n")
        out.append(
            f"Parameters and methods specific to {{py:obj}}`{r.name} <{r.import_path}>` are in the "
            "[Reference](/ref/index.md).\n"
        )
        return "\n".join(out)
    if r.driver_type == "pymeasure":
        direct, publish = _pymeasure_example(r)
        api = _pymeasure_api_url(r)
        examples = r.extra.get("examples", [])
        attach_form = next((t for code in examples if (t := with_instro(r, code))), None)
        wrapper_form = next((t for code in examples if (t := with_wrapper(r, code))), None)
        adapted = bool(attach_form or wrapper_form)
        wrapper_form = wrapper_form or publish[1]
        if not attach_form:
            var = slug(r.name).replace("-", "_")
            lines = direct[1].splitlines()
            at = next(i for i, ln in enumerate(lines) if ln.startswith(f"{var} = "))
            lines.insert(
                at + 1, f'recorder = attach({var}, "{var}", [NominalCorePublisher(dataset_rid="<dataset rid>")])'
            )
            lines = [
                "from instro.lib import NominalCorePublisher",
                "from instro.pymeasure import attach",
                *lines,
                "recorder.close()  # flush and close the publishers",
            ]
            attach_form = "\n".join(lines) + "\n"

        def block(code: str) -> str:
            return f"```python\n{code}```\n"

        closing = (
            f"The examples are adapted from the [pymeasure documentation for `{r.name}`]({api}), "
            "which lists every property and method.\n"
            if adapted
            else f"For the full list of properties and methods, see the [pymeasure documentation for "
            f"`{r.name}`]({api}).\n"
        )
        return "\n".join(
            [
                "## Publishing through instro\n",
                f"instro publishes the commands you send to a {r.name} and the values you read from it, through "
                "any [publisher](/library/publishers.md). It takes two forms, both described in the "
                '[pymeasure guide](/library/pymeasure.md). Install with `uv add "instro[pymeasure]"`.\n',
                "### With a PymeasureInstrument\n",
                "[`PymeasureInstrument`](/library/pymeasure.md#write-new-instro-code) wraps the driver in an "
                "instro instrument, with tags and background polling. The instrument is created inside the "
                "`with` block, and `.device` is the pymeasure instrument.\n",
                block(wrapper_form),
                "### With existing pymeasure code (`attach()`)\n",
                "[`attach()`](/library/pymeasure.md#publish-from-existing-code) adds publishing to pymeasure "
                "code you already have. The imports, the `attach()` call after the instrument is created, "
                "and `recorder.close()` are all that instro adds.\n",
                block(attach_form),
                closing,
            ]
        )
    if r.driver_type == "qcodes":
        direct, publish = _qcodes_example(r)
        var = slug(r.name).replace("-", "_")
        lines = direct[1].splitlines()
        at = next(i for i, ln in enumerate(lines) if ln.startswith(f"{var} = "))
        lines.insert(at + 1, f'recorder = attach({var}, "{var}", [NominalCorePublisher(dataset_rid="<dataset rid>")])')
        attach_form = "\n".join(
            [
                "from instro.lib import NominalCorePublisher",
                "from instro.qcodes import attach",
                *lines,
                f"# read or set parameters here, e.g. {var}.<parameter>()",
                "recorder.close()  # flush and close the publishers",
            ]
        )
        return "\n".join(
            [
                "## Publishing through instro\n",
                f"instro publishes the commands you send to a {r.name} and the values you read from it, through "
                "any [publisher](/library/publishers.md). It takes two forms, both described in the "
                "[QCoDeS guide](/library/qcodes.md). Install with `uv add \"instro[qcodes]\"`.\n",
                "### With a QcodesInstrument\n",
                "[`QcodesInstrument`](/library/qcodes.md#write-new-instro-code) wraps the driver in an "
                "instro instrument, with tags and background polling. The instrument is created inside the "
                "`with` block, and `.device` is the QCoDeS instrument.\n",
                _fence(publish[1]),
                "### With existing QCoDeS code (`attach()`)\n",
                "[`attach()`](/library/qcodes.md#publish-from-existing-code) adds publishing to QCoDeS "
                "code you already have. The imports, the `attach()` call after the instrument is created, "
                "and `recorder.close()` are all that instro adds.\n",
                _fence(attach_form + "\n"),
                f"QCoDeS drivers register their parameters when they connect, so this page can't list them. "
                f"See the [QCoDeS documentation](https://microsoft.github.io/Qcodes/) for `{r.name}`, or run "
                f"`instro qcodes describe` against the instrument ([CLI](/cli.md#instro-qcodes)).\n",
            ]
        )
    return "\n".join(["## Usage\n", f"```python\nfrom {r.import_path.rsplit('.', 1)[0]} import {r.name}\n```\n"])


def _image(r: InstrumentRecord, srcdir: Path) -> str | None:
    """Path of the device's picture relative to the docs root, if there is one.

    Looked up by convention, so adding ``images/<driver_type>/<id>.png`` is all it takes. Instro drivers also
    reuse the ``docs/<category>/<ClassName>.png`` that their driver page already has.
    """
    candidates = [f"{ROOT}/images/{r.driver_type}/{r.id}{s}" for s in IMAGE_SUFFIXES]
    if r.driver_type == "instro":
        candidates += [f"{r.category}/{r.name}{s}" for s in IMAGE_SUFFIXES]
    return next((c for c in candidates if (srcdir / c).is_file()), None)


KEYWORDS_FILE = "_data/instrument_keywords.yaml"
_FRONT_MATTER = re.compile(r"\A---\r?\n(.*?)\r?\n---[ \t]*(?:\r?\n|\Z)", re.DOTALL)


def _keyword_list(value: object, where: str) -> list[str]:
    if value is None:  # ``keywords:`` with nothing after it
        return []

    def is_word(v: object) -> bool:  # bool is an int subclass: an unquoted yes/no/true must not become "True"
        return isinstance(v, (str, int, float)) and not isinstance(v, bool)

    if is_word(value):  # YAML reads a bare model number such as 2401 as a number
        value = [value]
    if not isinstance(value, list) or not all(is_word(v) for v in value):
        raise ValueError(f"instrument_db: {where}: keywords must be a string or a list of strings")
    return [str(v).strip() for v in value if str(v).strip()]


def _keywords_file(path: Path) -> dict[str, list[str]]:
    if not path.is_file():
        return {}
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    if not isinstance(data, dict):
        raise ValueError(f"instrument_db: {path.name}: expected a mapping of <driver_type>/<id> to keywords")
    return {str(k): _keyword_list(v, f"{path.name}: {k}") for k, v in data.items()}


def _page_keywords(path: Path) -> list[str]:
    if not path.is_file():
        return []
    match = _FRONT_MATTER.match(path.read_text(encoding="utf-8"))
    meta = (yaml.safe_load(match.group(1)) if match else None) or {}
    return _keyword_list(meta.get("keywords"), path.name) if isinstance(meta, dict) else []


def keywords_for(r: InstrumentRecord, srcdir: Path) -> list[str]:
    """Extra search terms for an instrument: models, families, and product names it covers that its name doesn't.

    Optional. An instro driver lists them in its page's front matter (``keywords: [T4, T7, T8]`` in
    ``docs/<category>/<ClassName>.md``); any instrument can also be listed in ``_data/instrument_keywords.yaml``
    under ``<driver_type>/<id>``. Both are read at build time, so they need no snapshot refresh.
    """
    words = _keywords_file(srcdir / KEYWORDS_FILE).get(f"{r.driver_type}/{r.id}", [])
    if r.driver_type == "instro":
        words = words + _page_keywords(srcdir / r.category / f"{r.name}.md")
    unique: dict[str, str] = {}
    for w in words:
        unique.setdefault(w.lower(), w)
    return list(unique.values())


def _registration() -> list[str]:
    """The code that creates a bench's asset, dataset and run."""
    return [
        "import pandas as pd",
        "from nominal.core import NominalClient",
        "",
        'client = NominalClient.from_profile("default")',
        "bench = client.get_or_create_asset_by_properties(",
        '    {"bench_id": "bench-1"}, name="Bench 1"',
        ")",
        'dataset = bench.get_or_create_dataset("bench", name="Bench 1 instruments")',
        "run = bench.create_run(",
        '    "Bench 1 session", start=pd.Timestamp.now(tz="UTC").floor("s"), end=None',
        ")",
    ]


def _workbook(title: str) -> list[str]:
    """The last two lines of each example: the workbook for the run, and its link."""
    return [
        f'workbook = run.create_workbook(title="{title} readings")',
        "print(workbook.nominal_url)  # open it to plot the channels",
    ]


def _measurable(prop: str) -> bool:
    return any(t in prop.lower() for tokens, *_ in QUANTITIES for t in tokens)


def _nominal_code(r: InstrumentRecord) -> tuple[str, str] | None:
    """The code that sends the instrument's data to a dataset, and the name its channels carry.

    None for a driver type with no publisher recipe.
    """
    if r.driver_type == "instro":
        code = _instro_example(r)[0][1].rstrip("\n").splitlines()
        name = next((ln.split('"')[1] for ln in code if ln.strip().startswith("name=")), r.name)
        if "name=" in "".join(code):
            code = [*code[:-1], "    publishers=[NominalCorePublisher(dataset=dataset)],", code[-1]]
            var = next(ln.split(" = ")[0] for ln in code if " = " in ln and ln.endswith("("))
            tail = [f"{var}.open()", f"{var}.start()  # read in the background, and send each reading to the dataset"]
        else:
            tail = []
        split = code.index("")
        imports = [*code[:split], "from instro.lib import NominalCorePublisher"]
        lines = [*imports, "", *_registration(), "", *code[split + 1 :], *tail, "", *_workbook(r.display_name)]
        return "\n".join(lines) + "\n", name
    if r.driver_type == "pymeasure":
        x = r.extra
        var = slug(r.name).replace("-", "_")
        args = ", ".join(
            ['"<visa_resource>"', *[_placeholder(p) for p in (x.get("required_params") or ["adapter"])[1:]]]
        )
        prop = str(x.get("read_example") or "")
        poll = [f'    poll=["{prop}"],'] if _measurable(prop) else []
        lines = [
            f"from {x['package_import']} import {r.name}",
            "from instro.lib import NominalCorePublisher",
            "from instro.pymeasure import PymeasureInstrument",
            "",
            *_registration(),
            "",
            f"{var} = PymeasureInstrument(",
            f'    name="{var}",',
            f"    instrument={r.name}({args}),",
            "    publishers=[NominalCorePublisher(dataset=dataset)],",
            *poll,
            ")",
            *([f"{var}.start()  # poll in the background, and send each reading to the dataset"] if poll else []),
            "",
            *_workbook(r.display_name),
        ]
        return "\n".join(lines) + "\n", var
    if r.driver_type == "qcodes":
        x = r.extra
        var = slug(r.name).replace("-", "_")
        args = ", ".join([f'"{var}_driver"', *[_placeholder(p) for p in (x.get("required_params") or ["name"])[1:]]])
        lines = [
            f"from {x['package_import']} import {r.name}",
            "from instro.lib import NominalCorePublisher",
            "from instro.qcodes import QcodesInstrument",
            "",
            *_registration(),
            "",
            f"{var} = QcodesInstrument(",
            f'    name="{var}",',
            f"    instrument={r.name}({args}),",
            "    publishers=[NominalCorePublisher(dataset=dataset)],",
            ")  # every get and set on the QCoDeS instrument is sent to the dataset",
            "",
            *_workbook(r.display_name),
        ]
        return "\n".join(lines) + "\n", var
    return None


def _nominal_section(r: InstrumentRecord) -> str:
    """The page's last section: the code that sends the data to Nominal, then a mock of the workbook it fills."""
    built = _nominal_code(r)
    if built is None:
        return ""
    code, name = built
    badge = DRIVER_TYPES.get(r.driver_type, (r.driver_type,))[0]
    figure = (
        '<figure class="nbm-figure">'
        f"{workbook_svg(r, name, r.display_name)}"
        "<figcaption>An illustrative mock of the workbook. The channels are named for the instrument, and the "
        "traces are made up.</figcaption></figure>\n"
        '<p class="nbm-link">A workbook link looks like this: <code>https://app.gov.nominal.io/w/[workbook_id]...</code></p>'
        f'<p class="nbm-cta"><a class="nbm-cta-button" href="{NOMINAL_CTA_URL}">Find out if your company is using Nominal</a></p>'
    )
    return "\n".join(
        [
            "## Send the data to Nominal\n",
            f"With {badge}, the {r.display_name} sends each reading to a Nominal dataset, where your team can plot "
            "it, compare runs, and analyze it together. This code creates an asset for the bench, a dataset and a "
            "run, and a workbook scoped to the run, then publishes the readings to the dataset. See [Bench bring-up](https://dev.nominal.io/learning/guides/test-and-measurement/bench-bringup/) "
            "for the same steps on a whole bench.\n",
            f"```python\n{code}```\n",
            "Open the Workbook link and plot the instrument's channels, as in the mock below.\n",
            f"```{{raw}} html\n{figure}\n```\n",
        ]
    )


# nominal.io's own call to action, as its site header builds it on the platform overview page: ``from`` is the
# page it was clicked on and ``cta`` is where on that page.
NOMINAL_CTA_URL = "https://nominal.io/demo?from=%2Finstro%2Fdocs&amp;cta=find-out"

VIDEOS_FILE = "_data/instrument_videos.json"


def _video_for(r: InstrumentRecord, srcdir: Path) -> dict[str, str] | None:
    """The short for ``r``'s vendor and instrument type, if there is one: matched on both, not on the model.

    ``_data/instrument_videos.json`` is a list of ``{manufacturer, category, youtube_id, title, caption}``.
    """
    path = srcdir / VIDEOS_FILE
    if not path.is_file():
        return None
    for video in json.loads(path.read_text(encoding="utf-8")):
        if video["category"] == r.category and video["manufacturer"].lower() == r.manufacturer.lower():
            return video
    return None


def _video_section(r: InstrumentRecord, srcdir: Path) -> str:
    """A click-to-play short at the end of the page. The player loads only when it is clicked."""
    video = _video_for(r, srcdir)
    if video is None:
        return ""
    e = html.escape
    vid, title = video["youtube_id"], video["title"]
    embed = (
        '<figure class="yt-short">'
        f'<div class="yt-short-frame" data-yt="{e(vid)}" data-title="{e(title)}">'
        f'<button type="button" class="yt-short-play" aria-label="Play: {e(title)}">'
        f'<img src="https://i.ytimg.com/vi/{e(vid)}/hqdefault.jpg" alt="" loading="lazy" decoding="async">'
        '<svg class="yt-short-icon" viewBox="0 0 64 64" aria-hidden="true"><circle cx="32" cy="32" r="30"/>'
        '<path d="M26 20l20 12-20 12z"/></svg></button>'
        f'<noscript><a href="https://www.youtube.com/shorts/{e(vid)}">Watch on YouTube</a></noscript></div>'
        f"<figcaption>{e(video['caption'])}</figcaption></figure>"
    )
    return "\n".join([f"## {title}\n", f"```{{raw}} html\n{embed}\n```\n"])


def _yaml_str(text: str) -> str:
    return json.dumps(text)


def stub_page(r: InstrumentRecord, srcdir: Path) -> str:
    badge, library_url = DRIVER_TYPES.get(r.driver_type, (r.driver_type, ""))
    title = r.display_name
    description = (
        f"Control the {title} {noun(r)} from Python with the {badge} {r.name} driver: "
        "a short code example, and links to its reference."
    )
    image = _image(r, srcdir)
    meta = [
        f"**Library:** [{badge}](/{ROOT}/library/{r.driver_type}.md)"
        + (f" ([docs]({library_url}))" if library_url else ""),
        f"**Type:** [{category_title(r.category)}](/{ROOT}/type/{slug(r.category)}.md)",
        f"**Manufacturer:** [{r.manufacturer}](/{ROOT}/manufacturer/{slug(r.manufacturer)}.md)",
        f"**Reference API:** {_reference_link(r)}",
    ]
    if keywords := keywords_for(r, srcdir):
        meta.append(f"**Covers:** {', '.join(keywords)}")
    parts = [
        "---\norphan: true\n"
        f"seo_title: {_yaml_str(f'{title} Python Driver ({badge}) - instro')}\n"
        f"myst:\n  html_meta:\n    description: {_yaml_str(description)}\n---\n",
        f"# {title}\n",
        f"{{.lead}}\nControl the {title} {noun(r)} from Python with the `{r.name}` driver.\n",
        "  \n".join(meta) + "\n",
    ]
    if image:
        parts.append(f"![{title}](/{image}){{.driver-image}}\n")
    if r.tier == "unstable":
        parts.append(":::{warning}\nThis driver ships in `instro-unstable`. Its API may change without notice.\n:::\n")
    elif r.tier == "contrib":
        parts.append(
            ":::{note}\nCommunity-contributed driver in `instro-contrib`, verified on hardware by its contributor. "
            "See [Contrib drivers](/library/contrib.md).\n:::\n"
        )
    if r.simulated:
        parts.append("This driver simulates the instrument: no hardware is needed.\n")
    parts.append(f"{summary_of(r).rstrip('…')}{'' if summary_of(r).endswith('…') else '.'}\n")
    parts.append(_body(r, srcdir))
    parts.append(_nominal_section(r))
    parts.append(_video_section(r, srcdir))
    return "\n".join(parts)


# -- index pages -----------------------------------------------------------------------------------------


def _group(
    records: list[InstrumentRecord], key: Callable[[InstrumentRecord], str]
) -> dict[str, list[InstrumentRecord]]:
    groups: dict[str, list[InstrumentRecord]] = defaultdict(list)
    for r in records:
        groups[key(r)].append(r)
    return dict(groups)


def _sorted(records: list[InstrumentRecord]) -> list[InstrumentRecord]:
    return sorted(records, key=lambda r: (r.simulated, r.manufacturer.lower(), r.model.lower(), r.driver_type))


def _link_list(records: list[InstrumentRecord]) -> str:
    lines = []
    for r in _sorted(records):
        badge = DRIVER_TYPES.get(r.driver_type, (r.driver_type,))[0]
        lines.append(f"- [{r.display_name}](/{doc_for(r)}.md) ({badge}): {summary_of(r)}")
    return "\n".join(lines) + "\n"


def _front(description: str, seo_title: str = "") -> str:
    # seo_title is the page's search-result title (conf.py's _add_seo), for a page whose heading is only a name
    title = f"seo_title: {_yaml_str(f'{seo_title} - instro')}\n" if seo_title else ""
    return f"---\n{title}myst:\n  html_meta:\n    description: {_yaml_str(description)}\n---\n\n"


def category_pages(records: list[InstrumentRecord]) -> dict[str, str]:
    """``type/<category>`` pages and the ``type/index`` that lists and toctrees them."""
    groups = _group(records, lambda r: r.category)
    order = sorted(groups, key=lambda c: (c == "other", category_title(c)))
    pages = {}
    for cat in order:
        title = category_title(cat)
        pages[f"{ROOT}/type/{slug(cat)}"] = (
            _front(f"{title} supported by instro: {len(groups[cat])} drivers from instro and third-party libraries.")
            + f"# {title}\n\n{{.lead}}\n{len(groups[cat])} supported instruments.\n\n"
            + _link_list(groups[cat])
        )
    items = "\n".join(f"- [{category_title(c)}](/{ROOT}/type/{slug(c)}.md) ({len(groups[c])})" for c in order)
    toc = "\n".join(f"{category_title(c)} <{slug(c)}>" for c in order)
    pages[f"{ROOT}/type/index"] = (
        _front("Browse the instruments instro supports by type.", "Supported instruments by type")
        + f"# By type\n\n{{.lead}}\nBrowse supported instruments by what they measure or source.\n\n{items}\n\n"
        + f"```{{toctree}}\n:hidden:\n\n{toc}\n```\n"
    )
    return pages


def manufacturer_pages(records: list[InstrumentRecord]) -> dict[str, str]:
    groups = _group(records, lambda r: slug(r.manufacturer))
    names = {s: rs[0].manufacturer for s, rs in groups.items()}
    order = sorted(groups, key=lambda s: names[s].lower())
    pages = {}
    for s in order:
        name = names[s]
        pages[f"{ROOT}/manufacturer/{s}"] = (
            _front(
                f"{name} instruments supported by instro: {len(groups[s])} drivers.",
                f"{name} instruments with Python drivers",
            )
            + f"# {name}\n\n{{.lead}}\n{len(groups[s])} supported instruments.\n\n"
            + _link_list(groups[s])
        )
    items = "\n".join(f"- [{names[s]}](/{ROOT}/manufacturer/{s}.md) ({len(groups[s])})" for s in order)
    toc = "\n".join(f"{names[s]} <{s}>" for s in order)
    pages[f"{ROOT}/manufacturer/index"] = (
        _front("Browse the instruments instro supports by manufacturer.", "Supported instruments by manufacturer")
        + f"# By manufacturer\n\n{{.lead}}\nBrowse supported instruments by manufacturer.\n\n{items}\n\n"
        + f"```{{toctree}}\n:hidden:\n\n{toc}\n```\n"
    )
    return pages


THUMB_SUFFIXES = (".webp", ".png", ".jpg", ".jpeg")
TYPE_ICON_DIR = "_static/instrument-types"  # one line drawing per category, for instruments with no photo
def _thumb(r: InstrumentRecord, srcdir: Path, home: str) -> str:
    """URL of the gallery picture, relative to the home page: the device's photo, else its type's line drawing.

    The photo is ``instruments/images/<driver_type>/<id>.webp`` (or png/jpg), found by name like the stub page's
    picture. instro drivers also reuse the ``docs/<category>/<ClassName>.png`` of their driver page.
    """
    names = [f"{ROOT}/images/{r.driver_type}/{r.id}{s}" for s in THUMB_SUFFIXES]
    if r.driver_type == "instro":
        names += [f"{r.category}/{r.name}{s}" for s in IMAGE_SUFFIXES]
    photo = next((n for n in names if (srcdir / n).is_file()), None)
    if photo and photo.startswith(f"{ROOT}/"):
        return posixpath.relpath(photo, ROOT)
    if photo:  # a driver-page picture outside instruments/: copied next to the gallery's own (see __init__)
        return f"images/{r.driver_type}/{r.id}{Path(photo).suffix}"
    return ""


def _icon(category: str, srcdir: Path) -> str:
    """The type's line drawing, relative to the home page (``other`` when the category has none)."""
    name = category if (srcdir / TYPE_ICON_DIR / f"{category}.svg").is_file() else "other"
    return f"../{TYPE_ICON_DIR}/{name}.svg"


def _count(n: int) -> str:
    return f"{n} instrument{'' if n == 1 else 's'}"


def _library_gallery(rs: list[InstrumentRecord], page: str, srcdir: Path) -> str:
    """Cards for ``rs``, for a page two folders below the Instruments home (``library/<type>/``)."""
    out = []
    for i, r in enumerate(rs):
        thumb = _thumb(r, srcdir, f"{ROOT}/index")
        icon = _icon(r.category, srcdir)
        out.append(_card(i, r, page, f"../../{thumb}" if thumb else "", f"../../{icon}"))
    return f'<div class="idb"><div class="idb-grid">{"".join(out)}</div></div>'


def library_pages(records: list[InstrumentRecord], srcdir: Path) -> dict[str, str]:
    """A landing page for each Python library, and ``library/index`` that lists them with their counts.

    Each page has its own title, description and heading, and links to the library's instruments, so a search for
    "<library> instruments" has a page to land on. A library with no records has no page.
    """
    groups = _group(_sorted(records), lambda r: r.driver_type)
    order = sorted(groups, key=lambda t: (t != "instro", t))
    pages = {}
    for dt in order:
        rs = groups[dt]
        label, url = DRIVER_TYPES.get(dt, (dt, ""))
        page = f"{ROOT}/library/{dt}"
        makers = len({slug(r.manufacturer) for r in rs})
        by_type = _group(rs, lambda r: r.category)
        type_links = " · ".join(
            f'<a href="../../?driver={dt}&amp;type={c}">{html.escape(category_title(c))} ({len(by_type[c])})</a>'
            for c in sorted(by_type, key=lambda c: (c == "other", category_title(c)))
        )
        blurb = LIBRARY_BLURBS.get(dt, "")
        install = f'uv add "instro[{dt}]"' if dt != "instro" else "uv add instro"
        pages[page] = (
            "---\n"
            f"seo_title: {_yaml_str(f'{label} instruments: {len(rs)} supported devices - instro')}\n"
            f"myst:\n  html_meta:\n    description: {_yaml_str(f'{len(rs)} instruments with a {label} Python driver, from {makers} manufacturers. Each has a code example, and the data can go to Nominal.')}\n"
            "---\n\n"
            f"# {label} instruments\n\n"
            f"{{.lead}}\n{_count(len(rs))} {'has' if len(rs) == 1 else 'have'} a {label} driver, from {makers} "
            f"{'manufacturer' if makers == 1 else 'manufacturers'}.\n\n"
            f"{blurb}{' ' if blurb else ''}Each instrument's page has a code example, and shows how to send its readings to "
            "Nominal for your team to plot and analyze.\n\n"
            f"```{{raw}} html\n<p><strong>Browse by type:</strong> {type_links}</p>\n```\n\n"
            f"```{{raw}} html\n{_library_gallery(rs, page, srcdir)}\n```\n\n"
            f"## Use {label} with Nominal\n\n"
            f"Install with `{install}`."
            + (f" The {label} documentation is at <{url}>." if url else "")
            + " For how instro sends data to Nominal, see the [pymeasure guide](/library/pymeasure.md)."
            * (dt == "pymeasure")
            + "\n"
        )
    items = "\n".join(
        f"- [{DRIVER_TYPES.get(t, (t,))[0]}](/{ROOT}/library/{t}.md): {_count(len(groups[t]))}" for t in order
    )
    toc = "\n".join(f"{DRIVER_TYPES.get(t, (t,))[0]} <{t}>" for t in order)
    pages[f"{ROOT}/library/index"] = (
        _front(
            "The Python instrument libraries instro works with, and how many instruments each supports.",
            "Supported instruments by Python library",
        )
        + "# By library\n\n{.lead}\nThe Python libraries with instrument drivers that instro can publish to Nominal.\n\n"
        + f"{items}\n\n```{{toctree}}\n:hidden:\n\n{toc}\n```\n"
    )
    return pages


def _search_entry(r: InstrumentRecord, home: str, thumb: str, icon: str, keywords: list[str]) -> dict[str, object]:
    return {
        "n": r.display_name,
        "m": r.manufacturer,
        "ms": slug(r.manufacturer),
        "mo": r.model,
        "cl": r.name,
        "c": r.category,
        "ct": category_title(r.category),
        "t": r.driver_type,
        "u": rel_url(home, doc_for(r)),
        "lu": rel_url(home, f"{ROOT}/library/{r.driver_type}"),
        "s": summary_of(r),
        "k": r.tier,
        "v": r.simulated,
        "i": thumb,
        "ic": icon,
        "kw": keywords,
    }


def _card(i: int, r: InstrumentRecord, home: str, thumb: str, icon: str) -> str:
    """One gallery card: the picture, the manufacturer and model (a link that covers the card), and below them the type
    and a tag for the Python library, which is its own link: to the library's page, or, with JavaScript, a filter."""
    e = html.escape
    badge = DRIVER_TYPES.get(r.driver_type, (r.driver_type,))[0]
    if thumb:
        img = f'<img src="{e(thumb)}" alt="" loading="lazy" decoding="async">'
        frame = f'<span class="idb-card-img">{img}</span>'
    else:
        img = f'<img src="{e(icon)}" alt="" loading="lazy" decoding="async">'
        frame = f'<span class="idb-card-img idb-noimg">{img}</span>'
    tag = (
        f'<a class="idb-card-lib" href="{e(rel_url(home, f"{ROOT}/library/{r.driver_type}"))}" '
        f'data-driver="{e(r.driver_type)}" title="Show the instruments with a {e(badge)} driver">{e(badge)}</a>'
    )
    simulated = '<span class="idb-card-sim">simulated</span>' if r.simulated else ""
    return (
        f'<div class="idb-card" data-i="{i}">{frame}'
        '<div class="idb-card-body">'
        f'<a class="idb-card-link" href="{e(rel_url(home, doc_for(r)))}">'
        f'<span class="idb-card-maker">{e(r.manufacturer)}</span><span class="idb-card-model">{e(r.model)}</span></a>'
        f'<span class="idb-card-meta"><span class="idb-card-type">{e(category_title(r.category))}</span>{tag}{simulated}'
        "</span></div></div>"
    )


# The column headings over list view's rows, hidden in grid view. instrument-db.js copies them over search results.
LIST_HEAD = (
    '<div class="idb-list-head" aria-hidden="true"><span>Manufacturer</span><span>Model</span>'
    '<span class="idb-list-head-meta"><span>Type</span><span>Library</span></span></div>'
)


def _type_tile(category: str, count: int, href: str) -> str:
    e = html.escape
    return (
        f'<a class="idb-type" href="{e(href)}" data-category="{e(category)}" aria-pressed="false">'
        f"{type_icon(category)}"
        f'<span class="idb-type-name">{e(category_title(category))}</span>'
        f'<span class="idb-type-count">{count}</span></a>'
    )


def home_page(records: list[InstrumentRecord], srcdir: Path) -> str:
    """The Instruments tab's home: a gallery with search, type tiles, filters, and both groupings.

    The cards are plain HTML so the page works without JavaScript (the type tiles then link to their pages);
    ``instrument-db.js`` adds ranked search, filtering, and the type/manufacturer toggle, over the JSON embedded
    at the end.
    """
    home = f"{ROOT}/index"
    ordered = _sorted(records)
    index = {id(r): i for i, r in enumerate(ordered)}
    by_type = _group(ordered, lambda r: r.category)
    by_maker = _group(ordered, lambda r: slug(r.manufacturer))
    thumbs = {id(r): _thumb(r, srcdir, home) for r in ordered}
    icons = {c: _icon(c, srcdir) for c in by_type}
    e = html.escape

    def card(r: InstrumentRecord) -> str:
        return _card(index[id(r)], r, home, thumbs[id(r)], icons[r.category])

    def section(title: str, href: str, rs: list[InstrumentRecord]) -> str:
        cards = "".join(card(r) for r in rs)
        return (
            f'<section class="idb-group"><h2 class="idb-group-title"><a href="{e(href)}">{e(title)}</a>'
            f'<span class="idb-count-chip">{len(rs)}</span></h2><div class="idb-grid">{LIST_HEAD}{cards}</div></section>'
        )

    cats = sorted(by_type, key=lambda c: (c == "other", category_title(c)))
    types_html = "".join(section(category_title(c), rel_url(home, f"{ROOT}/type/{slug(c)}"), by_type[c]) for c in cats)
    makers = sorted(by_maker, key=lambda s: by_maker[s][0].manufacturer.lower())
    makers_html = "".join(
        section(by_maker[s][0].manufacturer, rel_url(home, f"{ROOT}/manufacturer/{s}"), by_maker[s]) for s in makers
    )
    # the manufacturer filter lists every manufacturer; instrument-db.js keeps each one's count up to date
    maker_options = "".join(
        f'<option value="{e(s)}" data-name="{e(by_maker[s][0].manufacturer)}">'
        f"{e(by_maker[s][0].manufacturer)} ({len(by_maker[s])})</option>"
        for s in makers
    )

    tiles = "".join(_type_tile(c, len(by_type[c]), rel_url(home, f"{ROOT}/type/{slug(c)}")) for c in cats)
    driver_types = sorted({r.driver_type for r in ordered}, key=lambda t: (t != "instro", t))
    counts = {t: sum(1 for r in ordered if r.driver_type == t) for t in driver_types}

    def chip(t: str) -> str:
        label = DRIVER_TYPES.get(t, (t,))[0]
        return (
            f'<button type="button" class="idb-chip" data-driver="{e(t)}" aria-pressed="false" '
            f'title="Show the {counts[t]} instruments with a {e(label)} driver">{e(label)}'
            f'<span class="idb-chip-count">{counts[t]}</span></button>'
        )

    chips = "".join(chip(t) for t in driver_types)
    data = json.dumps(
        [_search_entry(r, home, thumbs[id(r)], icons[r.category], keywords_for(r, srcdir)) for r in ordered],
        separators=(",", ":"),
    ).replace("</", "<\\/")
    widget = f"""
<div class="idb" data-idb>
  <div class="idb-bar">
    <input class="idb-search" type="search" placeholder="Search a model, manufacturer, or type, e.g. 34461A" aria-label="Search instruments" autocomplete="off" spellcheck="false">
  </div>
  <div class="idb-libs"><span class="idb-libs-label">Python library</span>
    <div class="idb-chips" role="group" aria-label="Python library">{chips}</div>
    <a class="idb-libs-all" href="{rel_url(home, f"{ROOT}/library/index")}">About each library</a>
    <select class="idb-maker" aria-label="Manufacturer" hidden><option value="" data-name="All manufacturers">All manufacturers ({len(ordered)})</option>{maker_options}</select></div>
  <div class="idb-types" role="group" aria-label="Instrument type">{tiles}</div>
  <div class="idb-controls">
    <div class="idb-layout" role="group" aria-label="Layout" hidden>
      <button type="button" class="idb-layout-btn" data-layout="grid" aria-pressed="true" aria-label="Grid view" title="Grid view"><svg viewBox="0 0 16 16" width="16" height="16" aria-hidden="true" focusable="false"><rect x="1.5" y="1.5" width="5" height="5" rx="1"/><rect x="9.5" y="1.5" width="5" height="5" rx="1"/><rect x="1.5" y="9.5" width="5" height="5" rx="1"/><rect x="9.5" y="9.5" width="5" height="5" rx="1"/></svg></button>
      <button type="button" class="idb-layout-btn" data-layout="list" aria-pressed="false" aria-label="List view" title="List view"><svg viewBox="0 0 16 16" width="16" height="16" aria-hidden="true" focusable="false"><rect x="1.5" y="2" width="13" height="2.5" rx="1"/><rect x="1.5" y="6.75" width="13" height="2.5" rx="1"/><rect x="1.5" y="11.5" width="13" height="2.5" rx="1"/></svg></button>
    </div>
    <div class="idb-view" role="group" aria-label="Group by">
      <button type="button" class="idb-chip" data-view="type" aria-pressed="true">By type</button>
      <button type="button" class="idb-chip" data-view="manufacturer" aria-pressed="false">By manufacturer</button>
    </div>
  </div>
  <p class="idb-status" aria-live="polite">{len(ordered)} instruments</p>
  <div class="idb-grid idb-results" hidden></div>
  <div class="idb-browse" data-group="type">{types_html}</div>
  <div class="idb-browse" data-group="manufacturer" hidden>{makers_html}</div>
  <script type="application/json" id="idb-data">{data}</script>
</div>
"""
    return (
        _front(
            f"Search and browse the {len(ordered)} instruments supported through instro, by type or manufacturer, "
            "with a Python example for each."
        )
        + "# Supported instruments\n\n"
        + f"{{.lead}}\nWorks with the instruments on your bench: {len(ordered)} drivers, each with a Python example.\n\n"
        + f"```{{raw}} html\n{widget}```\n\n"
        + "If your instrument is not listed, see [Custom Driver Development](/library/custom-instruments.md), "
        + "or open a [Driver Request](https://github.com/nominal-io/instro/issues) issue on GitHub.\n"
    )
