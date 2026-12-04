"""Pre-fleet synthetic healthy calibration using the Phase 1 noise model.

Calibration is generated independently from operational flight histories. The
calibration date is a synthetic timeline assumption, not a real release date.
"""
import hashlib
import json
from pathlib import Path
import sys

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from simulator.model import SYNTHETIC, fault_definitions


def main():
    rng = np.random.default_rng(3122021)
    channels = sorted({name for rule in fault_definitions() for name in rule['effects']})
    samples = 256 * 24 * 40
    scale_calibration = {}
    for name in channels:
        if name in SYNTHETIC:
            bounds = SYNTHETIC[name]
            sigma = max((bounds[4] - bounds[3]) * 0.015, 0.01)
            observations = rng.normal(0, 0.01 / sigma, samples)
        else:
            # Independent synthetic healthy engines reproduce the source model's
            # 0.3 engine offset and stationary AR(1) residual scale 0.35.
            offsets = rng.normal(0, 0.3, (256, 1, 1))
            observations = (offsets + rng.normal(0, 0.35, (256, 40, 24))).ravel()
        q = float(np.quantile(np.abs(observations), 0.999))
        floor = 0.8 if name in SYNTHETIC else 2.0
        threshold = round(max(floor, q * 1.5), 3)
        scale_calibration[name] = {'q999_absolute_standardized':q, 'samples':len(observations),
                                   'threshold':threshold, 'floor':floor}
    output = {'schema_version':'1.0', 'id':'CAL-SYNTHETIC-001',
              'available_from':'2021-12-31T00:00:00Z',
              'availability_semantics':'Synthetic pre-fleet calibration assumption',
              'method':'Independent simulated healthy engine offsets and noise, 99.9th percentile times 1.5 with declared floors; no operational fleet or hidden labels.',
              'population':'256 synthetic healthy engines, 40 representative flights and 24 observations per flight',
              'seed':3122021, 'source_model':'Phase 1 residual-noise specification',
              'reference_model':'ncm-healthy-1', 'channels':scale_calibration}
    path=ROOT/'diagnostics/calibration.json'
    path.write_text(json.dumps(output,indent=2,sort_keys=True)+'\n')
    print(f'Calibrated {len(channels)} channels on {samples} simulated healthy observations each')


if __name__ == '__main__': main()
