"""Run OpenHTF test sequences on instro instruments and publish the results through instro publishers.

`InstroPlug` opens instro instruments for the length of an OpenHTF test. `PublisherOutput` is an OpenHTF
output callback that sends the finished test record to any instro publisher.
"""

from instro.sequencer.instrument_plug import as_plug
from instro.sequencer.output import PublisherOutput
from instro.sequencer.plug import InstroPlug

__all__ = ["InstroPlug", "PublisherOutput", "as_plug"]
