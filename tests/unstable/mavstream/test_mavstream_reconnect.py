"""Reconnect tests for InstroMavStream over loopback UDP and TCP sockets; no hardware needed."""

from __future__ import annotations

import socket
import threading
import time
from typing import Any

import pytest
from pymavlink.dialects.v20 import ardupilotmega as mavlink

from instro.daq import InstroDAQ
from instro.lib.publishers import Publisher
from instro.lib.types import Command, Measurement
from instro.unstable.mavstream import InstroMavStream
from tests.daq.test_daq_drivers import _make_mock_driver

_MAV = mavlink.MAVLink(None, srcSystem=1, srcComponent=1)
_ATTITUDE = _MAV.attitude_encode(1000, 0.1, 0.2, 0.3, 0, 0, 0).pack(_MAV)


class _Collector(Publisher):
    """Keeps every published Measurement."""

    def __init__(self) -> None:
        self.items: list[Measurement] = []

    def publish(self, data: Measurement | Command, **kwargs) -> None:
        if isinstance(data, Measurement):
            self.items.append(data)

    def close(self) -> None:
        pass

    def values(self, channel: str) -> list[float | str]:
        return [v for m in self.items for v in m.channel_data.get(channel, [])]


class _TcpPeer:
    """A TCP server that sends ATTITUDE messages to its newest client, like SITL or MAVProxy."""

    def __init__(self, port: int = 0) -> None:
        self.server = socket.socket()
        self.server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.server.bind(("127.0.0.1", port))
        self.server.listen(5)
        self.port = self.server.getsockname()[1]
        self.client: socket.socket | None = None
        self.sending = threading.Event()
        self.sending.set()
        threading.Thread(target=self._accept, daemon=True).start()
        threading.Thread(target=self._send, daemon=True).start()

    def _accept(self) -> None:
        while True:
            try:
                self.client, _ = self.server.accept()
            except OSError:
                return

    def _send(self) -> None:
        while self.server.fileno() != -1:
            client = self.client
            if client is not None and self.sending.is_set():
                try:
                    client.sendall(_ATTITUDE)
                except OSError:
                    pass
            time.sleep(0.02)

    def close(self) -> None:
        self.server.close()
        if self.client is not None:
            self.client.close()


def _free_port(kind: socket.SocketKind) -> int:
    with socket.socket(socket.AF_INET, kind) as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def _wait_for(condition, timeout: float = 5.0) -> None:
    end = time.monotonic() + timeout
    while not condition():
        assert time.monotonic() < end, "condition not met before timeout"
        time.sleep(0.02)


# Short timeout and retries so that each test runs in about a second
_FAST: dict[str, Any] = {"link_timeout_s": 0.3, "retry_min_s": 0.05, "retry_max_s": 0.2}


def test_tcp_reconnects_after_peer_closes():
    peer = _TcpPeer()
    collector = _Collector()
    mav = InstroMavStream("drone", address=f"tcp:127.0.0.1:{peer.port}", publishers=[collector], **_FAST)
    mav.start()
    try:
        _wait_for(lambda: collector.values("drone.link_up") == [1.0])

        # The peer closes the connection, as SITL or MAVProxy does when it restarts
        dropped = peer.client
        assert dropped is not None
        dropped.close()

        # Data resumes on a new connection
        _wait_for(lambda: peer.client is not dropped)
        count = len(collector.values("drone.ATTITUDE.roll"))
        _wait_for(lambda: len(collector.values("drone.ATTITUDE.roll")) > count)
    finally:
        mav.close()
        peer.close()


def test_start_with_tcp_link_down_connects_when_peer_appears():
    # Nothing listens on the port yet, so the first connect tries are refused
    port = _free_port(socket.SOCK_STREAM)
    collector = _Collector()
    mav = InstroMavStream("drone", address=f"tcp:127.0.0.1:{port}", publishers=[collector], **_FAST)

    mav.start()
    peer = None
    try:
        _wait_for(lambda: collector.values("drone.link_up") == [0.0])
        peer = _TcpPeer(port)

        _wait_for(lambda: collector.values("drone.link_up") == [0.0, 1.0])
        assert collector.values("drone.ATTITUDE.roll")
    finally:
        mav.close()
        if peer is not None:
            peer.close()


def test_silent_tcp_link_reconnects():
    peer = _TcpPeer()
    collector = _Collector()
    mav = InstroMavStream("drone", address=f"tcp:127.0.0.1:{peer.port}", publishers=[collector], **_FAST)
    mav.start()
    try:
        _wait_for(lambda: collector.values("drone.link_up") == [1.0])
        first_client = peer.client

        # The peer stops sending but keeps the socket open, as a dropped radio or Wi-Fi link does
        peer.sending.clear()
        _wait_for(lambda: collector.values("drone.link_up") == [1.0, 0.0])
        _wait_for(lambda: peer.client is not first_client)

        peer.sending.set()
        _wait_for(lambda: collector.values("drone.link_up") == [1.0, 0.0, 1.0])
    finally:
        mav.close()
        peer.close()


def test_udp_listener_resumes_when_sender_returns():
    port = _free_port(socket.SOCK_DGRAM)
    sender = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    collector = _Collector()
    mav = InstroMavStream("drone", address=f"udp:127.0.0.1:{port}", publishers=[collector], **_FAST)
    mav.start()
    try:
        _wait_for(lambda: mav._conn is not None)
        listener = mav._conn
        sender.sendto(_ATTITUDE, ("127.0.0.1", port))
        _wait_for(lambda: collector.values("drone.link_up") == [1.0])

        # The sender goes quiet past the link timeout
        _wait_for(lambda: collector.values("drone.link_up") == [1.0, 0.0])

        sender.sendto(_ATTITUDE, ("127.0.0.1", port))
        _wait_for(lambda: collector.values("drone.link_up") == [1.0, 0.0, 1.0])
        # The listener kept its socket, so no packet was lost to a rebind
        assert mav._conn is listener
    finally:
        mav.close()
        sender.close()


def test_blocked_connect_does_not_delay_daq(monkeypatch: pytest.MonkeyPatch):
    # A connect that blocks, like a TCP connect to a remote host with no route
    connecting = threading.Event()

    def blocked_connect(*args, **kwargs):
        connecting.set()
        time.sleep(1.0)
        raise ConnectionRefusedError()

    monkeypatch.setattr("instro.unstable.mavstream.mavstream.mavutil.mavlink_connection", blocked_connect)
    daq_collector = _Collector()
    driver = _make_mock_driver()
    driver._read_to_measurements.return_value = []  # type: ignore[attr-defined]
    daq = InstroDAQ("daq", driver=driver, publishers=[daq_collector])
    daq.open()
    daq.configure_voltage_input("ai0", alias="v0")
    daq.configure_ai_sw_sample_rate(sample_rate=50)
    mav = InstroMavStream("drone", address="tcp:192.0.2.1:5760", **_FAST)

    daq.start()
    mav.start()
    try:
        assert connecting.wait(timeout=2.0)
        start = len(daq_collector.values("daq.loop_time"))
        time.sleep(0.8)

        # The DAQ keeps looping while the MAVLink connect blocks. A DAQ that waited on it would
        # have no loops here, or one loop as long as the 1 s block. Slow CI runners stretch the
        # 20 ms loop, so the limits check for blocking, not for the exact rate.
        loop_times = daq_collector.values("daq.loop_time")[start:]
        assert len(loop_times) >= 5
        assert max(float(t) for t in loop_times) < 0.5
    finally:
        daq.close()
        mav.close()
