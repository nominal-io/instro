"""Make an instro instrument an OpenHTF plug without writing a plug class."""

from __future__ import annotations

from typing import Any, TypeVar

from openhtf.plugs import BasePlug

from instro.lib.publishers import SharedPublisher

T = TypeVar("T")


class _PlugMixin(BasePlug):
    """Closes the instrument when OpenHTF tears the plug down."""

    def tearDown(self) -> None:
        """Close the instrument."""
        self.close()  # type: ignore[attr-defined]


def as_plug(cls: type[T], /, *args: Any, **kwargs: Any) -> type[T]:
    """Return an OpenHTF plug class for an instro instrument class.

    Pass the instrument class and its arguments, as you would to the class itself. OpenHTF creates
    the instrument at the start of each ``test.execute``, opens it, and closes it when the test
    ends. The phase receives a real instance of ``cls``, so ``isinstance`` checks and type hints
    work.

    Any `SharedPublisher` in ``publishers`` is cloned for each run. Pass the shared publisher itself
    and close it yourself after the last ``test.execute``. A plain publisher is reused as is, so it
    must still work after the instrument closes it.

    Example::

        shared = SharedPublisher(FilePublisher(format="jsonl"))
        psu = as_plug(InstroPSU, name="psu", driver=VirtualPSU(), num_channels=1, publishers=[shared])


        @htf.plug(psu=psu)
        def power_up(test, psu):
            psu.set_voltage(5.0, channel=1)

    The arguments are reused on every run, so an object you pass in, such as a driver, is shared by
    all runs. This also holds for ``PymeasureInstrument``: pass ``close_device=False``, and the
    pymeasure instrument stays connected between runs.

    Args:
        cls: The instrument class, such as ``InstroPSU`` or ``PymeasureInstrument``.
        *args: Positional arguments for ``cls``.
        **kwargs: Keyword arguments for ``cls``.

    Returns:
        type[T]: A subclass of ``cls`` that is also an OpenHTF plug, for ``@htf.plug(name=...)``.
    """

    def __init__(self: Any) -> None:
        kw = dict(kwargs)
        if "publishers" in kw:
            kw["publishers"] = [p.clone() if isinstance(p, SharedPublisher) else p for p in kw["publishers"]]
        cls.__init__(self, *args, **kw)
        try:
            self.open()
        except BaseException:
            self.close()
            raise

    return type(f"{cls.__name__}Plug", (_PlugMixin, cls), {"__init__": __init__})  # type: ignore[return-value]
