"""Build a reproducible synthetic fleet inventory. Flight histories are not generated here."""
import json
from pathlib import Path

import numpy as np


def inventory(seed=20261203):
    rng = np.random.default_rng(seed)
    aircraft = []
    engines = []
    for number in range(1, 51):
        aircraft_id = f"AC-{number:03d}"
        engine_ids = [f"ENG-{2 * number - 1:03d}", f"ENG-{2 * number:03d}"]
        aircraft.append({"schema_version": "0.1.0", "aircraft_id": aircraft_id,
                         "engine_ids": engine_ids, "provenance": "synthetic"})
        for position, engine_id in enumerate(engine_ids, start=1):
            age_years = float(np.round(rng.uniform(0.5, 18), 2))
            annual_cycles = int(rng.integers(250, 850))
            engines.append({"schema_version": "0.1.0", "engine_id": engine_id,
                            "aircraft_id": aircraft_id, "installation_position": position,
                            "model": "generic-high-bypass-twin-spool",
                            "age_years": age_years,
                            "accumulated_cycles": int(round(age_years * annual_cycles)),
                            "provenance": "synthetic"})
    return aircraft, engines


def main():
    aircraft, engines = inventory()
    path = Path("data/fleet")
    path.mkdir(parents=True, exist_ok=True)
    for name, records in (("aircraft.json", aircraft), ("engines.json", engines)):
        (path / name).write_text(json.dumps(records, indent=2) + "\n")
    print(f"Generated {len(aircraft)} aircraft and {len(engines)} engines")


if __name__ == "__main__":
    main()
