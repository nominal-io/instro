"""OpenHTF output callback that publishes a test record through instro publishers."""

from __future__ import annotations

import logging
import time
from collections.abc import Sequence
from typing import Any

from openhtf.core.test_record import TestRecord

from instro.lib.publishers.publisher import Publisher
from instro.lib.types import Measurement

logger = logging.getLogger(__name__)

_NS_PER_MS = 1_000_000


class PublisherOutput:
    """OpenHTF output callback that publishes a finished test record as instro measurements.

    Per test record, it publishes:

    * one `Measurement` per scalar OpenHTF measurement, on channel ``<test_name>.<measurement_name>``.
      Numbers and booleans publish as ``float`` (booleans as 1.0 and 0.0), strings as ``str``.
      The timestamp is the time the measurement was set, falling back to the phase end time.
    * one string measurement per phase, on ``<test_name>.<phase_name>.outcome``, holding ``PASS``, ``FAIL``,
      ``SKIP`` or ``ERROR``.
    * one string measurement for the whole test, on ``<test_name>.outcome``.

    Every record carries these tags: ``dut_id``, ``station_id``, ``test_name`` and ``outcome``, which is
    the outcome of the whole test. Measurement records also carry ``phase``, ``phase_outcome``,
    ``measurement_outcome`` (``PASS``, ``FAIL``, ...), ``units`` (the unit suffix, such as ``V``) and
    ``validators`` when OpenHTF has them. Phase records carry ``phase`` and ``phase_outcome``.

    Measurements that were never set, are ``None``, are dimensioned, or are not a number or string are
    skipped, with a debug log message. The test name is the OpenHTF ``test_name`` metadata, or ``test``
    if there is none.

    The output does not close its publishers. Pass publishers that the instruments' own handles do not
    close, and close them yourself after ``test.execute`` returns (see `InstroPlug`).
    """

    def __init__(self, publishers: Sequence[Publisher]) -> None:
        """Create the callback.

        Args:
            publishers (Sequence[Publisher]): Publishers that receive every record. Any object with
                ``publish(data, **kwargs)`` and ``close()`` works.

        Example::

            test.add_output_callbacks(PublisherOutput([FilePublisher(format="jsonl")]))
        """
        self.publishers = list(publishers)

    def __call__(self, test_record: TestRecord) -> None:
        """Publish ``test_record``. OpenHTF calls this when the test finishes.

        Args:
            test_record (TestRecord): The finished OpenHTF test record.
        """
        test_name = str(test_record.metadata.get("test_name") or "test")
        base_tags = {
            "dut_id": str(test_record.dut_id),
            "station_id": str(test_record.station_id),
            "test_name": test_name,
            "outcome": _name(test_record.outcome),
        }
        now_ns = time.time_ns()
        end_ns = _ns(test_record.end_time_millis, now_ns)

        for phase in test_record.phases:
            phase_end_ns = _ns(phase.end_time_millis, end_ns)
            phase_tags = {**base_tags, "phase": phase.name, "phase_outcome": _name(phase.outcome)}
            for name, meas in (phase.measurements or {}).items():
                value = _scalar(meas)
                if value is None:
                    logger.debug("Skipping measurement %r in phase %r: no scalar value", name, phase.name)
                    continue
                tags = {**phase_tags, "measurement_outcome": _name(meas.outcome)}
                if meas.units is not None:
                    tags["units"] = str(meas.units.suffix or meas.units.code)
                if meas.validators:
                    tags["validators"] = ", ".join(str(v) for v in meas.validators)
                self._publish(f"{test_name}.{name}", value, _ns(meas.set_time_millis, phase_end_ns), tags)
            self._publish(f"{test_name}.{phase.name}.outcome", _name(phase.outcome), phase_end_ns, phase_tags)

        self._publish(f"{test_name}.outcome", base_tags["outcome"], end_ns, base_tags)

    def _publish(self, channel: str, value: float | str, timestamp_ns: int, tags: dict[str, str]) -> None:
        data: list[float] | list[str]
        if isinstance(value, str):
            data = [value]
        else:
            data = [value]
        record = Measurement(channel_data={channel: data}, timestamps=[timestamp_ns], tags=dict(tags))
        for publisher in self.publishers:
            publisher.publish(record)


def _name(outcome: Any) -> str:
    return "UNKNOWN" if outcome is None else str(outcome.name)


def _ns(millis: int | None, default_ns: int) -> int:
    return int(millis) * _NS_PER_MS if millis else default_ns


def _scalar(meas: Any) -> float | str | None:
    if meas.dimensions is not None or not meas.measured_value.is_value_set:
        return None
    value = meas.measured_value.value
    if isinstance(value, str):
        return value
    if isinstance(value, (bool, int, float)):
        return float(value)
    return None
