"""
tests/bgp_convergence_test.py
------------------------------
BGP NGPF back-to-back RestPy test instrumented with all 3 OTEL pillars.

Based on the OpenIxia bgpNgpf.py sample:
  - Connect to the API server
  - Assign two chassis ports (force ownership optional)
  - Configure two Topology Groups: IPv4/BGP + Network Groups
  - Start/verify protocols, create Traffic Item, collect Flow Statistics

What you will see in each backend after running this:

  Jaeger  (localhost:16686)
    └── Trace: bgp_ngpf_test
          ├── connect_session
          │     └── RestPy HTTP calls (auto-instrumented)
          ├── assign_ports
          ├── configure_topology
          ├── start_protocols
          ├── run_traffic
          ├── collect_stats
          └── cleanup

  Loki / Grafana (localhost:3000)
    └── All log lines tagged with trace_id + span_id

  Prometheus / Grafana (localhost:9090 / 3000)
    └── ixnetwork_test_runs_total
        ixnetwork_traffic_loss_percent
        ixnetwork_protocol_starts_total
        ixnetwork_bgp_sessions_up
        ixnetwork_phase_duration_seconds
"""

import os
import sys
import time
from typing import List, Optional

# Allow `python tests/bgp_convergence_test.py` from the repo root
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from opentelemetry.trace import StatusCode

from otel_setup import init_telemetry

# Initialise all three pillars — must be called before importing instruments
tracer, meter, log = init_telemetry("ixnetwork-restpy")

from ixnetwork_instruments import (
    active_sessions,
    bgp_sessions_up,
    phase_duration,
    protocol_starts_total,
    test_failures_total,
    test_runs_total,
    traffic_loss_percent,
)
from ixnetwork_restpy import SessionAssistant


# ---------------------------------------------------------------------------
# Connection / topology defaults — override via .env or environment
# ---------------------------------------------------------------------------
API_SERVER_IP = os.getenv("IXNETWORK_API_SERVER", "192.168.28.15")
IX_CHASSIS_IP = os.getenv("IXNETWORK_CHASSIS", "192.168.28.5")
USERNAME = os.getenv("IXNETWORK_USERNAME", "admin")
PASSWORD = os.getenv("IXNETWORK_PASSWORD", "admin")
FORCE_TAKE_PORT_OWNERSHIP = os.getenv("IXNETWORK_FORCE_OWNERSHIP", "true").lower() in (
    "1",
    "true",
    "yes",
)
DEBUG_MODE = os.getenv("IXNETWORK_DEBUG_MODE", "false").lower() in ("1", "true", "yes")
TRAFFIC_DURATION_SEC = float(os.getenv("IXNETWORK_TRAFFIC_DURATION", "10"))
LOSS_THRESHOLD = float(os.getenv("IXNETWORK_LOSS_THRESHOLD", "0.0"))

# portList: [[chassis, card, port], ...]
PORT_LIST = [
    [IX_CHASSIS_IP, int(os.getenv("IXNETWORK_PORT1_CARD", "1")), int(os.getenv("IXNETWORK_PORT1_PORT", "1"))],
    [IX_CHASSIS_IP, int(os.getenv("IXNETWORK_PORT2_CARD", "1")), int(os.getenv("IXNETWORK_PORT2_PORT", "2"))],
]


def _record_phase(phase: str, start: float, chassis: str) -> None:
    phase_duration.record(time.perf_counter() - start, {"phase": phase, "chassis": chassis})


