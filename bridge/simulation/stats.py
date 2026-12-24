from gz.msgs10.world_stats_pb2 import WorldStatistics

from bridge import NS_PER_SECOND
from bridge.simulation.state import SimulationState


def on_stats(msg: WorldStatistics, *, state: SimulationState) -> None:
    sim_time_ns = msg.sim_time.sec * NS_PER_SECOND + msg.sim_time.nsec
    state.update(
        paused=msg.paused,
        iterations=msg.iterations,
        sim_time_ns=sim_time_ns,
    )
