---
myst:
  html_meta:
    description: "Optionally send OpenHTF sequence results and instrument data to Nominal with NominalCorePublisher"
---

# Send sequence results to Nominal (optional)

{.lead}
Add a {py:class}`~instro.lib.publishers.nominal_core.NominalCorePublisher` to the publisher list of your [OpenHTF sequence](sequencer.md) to upload its results to a Nominal dataset. It needs a Nominal account and a dataset.

## Add the publisher

Wrap the Nominal publisher in a [`SharedPublisher`](publishers.md#sharedpublisher), as you do for the file publisher in the [sequence guide](sequencer.md). Pass both shared publishers to each instrument and to `PublisherOutput`. The file publisher `shared` below is the one from that guide.

```python
from instro.lib import NominalCorePublisher, SharedPublisher

nominal = SharedPublisher(NominalCorePublisher("<dataset rid>"))

psu = as_plug(InstroPSU, name="psu", driver=VirtualPSU(num_channels=1), num_channels=1, publishers=[shared, nominal])

test.add_output_callbacks(PublisherOutput([shared, nominal]))
test.execute(test_start=lambda: "SN-0001")
shared.close()
nominal.close()
```

## Authenticate

`NominalCorePublisher` reads the `default` Nominal profile from disk. Pass `profile="<name>"` to use another one, or `api_key=` to authenticate with a key. See {py:class}`~instro.lib.publishers.nominal_core.NominalCorePublisher` for the constructor.

## What shows up

The dataset holds the same channels as the capture file in the [sequencer guide](sequencer.md#what-the-capture-file-contains), one channel per measurement name.