def run_bgp_ngpf_test(
    api_server_ip: str = API_SERVER_IP,
    chassis_ip: str = IX_CHASSIS_IP,
    port_list: Optional[List] = None,
):
    """
    BGP NGPF back-2-back test — fully observable via traces, logs, and metrics.
    """
    port_list = port_list or PORT_LIST
    session = None
    ixnetwork = None

    with tracer.start_as_current_span("bgp_ngpf_test") as root:
        root.set_attribute("api_server", api_server_ip)
        root.set_attribute("chassis", chassis_ip)
        root.set_attribute("test.name", "bgp_ngpf")

        log.info(
            "Test started",
            extra={"api_server": api_server_ip, "chassis": chassis_ip},
        )
        test_runs_total.add(1, {"chassis": chassis_ip, "test": "bgp_ngpf"})

        try:
            # --------------------------------------------------------
            # Phase 1 — Connect
            # --------------------------------------------------------
            t0 = time.perf_counter()
            with tracer.start_as_current_span("connect_session") as span:
                span.set_attribute("api_server", api_server_ip)
                span.set_attribute("chassis", chassis_ip)
                log.info("Connecting to IxNetwork API server", extra={"api_server": api_server_ip})

                session = SessionAssistant(
                    IpAddress=api_server_ip,
                    RestPort=None,
                    UserName=USERNAME,
                    Password=PASSWORD,
                    SessionName=None,
                    SessionId=None,
                    ApiKey=None,
                    ClearConfig=True,
                    LogLevel="info",
                    LogFilename="restpy.log",
                )
                ixnetwork = session.Ixnetwork

                active_sessions.set(1, {"chassis": chassis_ip})
                log.info("Session established")
            _record_phase("connect_session", t0, chassis_ip)

            # --------------------------------------------------------
            # Phase 2 — Assign ports
            # --------------------------------------------------------
            t0 = time.perf_counter()
            with tracer.start_as_current_span("assign_ports") as span:
                span.set_attribute("force_ownership", FORCE_TAKE_PORT_OWNERSHIP)
                span.set_attribute("port_count", len(port_list))
                log.info(
                    "Assigning ports",
                    extra={"ports": str(port_list), "force_ownership": FORCE_TAKE_PORT_OWNERSHIP},
                )

                port_map = session.PortMapAssistant()
                vport = {}
                for index, port in enumerate(port_list):
                    port_name = f"Port_{index + 1}"
                    vport[port_name] = port_map.Map(
                        IpAddress=port[0],
                        CardId=port[1],
                        PortId=port[2],
                        Name=port_name,
                    )

                port_map.Connect(FORCE_TAKE_PORT_OWNERSHIP)
                log.info("Ports assigned")
            _record_phase("assign_ports", t0, chassis_ip)

            # --------------------------------------------------------
            # Phase 3 — Configure topology (BGP + Network Groups)
            # --------------------------------------------------------
            t0 = time.perf_counter()
            with tracer.start_as_current_span("configure_topology") as span:
                log.info("Creating Topology Group 1 (BGP)")

                topology1 = ixnetwork.Topology.add(Name="Topo1", Ports=vport["Port_1"])
                device_group1 = topology1.DeviceGroup.add(Name="DG1", Multiplier="3")
                ethernet1 = device_group1.Ethernet.add(Name="Eth1")
                ethernet1.Mac.Increment(
                    start_value="00:01:01:01:00:01",
                    step_value="00:00:00:00:00:01",
                )
                ethernet1.EnableVlans.Single(True)
                ethernet1.Vlan.find()[0].VlanId.Increment(start_value=103, step_value=0)

                ipv4_1 = ethernet1.Ipv4.add(Name="Ipv4")
                ipv4_1.Address.Increment(start_value="1.1.1.1", step_value="0.0.0.1")
                ipv4_1.GatewayIp.Increment(start_value="1.1.1.4", step_value="0.0.0.0")

                bgp1 = ipv4_1.BgpIpv4Peer.add(Name="Bgp1")
                bgp1.DutIp.Increment(start_value="1.1.1.4", step_value="0.0.0.1")
                bgp1.Type.Single("external")
                bgp1.LocalAs2Bytes.Increment(start_value=101, step_value=0)

                network_group1 = device_group1.NetworkGroup.add(Name="BGP-Routes1", Multiplier="100")
                ipv4_prefix_pool1 = network_group1.Ipv4PrefixPools.add(NumberOfAddresses="1")
                ipv4_prefix_pool1.NetworkAddress.Increment(
                    start_value="10.10.0.1",
                    step_value="0.0.0.1",
                )
                ipv4_prefix_pool1.PrefixLength.Single(32)

                log.info("Creating Topology Group 2 (BGP)")

                topology2 = ixnetwork.Topology.add(Name="Topo2", Ports=vport["Port_2"])
                device_group2 = topology2.DeviceGroup.add(Name="DG2", Multiplier="3")
                ethernet2 = device_group2.Ethernet.add(Name="Eth2")
                ethernet2.Mac.Increment(
                    start_value="00:01:01:02:00:01",
                    step_value="00:00:00:00:00:01",
                )
                ethernet2.EnableVlans.Single(True)
                ethernet2.Vlan.find()[0].VlanId.Increment(start_value=103, step_value=0)

                ipv4_2 = ethernet2.Ipv4.add(Name="Ipv4-2")
                ipv4_2.Address.Increment(start_value="1.1.1.4", step_value="0.0.0.1")
                ipv4_2.GatewayIp.Increment(start_value="1.1.1.1", step_value="0.0.0.0")

                bgp2 = ipv4_2.BgpIpv4Peer.add(Name="Bgp2")
                bgp2.DutIp.Increment(start_value="1.1.1.1", step_value="0.0.0.1")
                bgp2.Type.Single("external")
                bgp2.LocalAs2Bytes.Increment(start_value=102, step_value=0)

                network_group2 = device_group2.NetworkGroup.add(Name="BGP-Routes2", Multiplier="100")
                ipv4_prefix_pool2 = network_group2.Ipv4PrefixPools.add(NumberOfAddresses="1")
                ipv4_prefix_pool2.NetworkAddress.Increment(
                    start_value="20.20.0.1",
                    step_value="0.0.0.1",
                )
                ipv4_prefix_pool2.PrefixLength.Single(32)

                span.set_attribute("topology.count", 2)
                span.set_attribute("bgp.routes_per_side", 100)
                log.info("Topology configured")
            _record_phase("configure_topology", t0, chassis_ip)

            # --------------------------------------------------------
            # Phase 4 — Start protocols + verify
            # --------------------------------------------------------
            t0 = time.perf_counter()
            with tracer.start_as_current_span("start_protocols") as span:
                log.info("Starting all protocols")
                ixnetwork.StartAllProtocols(Arg1="sync")
                protocol_starts_total.add(1, {"chassis": chassis_ip})

                log.info("Verifying protocol sessions")
                protocol_summary = session.StatViewAssistant("Protocols Summary")
                protocol_summary.CheckCondition("Sessions Not Started", protocol_summary.EQUAL, 0)
                protocol_summary.CheckCondition("Sessions Down", protocol_summary.EQUAL, 0)

                sessions_up = 0
                try:
                    sessions_up = int(protocol_summary.Rows[0]["Sessions Up"] or 0)
                except Exception:
                    pass

                bgp_sessions_up.set(sessions_up, {"chassis": chassis_ip})
                span.set_attribute("sessions_up", sessions_up)
                span.add_event("protocols_converged")
                log.info("All protocols converged", extra={"sessions_up": sessions_up})
            _record_phase("start_protocols", t0, chassis_ip)

            # --------------------------------------------------------
            # Phase 5 — Create + run traffic
            # --------------------------------------------------------
            t0 = time.perf_counter()
            with tracer.start_as_current_span("run_traffic") as span:
                log.info("Creating Traffic Item")
                traffic_item = ixnetwork.Traffic.TrafficItem.add(
                    Name="BGP Traffic",
                    BiDirectional=False,
                    TrafficType="ipv4",
                )
                traffic_item.EndpointSet.add(Sources=topology1, Destinations=topology2)

                config_element = traffic_item.ConfigElement.find()[0]
                config_element.FrameRate.update(Type="percentLineRate", Rate=50)
                config_element.FrameRateDistribution.PortDistribution = "splitRateEvenly"
                config_element.FrameSize.FixedSize = 128
                traffic_item.Tracking.find()[0].TrackBy = ["flowGroup0"]

                traffic_item.Generate()
                ixnetwork.Traffic.Apply()
                log.info("Starting traffic")
                ixnetwork.Traffic.StartStatelessTrafficBlocking()

                span.set_attribute("traffic.duration_sec", TRAFFIC_DURATION_SEC)
                span.set_attribute("traffic.frame_size", 128)
                span.set_attribute("traffic.rate_percent", 50)
                log.info(
                    "Traffic running",
                    extra={"duration_sec": TRAFFIC_DURATION_SEC},
                )
                time.sleep(TRAFFIC_DURATION_SEC)
            _record_phase("run_traffic", t0, chassis_ip)

            # --------------------------------------------------------
            # Phase 6 — Collect Flow Statistics
            # --------------------------------------------------------
            t0 = time.perf_counter()
            with tracer.start_as_current_span("collect_stats") as span:
                log.info("Collecting Flow Statistics")
                flow_statistics = session.StatViewAssistant("Flow Statistics")

                total_tx = 0
                total_rx = 0
                for row_number, flow_stat in enumerate(flow_statistics.Rows):
                    tx_frames = int(flow_stat["Tx Frames"] or 0)
                    rx_frames = int(flow_stat["Rx Frames"] or 0)
                    total_tx += tx_frames
                    total_rx += rx_frames
                    log.info(
                        "Flow stats row",
                        extra={
                            "row": row_number,
                            "tx_port": flow_stat["Tx Port"],
                            "rx_port": flow_stat["Rx Port"],
                            "tx_frames": tx_frames,
                            "rx_frames": rx_frames,
                        },
                    )

                loss = 0.0 if total_tx == 0 else max(0.0, (total_tx - total_rx) / total_tx * 100.0)
                span.set_attribute("tx_frames", total_tx)
                span.set_attribute("rx_frames", total_rx)
                span.set_attribute("loss_percent", loss)

                traffic_loss_percent.set(
                    loss,
                    {"chassis": chassis_ip, "traffic_item": "BGP Traffic"},
                )

                if loss > LOSS_THRESHOLD:
                    log.error(
                        "Traffic loss detected — test FAILED",
                        extra={"loss_percent": loss, "threshold": LOSS_THRESHOLD},
                    )
                    test_failures_total.add(
                        1,
                        {"chassis": chassis_ip, "reason": "traffic_loss"},
                    )
                    root.set_status(
                        StatusCode.ERROR,
                        f"Loss {loss}% > threshold {LOSS_THRESHOLD}%",
                    )
                else:
                    log.info("No traffic loss — test PASSED", extra={"loss_percent": loss})
                    root.set_status(StatusCode.OK)

                log.info("Stopping traffic")
                ixnetwork.Traffic.StopStatelessTrafficBlocking()
            _record_phase("collect_stats", t0, chassis_ip)

            # --------------------------------------------------------
            # Phase 7 — Cleanup
            # --------------------------------------------------------
            t0 = time.perf_counter()
            with tracer.start_as_current_span("cleanup"):
                log.info("Stopping all protocols")
                ixnetwork.StopAllProtocols(Arg1="sync")

                if not DEBUG_MODE:
                    for vp in ixnetwork.Vport.find():
                        vp.ReleasePort()
                    if session.TestPlatform.Platform != "windows":
                        log.info("Removing IxNetwork session")
                        session.Session.remove()
                else:
                    log.info("DEBUG_MODE=true — leaving session alive")
            _record_phase("cleanup", t0, chassis_ip)

        except Exception as e:
            log.exception("Test run failed with an unhandled exception")
            test_failures_total.add(1, {"chassis": chassis_ip, "reason": "exception"})
            root.record_exception(e)
            root.set_status(StatusCode.ERROR, str(e))

            if not DEBUG_MODE and session is not None:
                try:
                    if session.TestPlatform.Platform != "windows":
                        session.Session.remove()
                except Exception:
                    log.exception("Failed to remove session during error cleanup")
            raise

        finally:
            active_sessions.set(0, {"chassis": chassis_ip})
            log.info("Test finished")


if __name__ == "__main__":
    run_bgp_ngpf_test()

    # Keep the process alive briefly so Prometheus can scrape the final metrics
    log.info("Waiting 15s for Prometheus scrape before exit...")
    time.sleep(15)
