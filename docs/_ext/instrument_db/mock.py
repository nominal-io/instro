"""An illustrative mock of a Nominal workbook, as inline SVG, for each instrument's page.

The mock shows the channels an instrument of that category publishes as stacked plots, with traces that look like
the data (a supply's voltage settling on its setpoint, a thermometer's temperature approaching a setpoint). It is
drawn, not measured: the traces come from a seeded generator, so a build is reproducible. Colors come from the
page's theme variables (see ``.nbm`` in ``custom.css``), so it follows light and dark mode.
"""

from __future__ import annotations

import html
import math
import random
from dataclasses import dataclass, field
from typing import Any

from .records import InstrumentRecord

SECONDS = 50
POINTS = 200
COLORS = ("#2f9e83", "#e0a030", "#7b61d1", "#3a7bd5")
WIDTH = 960
CHROME = 44  # the browser bar
APPBAR = 48  # the workbook title and tabs
AXIS = 46  # the time axis under the plots
SIDE = 244  # the channel list's width
LEFT = 58  # room for the y axis, inside the chart


@dataclass(frozen=True)
class Trace:
    """One published channel: its name under the instrument, its unit, and the kind of signal."""

    suffix: str
    unit: str
    kind: str
    params: dict[str, Any] = field(default_factory=dict)


# category -> the channels an instrument of that category publishes, first the one to look at.
# instro names are the ones its categories publish (``<name>.ch1.voltage``); a pymeasure property is published under
# its own name, so these are the usual ones for the category.
SPECS: dict[str, tuple[Trace, ...]] = {
    "psu": (
        Trace("ch1.voltage", "V", "settle", {"set": 5.0, "dip": 0.06}),
        Trace("ch1.current", "A", "steps", {"levels": (0.02, 0.5, 1.0, 0.25)}),
    ),
    "dmm": (Trace("dc_voltage", "V", "drift", {"base": 5.0, "amp": 0.002, "noise": 0.0006}),),
    "eload": (
        Trace("ch1_current", "A", "steps", {"levels": (0.0, 1.0, 2.5, 1.0)}),
        Trace("ch1_voltage", "V", "settle", {"set": 12.0, "dip": 0.5}),
    ),
    "scope": (
        Trace("ch1.waveform", "V", "sine", {"amp": 1.0, "cycles": 18}),
        Trace("ch2.waveform", "V", "sine", {"amp": 0.6, "cycles": 9, "offset": 0.2}),
    ),
    "awg": (
        Trace("ch1.frequency.cmd", "Hz", "steps", {"levels": (1000.0, 2000.0, 5000.0, 2000.0), "noise": 0.0}),
        Trace("ch1.amplitude.cmd", "V", "steps", {"levels": (0.5, 1.0, 1.0, 2.0), "noise": 0.0}),
    ),
    "daq": (
        Trace("ai0", "V", "sine", {"amp": 2.0, "cycles": 5, "offset": 2.5, "noise": 0.05}),
        Trace("ai1", "V", "drift", {"base": 1.2, "amp": 0.15, "noise": 0.01}),
    ),
    "flowcontroller": (
        Trace("mass_flow", "sccm", "settle", {"set": 20.0, "dip": 0.4}),
        Trace("setpoint", "sccm", "steps", {"levels": (0.0, 20.0, 20.0, 20.0), "noise": 0.0}),
    ),
    "temperature": (
        Trace("temperature", "°C", "settle", {"set": 85.0, "start": 1.0, "tau": 9.0, "ring": 0.03, "base": 22.0}),
        Trace("heater_power", "%", "steps", {"levels": (0.0, 100.0, 38.0, 31.0)}),
    ),
    "pressure": (Trace("pressure", "mbar", "decay", {"start": 1000.0, "end": 4.0, "tau": 9.0}),),
    "vna": (Trace("s21_magnitude", "dB", "drift", {"base": -3.2, "amp": 0.15, "noise": 0.02}),),
    "spectrum": (Trace("peak_power", "dBm", "drift", {"base": -21.0, "amp": 0.5, "noise": 0.08}),),
    "rf": (Trace("output_power", "dBm", "steps", {"levels": (-30.0, -20.0, -10.0, 0.0), "noise": 0.01}),),
    "laser": (
        Trace("power", "mW", "settle", {"set": 10.0, "start": 2.0, "tau": 3.0, "ring": 0.02, "dip": 0.0}),
        Trace("temperature", "°C", "drift", {"base": 25.0, "amp": 0.03, "noise": 0.006}),
    ),
    "lockin": (
        Trace("x", "V", "drift", {"base": 0.42, "amp": 0.01, "noise": 0.002}),
        Trace("y", "V", "drift", {"base": 0.05, "amp": 0.008, "noise": 0.002}),
    ),
    "motion": (Trace("position", "mm", "scurve", {"start": 0.0, "end": 25.0}),),
    "motorcontroller": (Trace("speed", "rpm", "settle", {"set": 1500.0, "dip": 0.05}),),
    "other": (Trace("reading", "", "drift", {"base": 1.0, "amp": 0.05, "noise": 0.01}),),
}

