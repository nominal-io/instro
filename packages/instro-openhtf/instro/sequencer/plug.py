"""OpenHTF plug that owns instro instruments."""

from __future__ import annotations

import contextlib
from collections.abc import Iterator, Mapping
from typing import Any

from openhtf.plugs import BasePlug


class InstroPlug(BasePlug):
    """OpenHTF plug that opens instro instruments when a test starts and closes them when it ends.

    Subclass it and implement `build`. OpenHTF creates the plug at the start of ``test.execute``,
    which calls `build` and opens each instrument it returns. OpenHTF calls `tearDown` when the test
    ends, which closes every instrument, even if one of them fails to close. For a single instrument,
    use `as_plug` instead, which needs no plug class.

    Instruments close their publishers on close, so give each instrument its own handle to a shared
    publisher (`SharedPublisher.clone`) rather than the same publisher object. The publisher the
    test's `PublisherOutput` writes to must stay open after teardown, because OpenHTF runs output
    callbacks after the plugs are torn down. Keep the root `SharedPublisher` and close it yourself
    after ``test.execute`` returns.

    Example::

        from openhtf.plugs import plug
        from instro import InstroDMM, InstroPSU
        from instro.dmm.drivers import VirtualDMM
        from instro.lib import FilePublisher, SharedPublisher
        from instro.psu.drivers import VirtualPSU
        from instro.sequencer import InstroPlug, PublisherOutput

        publisher = SharedPublisher(FilePublisher(format="jsonl"))


        class Bench(InstroPlug):
            def build(self):
                return {
                    "psu": InstroPSU(name="psu", driver=VirtualPSU(), num_channels=1, publishers=[publisher.clone()]),
                    "dmm": InstroDMM(name="dmm", driver=VirtualDMM(), publishers=[publisher.clone()]),
                }


        @plug(bench=Bench)
        def power_up(test, bench):
            bench.psu.set_voltage(5.0, channel=1)  # also bench["psu"]


        test = htf.Test(power_up)
        test.add_output_callbacks(PublisherOutput([publisher]))
        test.execute(test_start=lambda: "SN123")
        publisher.close()
    """

    def __init__(self) -> None:
        """Build the instruments and open them, closing any already opened if one fails."""
        self._stack = contextlib.ExitStack()
        self._instruments: dict[str, Any] = {}
        built = self.build()
        try:
            for name in built:
                if name.startswith("_") or hasattr(type(self), name) or hasattr(self, name):
                    raise ValueError(f"Instrument name {name!r} is reserved or already an attribute of the plug")
            for name, instrument in built.items():
                self._stack.enter_context(instrument)
                self._instruments[name] = instrument
                setattr(self, name, instrument)
        except BaseException:
            # Close the instruments that never opened, including the one whose open() failed: they may
            # hold workers started at construction. Then close the ones that opened.
            opened = list(self._instruments.values())
            for instrument in reversed(list(built.values())):
                if not any(instrument is o for o in opened):
                    _close_quietly(instrument)
            with contextlib.suppress(Exception):
                self._stack.close()
            raise

    def build(self) -> dict[str, Any]:
        """Create the instruments for this test.

        Returns:
            dict[str, Any]: Instruments by name, such as ``InstroPSU`` or ``InstroDMM`` objects. Each must
            work as a context manager. The name becomes an attribute on the plug and a key for ``plug[name]``.
        """
        raise NotImplementedError

    @property
    def instruments(self) -> Mapping[str, Any]:
        """The open instruments by name."""
        return self._instruments

    def __getitem__(self, name: str) -> Any:
        """Return the instrument called ``name``."""
        return self._instruments[name]

    def __iter__(self) -> Iterator[str]:
        """Iterate over instrument names."""
        return iter(self._instruments)

    def tearDown(self) -> None:
        """Close every instrument in reverse order of opening. Raises the last close error, if any."""
        self._stack.close()


def _close_quietly(instrument: Any) -> None:
    """Close ``instrument`` if it has a ``close`` method, ignoring errors from the close itself."""
    close = getattr(instrument, "close", None)
    if callable(close):
        with contextlib.suppress(Exception):
            close()
