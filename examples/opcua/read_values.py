"""Read a batch of OPC UA values, checking each sample's quality.

Run from the repository root:
    uv run python examples/opcua/read_values.py ENDPOINT /Objects/2:Rig/2:Temperature /Objects/2:Rig/2:Boolean
"""

import argparse

from instro.opcua import OpcUaClient


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("endpoint", help="OPC UA endpoint URL")
    parser.add_argument("paths", nargs="+", help="Absolute browse paths to variables")
    args = parser.parse_args()

    with OpcUaClient.connect(args.endpoint, session_retry_limit=0) as client:
        samples = client.read_nodes(args.paths)
        for path, sample in zip(args.paths, samples, strict=True):
            if sample.status.is_good:
                print(f"{path} = {sample.value}")
            else:
                print(f"{path} skipped ({sample.status.name()})")


if __name__ == "__main__":
    main()
