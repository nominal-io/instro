"""Watch a variable's initial sample and subsequent notifications. Stop with Ctrl-C.

From the repository root, supply the endpoint and browse path of a running server:
    uv run python examples/opcua/subscribe_values.py ENDPOINT PATH
"""

import argparse

from instro.opcua import OpcUaClient


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("endpoint", help="OPC UA endpoint URL")
    parser.add_argument("path", help="Absolute browse path to a variable")
    parser.add_argument("--once", action="store_true", help="Exit after the initial notification")
    args = parser.parse_args()

    with OpcUaClient.connect(args.endpoint, session_retry_limit=0) as client:
        with client.subscribe([args.path], publishing_interval_ms=250) as subscription:
            for _, sample in subscription:
                print(f"{args.path} [{sample.status.name()}] {sample.value}", flush=True)
                if args.once:
                    break


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
