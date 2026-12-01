"""Serve the repository's OPC UA test rig until interrupted.

From the repository root, run:
    uv run python -m examples.opcua.local_server

Copy the printed endpoint into the read or subscription example.
"""

import asyncio

from tests.opcua.server import start_server


async def main() -> None:
    server = await start_server()
    try:
        assert server.bserver is not None
        print(f"opc.tcp://127.0.0.1:{server.bserver.port}/instro-tests/", flush=True)
        await asyncio.Event().wait()
    finally:
        await server.stop()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
