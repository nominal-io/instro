"""The small mark before each type tile's name on the Instruments home page, as inline SVG.

Each mark is drawn on a 24x24 grid in ``currentColor``, so it follows the tile's text color in light and dark mode.
Where electronics has a usual symbol for the instrument, the mark uses it: a Smith chart for network analyzers, a
resistor for electronic loads, a circled M for motors.
"""

from __future__ import annotations

# The shapes inside each mark. Strokes inherit the <svg>'s; a filled shape sets fill and stroke itself.
DOT = 'fill="currentColor" stroke="none"'
SHAPES = {
    # A sampled signal: samples on stems from the axis.
    "daq": (
        '<path d="M2.5 12h19M5 12V6M10 12V3.5M15 12v6M20 12v8.5"/>'
        f'<circle cx="5" cy="6" r="1.6" {DOT}/><circle cx="10" cy="3.5" r="1.6" {DOT}/>'
        f'<circle cx="15" cy="18" r="1.6" {DOT}/><circle cx="20" cy="20.5" r="1.6" {DOT}/>'
    ),
    # A resistor.
    "eload": '<path d="M2 12h2.5l1.5-6 3 12 3-12 3 12 3-12 1.5 6H22"/>',
    # A control valve on a pipe: a valve body, with its actuator on a stem.
    "flowcontroller": '<path d="M2 16h4M18 16h4M6 12v8l12-8v8zM12 16V9M7.5 9h9M7.5 9a4.5 4.5 0 0 1 9 0"/>',
    # Square, triangle, and sine.
    "awg": '<path d="M2 17V7h4v10l3.5-10L13 17c1.5 0 1.75-10 4.5-10S20.5 17 22 17"/>',
    "i2c": (
        '<text x="12" y="12" dy="0.35em" text-anchor="middle" font-size="14" font-weight="700" '
        f"{DOT}>I²C</text>"
    ),
    # A beam through a lens, to the spot where it lands.
    "laser": (
        '<path d="M2 12h15M9 5c2 3 2 11 0 14-2-3-2-11 0-14z"/>'
        '<path d="M18.5 7.5v9M14 12h8.5M15.3 8.8l6.4 6.4M15.3 15.2l6.4-6.4"/>'
    ),
    # An amplifier with a signal input and a reference input.
    "lockin": '<path d="M6 4v16l14-8zM2 8.5h4M2 15.5h4M20 12h2M8.5 12c.6-2.4 1.9-2.4 2.5 0s1.9 2.4 2.5 0"/>',
    # Arrows in four directions.
    "motion": '<path d="M12 2.5v19M2.5 12h19M9.5 5 12 2.5 14.5 5M9.5 19l2.5 2.5 2.5-2.5M5 9.5 2.5 12 5 14.5M19 9.5l2.5 2.5-2.5 2.5"/>',
    # A motor.
    "motorcontroller": '<circle cx="12" cy="12" r="9.5"/><path d="M8 16V8l4 5 4-5v8"/>',
    # A handheld meter: display above a dial.
    "dmm": (
        '<rect x="5" y="2" width="14" height="20" rx="2.5"/><rect x="8" y="5" width="8" height="4.5" rx="0.5"/>'
        '<circle cx="12" cy="15.5" r="3.5"/><path d="M12 15.5l2-2.5"/>'
    ),
    # A Smith chart.
    "vna": (
        '<circle cx="12" cy="12" r="9.5"/>'
        '<path stroke-width="1.1" d="M2.5 12h19M21.5 12A9.5 9.5 0 0 1 12 2.5M21.5 12A9.5 9.5 0 0 0 12 21.5"/>'
        '<circle stroke-width="1.1" cx="16.75" cy="12" r="4.75"/>'
    ),
    # A screen with a trace.
    "scope": '<rect x="2.5" y="4" width="19" height="16" rx="2"/><path d="M5 12q1.75-7 3.5 0t3.5 0 3.5 0 3.5 0"/>',
    # Lightning.
    "psu": '<path d="M13 2 5 13.5h6.5L10 22l9-12.5h-6.5z"/>',
    # A pressure gauge on its fitting.
    "pressure": (
        '<circle cx="12" cy="11" r="8"/><path d="M12 19v3M8.1 14.9l-1 1M8.1 7.1l-1-1M12 5.5V4M15.9 7.1l1-1'
        'M15.9 14.9l1 1M12 11l4.3-2.5"/>'
        f'<circle cx="12" cy="11" r="1.2" {DOT}/>'
    ),
    # A broadcast antenna.
    "rf": (
        f'<circle cx="12" cy="9" r="1.5" {DOT}/><path d="M12 10.5V21M9 21h6"/>'
        '<path d="M8.5 5.5a5 5 0 0 0 0 7M15.5 5.5a5 5 0 0 1 0 7M5.6 2.8a9 9 0 0 0 0 12.4M18.4 2.8a9 9 0 0 1 0 12.4"/>'
    ),
    # A radio.
    "sdr": (
        '<rect x="3" y="10" width="18" height="11" rx="2"/><path d="M7 10l10-7M7 14h4M7 17h4"/>'
        '<circle cx="16" cy="15.5" r="2.5"/>'
    ),
    # A trace with a peak, on axes.
    "spectrum": '<path d="M3 3v18h18M5 17.5l1.5-1 1.5 1 1.5-1.5 1.2-10 1.2 10 1.5 1 1.5-1 1.2-3.5 1.2 3.5 1.5-.5"/>',
    # A thermometer and its scale.
    "temperature": (
        '<path d="M14 14.2V5a2 2 0 0 0-4 0v9.2a4 4 0 1 0 4 0zM12 9v8M16.5 6h2M16.5 9h2M16.5 12h2"/>'
        f'<circle cx="12" cy="17.7" r="1.8" {DOT}/>'
    ),
    # A front panel with a display and two knobs.
    "other": (
        '<rect x="2.5" y="5" width="19" height="14" rx="2"/><rect x="5" y="8" width="8" height="8" rx="0.5"/>'
        '<circle cx="17" cy="9.5" r="1.5"/><circle cx="17" cy="14.5" r="1.5"/>'
    ),
}


def type_icon(category: str) -> str:
    """The mark for a category, or the generic instrument's for a category without one."""
    return (
        '<svg class="idb-type-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" '
        'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false">'
        f"{SHAPES.get(category, SHAPES['other'])}</svg>"
    )
