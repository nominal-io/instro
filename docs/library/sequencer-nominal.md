---
myst:
  html_meta:
    description: "Optionally send OpenHTF sequence results and instrument data to Nominal with NominalCorePublisher"
---

# Send sequence results to Nominal (optional)

{.lead}
Add a {py:class}`~instro.lib.publishers.nominal_core.NominalCorePublisher` to the publisher list of your [OpenHTF sequence](sequencer.md) to upload its results to a Nominal dataset. It needs a Nominal account and a dataset.

## Add the publisher

Wrap the publishers you want in the [`SharedPublisher`](publishers.md#sharedpublisher) of your sequence. Use a `CompositeSharedPublisher`-style list only if you need several destinations: give `SharedPublisher` one publisher each, and pass every one to `PublisherOutput` and, as clones, to the instruments.

```python
from instro.lib import NominalCorePublisher, SharedPublisher

nominal = SharedPublisher(NominalCorePublisher("<dataset rid>"))

# in Bench.build(): publishers=[shared.clone(), nominal.clone()]
test.add_output_callbacks(PublisherOutput([shared, nominal]))
test.execute(test_start=lambda: "SN-0001")
shared.close()
nominal.close()
```

## Authenticate

`NominalCorePublisher` reads the `default` Nominal profile from disk. Pass `profile="<name>"` to use another one, or `api_key=` to authenticate with a key. See [Publishers](publishers.md#nominalcorepublisher) for the constructor.

## What shows up

The dataset holds the same channels as the capture file in the [sequencer guide](sequencer.md#what-the-capture-file-contains), one channel per measurement name.