# a pymeasure property that names a physical quantity: (tokens in the property's name, unit, kind, params)
QUANTITIES: tuple[tuple[tuple[str, ...], str, str, dict[str, Any]], ...] = (
    (("temperature", "celsius"), "°C", "settle", {"set": 60.0, "start": 1.0, "tau": 8.0, "ring": 0.03, "base": 22.0}),
    (("voltage",), "V", "settle", {"set": 5.0, "dip": 0.06}),
    (("current",), "A", "steps", {"levels": (0.02, 0.5, 1.0, 0.25)}),
    (("power",), "W", "settle", {"set": 10.0, "dip": 0.1}),
    (("pressure",), "mbar", "decay", {"start": 1000.0, "end": 4.0, "tau": 9.0}),
    (("field",), "T", "settle", {"set": 1.0, "start": 1.0, "tau": 6.0, "ring": 0.0, "dip": 0.0}),
    (("frequency",), "Hz", "steps", {"levels": (1000.0, 2000.0, 5000.0, 2000.0), "noise": 0.0}),
    (("capacitance",), "pF", "drift", {"base": 100.0, "amp": 0.2, "noise": 0.05}),
    (("impedance", "resistance"), "Ω", "drift", {"base": 50.0, "amp": 0.3, "noise": 0.05}),
    (("wavelength",), "nm", "drift", {"base": 1550.0, "amp": 0.02, "noise": 0.004}),
)


def traces_for(record: InstrumentRecord) -> tuple[Trace, ...]:
    """The channels to draw for ``record``: its category's, with a pymeasure instrument's own property first."""
    traces = SPECS.get(record.category, SPECS["other"])
    prop = str(record.extra.get("read_example") or "")
    if record.driver_type == "pymeasure" and prop:
        for tokens, unit, kind, params in QUANTITIES:
            if any(t in prop.lower() for t in tokens):
                lead = Trace(prop.replace("ch_", "ch"), unit, kind, params)
                return (lead, *(t for t in traces if t.unit != unit and t.suffix != lead.suffix))[:2]
    return traces


def _rng(record: InstrumentRecord, index: int) -> random.Random:
    return random.Random(f"{record.driver_type}/{record.id}/{index}")


