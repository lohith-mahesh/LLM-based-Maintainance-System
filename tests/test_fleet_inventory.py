import importlib.util
from pathlib import Path

spec = importlib.util.spec_from_file_location("fleet_inventory", Path(__file__).parents[1] / "scripts/fleet_inventory.py")
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


def test_inventory_pairing_and_reproducibility():
    aircraft, engines = module.inventory()
    assert len(aircraft) == 50
    assert len(engines) == 100
    assert module.inventory() == (aircraft, engines)
    assert len({e["engine_id"] for e in engines}) == 100
    assert len({e["age_years"] for e in engines}) > 50
    for craft in aircraft:
        installed = [e for e in engines if e["aircraft_id"] == craft["aircraft_id"]]
        assert {e["engine_id"] for e in installed} == set(craft["engine_ids"])
        assert {e["installation_position"] for e in installed} == {1, 2}
        assert all(e["accumulated_cycles"] > 0 for e in installed)
