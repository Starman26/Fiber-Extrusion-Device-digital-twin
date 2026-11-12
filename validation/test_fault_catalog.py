"""Every catalog fault sets a real health parameter and clears fully."""
from twin.faults.catalog import FAULTS, TwinFaults
from twin.pipeline.twin import FrEDTwin


def test_every_fault_targets_a_real_health_parameter_and_clears():
    twin = FrEDTwin(t_end=1.0)
    nominal = {name: dict(block.health) for name, block in twin.blocks.items()}
    faults = TwinFaults([twin])
    for kind, spec in FAULTS.items():
        faults.set(kind)
        for block, param, value in spec["twin"]:
            assert twin.blocks[block].health[param] == value, kind
        faults.set("")
        assert {name: dict(block.health) for name, block in twin.blocks.items()} == nominal, kind