def _smooth(values: list[float], width: int) -> list[float]:
    """A moving average, so a staircase slews as a real setpoint change does."""
    half = max(1, width // 2)
    out = []
    for i in range(len(values)):
        window = values[max(0, i - half) : i + half + 1]
        out.append(sum(window) / len(window))
    return out


def series(trace: Trace, rng: random.Random) -> list[float]:
    """The trace's values at ``POINTS`` evenly spaced times over ``SECONDS``."""
    p = trace.params
    ts = [SECONDS * i / (POINTS - 1) for i in range(POINTS)]
    if trace.kind == "settle":
        base, target = p.get("base", 0.0), p["set"]
        start, tau, ring = p.get("start", 3.0), p.get("tau", 1.2), p.get("ring", 0.04)
        dip, dip_at = p.get("dip", 0.0), 33.0
        noise = abs(target - base) * p.get("noise", 0.004)
        out = []
        for t in ts:
            x = t - start
            y = (
                base
                if x < 0
                else base
                + (target - base)
                * (1 - math.exp(-x / tau) + ring * math.exp(-x / (1.6 * tau)) * math.sin(2 * math.pi * x / (3.2 * tau)))
            )
            if dip and t >= dip_at:
                y -= target * dip * math.exp(-(t - dip_at) / 2.0)
            out.append(y + rng.gauss(0, noise))
        return out
    if trace.kind == "steps":
        levels = p["levels"]
        noise = p.get("noise", 0.01) * (max(levels) - min(levels) or 1)
        raw = [levels[min(len(levels) - 1, int(max(0.0, t - 5) / ((SECONDS - 5) / len(levels))))] for t in ts]
        return [v + rng.gauss(0, noise) for v in _smooth(raw, 4)]
    if trace.kind == "sine":
        amp, cycles, offset, noise = p["amp"], p["cycles"], p.get("offset", 0.0), p.get("noise", 0.02)
        return [offset + amp * math.sin(2 * math.pi * cycles * t / SECONDS) + rng.gauss(0, noise * amp) for t in ts]
    if trace.kind == "decay":
        return [p["end"] + (p["start"] - p["end"]) * math.exp(-t / p["tau"]) * (1 + rng.gauss(0, 0.004)) for t in ts]
    if trace.kind == "scurve":
        out = []
        for t in ts:
            x = min(1.0, max(0.0, (t - 8) / 22))
            out.append(p["start"] + (p["end"] - p["start"]) * (3 * x * x - 2 * x**3) + rng.gauss(0, 0.01))
        return out
    wander = rng.uniform(0, 2 * math.pi)  # drift: a slow wobble around a base, with measurement noise
    return [
        p["base"] + p["amp"] * math.sin(2 * math.pi * t / (SECONDS * 1.4) + wander) + rng.gauss(0, p["noise"])
        for t in ts
    ]


def ticks(low: float, high: float, count: int = 3) -> list[float]:
    """Round tick values spanning ``low`` to ``high``."""
    span = (high - low) or 1.0
    raw = span / count
    magnitude = 10 ** math.floor(math.log10(raw))
    step = next(m * magnitude for m in (1, 2, 2.5, 5, 10) if m * magnitude >= raw)
    value, out = math.ceil(low / step) * step, []
    while value <= high + 1e-9:
        out.append(round(value, 10))
        value += step
    return out


def _fmt(value: float) -> str:
    text = f"{value:.4g}"
    return text[:-2] if text.endswith(".0") else text


def _clock(seconds: float) -> str:
    return f"12:00:{int(seconds):02d}"


def workbook_svg(record: InstrumentRecord, instrument_name: str, title: str) -> str:
    """The mock as an SVG string: a browser frame, the workbook's channel list, and one plot for each channel."""
    e = html.escape
    traces = traces_for(record)
    pane = {1: 170, 2: 128}.get(len(traces), 104)  # a plot's height
    height = CHROME + APPBAR + pane * len(traces) + AXIS
    px0, px1 = SIDE + LEFT, WIDTH - 14  # the plot area's left and right edges
    heading = title if len(title) <= 22 else title[:21] + "…"
    heading += " readings"
    tab_x = max(SIDE + 10, 56 + round(len(heading) * 9.2) + 24)  # clear of the title, which is bold at 15.5px
    top = CHROME + APPBAR
    parts = [
        f'<svg class="nbm" viewBox="0 0 {WIDTH} {height}" role="img" xmlns="http://www.w3.org/2000/svg" '
        f'aria-label="{e(f"Illustrative mock of a Nominal workbook plotting {title} data")}">',
        f"<title>{e(f'Illustrative mock of a Nominal workbook plotting {title} data')}</title>",
        f'<rect class="win" x=".5" y=".5" width="{WIDTH - 1}" height="{height - 1}" rx="12"/>',
        f'<path class="bar" d="M.5 {CHROME}V12.5a12 12 0 0 1 12-12h{WIDTH - 25}a12 12 0 0 1 12 12V{CHROME}z"/>',
        '<g class="dots"><circle cx="24" cy="22" r="5"/><circle cx="43" cy="22" r="5"/><circle cx="62" cy="22" r="5"/></g>',
        f'<rect class="pill" x="{WIDTH / 2 - 130}" y="10" width="260" height="24" rx="7"/>',
        f'<text class="txt dim" x="{WIDTH / 2}" y="27" text-anchor="middle" font-size="14">app.gov.nominal.io</text>',
        f'<line class="rule" x1="0" y1="{CHROME}" x2="{WIDTH}" y2="{CHROME}"/>',
        f'<path class="mark" transform="translate(20 {CHROME + 14}) scale(.8)" d="M0 10h8M20 10h8M14 0c0 6 4 10 10 10-6 0-10 4-10 10 0-6-4-10-10-10 6 0 10-4 10-10z"/>',
        f'<text class="txt strong" x="56" y="{CHROME + 30}" font-size="15.5" font-weight="600">{e(heading)}</text>',
        f'<rect class="tab on" x="{tab_x}" y="{CHROME + 8}" width="104" height="32" rx="6"/>',
        f'<text class="txt" x="{tab_x + 52}" y="{CHROME + 29}" font-size="13.5" text-anchor="middle">Primary tab</text>',
        f'<line class="rule" x1="0" y1="{top}" x2="{WIDTH}" y2="{top}"/>',
        f'<line class="rule" x1="{SIDE}" y1="{top}" x2="{SIDE}" y2="{height}"/>',
        f'<text class="txt dim mono" x="16" y="{top + 24}" font-size="12.5" letter-spacing="1">CHANNELS</text>',
    ]
    for i, trace in enumerate(traces):
        color = COLORS[i % len(COLORS)]
        name = f"{instrument_name}.{trace.suffix}"
        name = name if len(name) <= 24 else name[:23] + "…"
        y = top + 50 + i * 54
        parts += [
            f'<rect x="16" y="{y - 10}" width="10" height="10" rx="2" fill="{color}"/>',
            f'<text class="txt mono" x="34" y="{y}" font-size="13.5">{e(name)}</text>',
            f'<text class="txt dim" x="34" y="{y + 18}" font-size="12.5">bench</text>',
        ]
    for i, trace in enumerate(traces):
        color = COLORS[i % len(COLORS)]
        values = series(trace, _rng(record, i))
        low, high = min(values), max(values)
        pad = (high - low or 1.0) * 0.12
        low, high = low - pad, high + pad
        y0, y1 = top + i * pane + 16, top + (i + 1) * pane - 16
        def scale(v: float, low: float = low, high: float = high, y0: int = y0, y1: int = y1) -> float:
            return y1 - (v - low) / (high - low) * (y1 - y0)

        axis = ticks(low, high)
        parts.append(
            f'<line class="rule" x1="{SIDE}" y1="{top + (i + 1) * pane}" x2="{WIDTH}" y2="{top + (i + 1) * pane}"/>'
        )
        for tick in axis:
            ty = scale(tick)
            parts += [
                f'<line class="grid" x1="{px0}" y1="{ty:.1f}" x2="{px1}" y2="{ty:.1f}"/>',
                f'<text class="txt dim mono" x="{px0 - 8}" y="{ty + 4:.1f}" font-size="12.5" text-anchor="end">{_fmt(tick)}</text>',
            ]
        label = f"{trace.suffix.split('.')[-1]}" + (f" ({trace.unit})" if trace.unit else "")
        parts.append(
            f'<text class="txt" x="{SIDE + 16}" y="{(y0 + y1) / 2:.0f}" font-size="13" fill="{color}" '
            f'text-anchor="middle" transform="rotate(-90 {SIDE + 16} {(y0 + y1) / 2:.0f})" style="fill:{color}">{e(label)}</text>'
        )
        points = " ".join(f"{px0 + (px1 - px0) * k / (POINTS - 1):.1f},{scale(v):.1f}" for k, v in enumerate(values))
        parts.append(
            f'<polyline points="{points}" fill="none" stroke="{color}" stroke-width="1.8" '
            'stroke-linejoin="round" stroke-linecap="round"/>'
        )
    axis_y = top + len(traces) * pane
    for second in range(0, SECONDS + 1, 10):
        x = px0 + (px1 - px0) * second / SECONDS
        parts += [
            f'<line class="grid v" x1="{x:.1f}" y1="{top}" x2="{x:.1f}" y2="{axis_y}"/>',
            f'<text class="txt dim mono" x="{x:.1f}" y="{axis_y + 20}" font-size="12.5" '
            f'text-anchor="{"end" if second == SECONDS else "middle"}">{_clock(second)}</text>',
        ]
    parts.append(
        f'<text class="txt dim mono" x="{px0}" y="{axis_y + 36}" font-size="12" text-anchor="middle">2026-01-01</text>'
    )
    parts.append("</svg>")
    return "".join(parts)
