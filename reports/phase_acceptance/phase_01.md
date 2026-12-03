# Phase 1 corrections during Phase 2 — 2026-12-04

The user conditionally accepted the existing Phase 1 foundation for this proof of concept. The following targeted corrections have been executed without changing the underlying five-minute fleet history or its physical-fault coefficients.

- Generated 100 independent synthetic investigation windows, one per engine, with 121 samples at ten-second intervals over 20 minutes. Their operating inputs are resampled from the shared flight profile and the existing physical and instrument models are re-executed with cycle-level simulation state and independent noise. Evaluation-only inspection found active modeled fault state in 82 selected windows. The windows are counterfactual simulations, not recovered historical measurements. The oil causal taps retain their 0-, 5- and 10-minute spacing at the finer cadence. An active dropout uses an explicitly assumed 30-second gap every 240 seconds. Subminute physical behavior is not independently calibrated.
- Added `FleetAccess.engine_context_at` for baseline age and cycles, completed represented cycles and estimated age at a timezone-aware historical cutoff. A cutoff before the first represented flight is rejected. The baseline values are initial metadata; represented cycles are added only after flight completion.
- Enriched the 181 original maintenance entries with actual pre-work telemetry and added 162 separately timestamped post-work observations. The 81 intervention records use `verification_pending`; the 162 later entries use `follow_up`. Original modeled intervention outcomes are retained only in evaluation data. No physical visual findings or component replacement are asserted because the simulator does not generate them. A test checks that cited source flights ended before each record.
- Preserved the existing 115-minute synthetic flights and two-day spacing. Varying them would alter the coupled timestamp, sample, maintenance and lag semantics of the accepted Phase 1 baseline. This fixed schedule remains a limitation.
- Rechecked the N-CMAPSS publication metadata and the PHM Society's NASA repository mirror. The mirror identifies dataset 2, but its linked archive returned HTTP 403. Native channel units, original sampling semantics, original-file equivalence and redistribution terms remain unresolved. No unsupported conversions were introduced.
- Regenerated the complete fleet, enriched maintenance and high-resolution windows. A fixed-seed comparison matched 206 operational aircraft, engine, flight, maintenance, reference-model, telemetry and window artifacts; the runtime manifest is excluded. A second regeneration matched all 101 high-resolution window artifacts. The Phase 1 data validator and the complete 72-test suite passed after the corrections.

The report below is the prior acceptance snapshot and is retained for historical context; its maintenance counts and statements about high-resolution windows predate these corrections.

---

# Phase 1 continuation acceptance report — partially complete

This synthetic engineering demonstration is unsuitable for aircraft maintenance, airworthiness, or certified operating decisions. An executable and generated operational fleet is now available. Phase 1 remains partially complete because the model and validation limits below leave important aspects of the requested engineering fidelity unresolved. No Phase 2 manuals, Phase 3 rules, or Phase 4 application have been built.

## Results from the current run

- **Fleet** — 50 aircraft, 100 engines, two engines per aircraft, and 7,872 shared aircraft flights. Each aircraft has 101–218 represented flights. The engine inventory's age and accumulated cycles describe the baseline at the start of the generated history, while represented cycles are additional. Twelve engines have no assigned fault and 88 have at least one. The greatest assigned count is four. Assignment is randomized independently of identifiers.
- **Telemetry** — 377,856 engine observations at 24 samples per flight and five-minute intervals. The generated operational dataset occupies 316,877,256 bytes. Its four operating variables are transformed native profiles, 14 measured gas-path values are synthesized from the NASA-informed model, and 19 subsystem channels are synthetic. There are 132 derived expected, absolute-residual, relative-residual and standardized-residual fields, plus quality and reference-support flags. No generated gas-path value is labelled as a direct NASA measurement.
- **Faults** — 50 executable phenomenological definitions and 50 isolated parameterized validation scenarios. Each scenario checks activation, primary and secondary directional effects, bounded physical channels and instrument/physical separation. The model includes progressive, abrupt, intermittent, stuck and missing-sensor behavior. It is a compact additive response model with illustrative coefficients, not 50 independently calibrated thermodynamic component simulations. There are 133 recorded causal relationships, including two delayed oil-to-bearing paths. All 50 mechanisms appear in evaluation histories, but distinctions and severity magnitudes are synthetic assumptions.
- **Maintenance** — 43 component-level task definitions and 181 records, including 100 inspections, 47 successful, 19 partial and 15 unsuccessful interventions. For comparable hidden-state transitions, the mean next-cycle severity ratios were 0.086 for 45 successful transitions, 0.506 for 17 partial transitions, and 1.003 for 15 unsuccessful transitions. Some successful interventions recur through gradual modeled regrowth. Records report generic observations and do not include hidden fault identifiers.
- **Reference model** — Training used healthy native development units 2, 5, 10 and 16 up to cycle 10; healthy units 18 and 20 were held out. Four operating variables feed a quadratic regression for the 14 gas-path channels. Held-out RMSE improved relative to a constant baseline for all 14 channels. In the synthetic fleet the mean absolute T30 standardized residual was 0.338 for unassigned engines and 4.003 for selected active HPC or T30 sensor faults. The native-channel denominator is a global reference residual standard deviation; synthetic-channel denominators are illustrative fixed range-based values. Featurewise range checks flag 7,406 operational rows, including 925 rows on engines without an assigned fault. These flags are not a calibrated multivariate confidence measure.
- **Storage and runtime** — The last generation run took 5.04 seconds and reported peak process RSS of 132,248 KiB on this cloud machine. A representative single-engine bounded query took approximately 1.0–2.0 ms in five local trials. These measurements are not laptop benchmarks. Evaluation data and plots used about 4.1 MB in the validation run, separate from operational data.
- **Tests and generated data checks** — 60 tests passed. Validation checked fleet counts, paired operating values and timestamps, flight sample counts and bounds, maintenance timing and task references, fault coverage, sensor bounds, missing values, a selected degradation signal and isolation of hidden columns from ordinary operational queries. A second fixed-seed run reproduced all operational telemetry, flight, maintenance and inventory files byte-for-byte. Its manifest contains runtime measurements and is intentionally not byte-identical. Internal plots for healthy, isolated, concurrent, oil-cascade, instrument and maintenance scenarios are stored under the ignored evaluation directory. The oil-cascade plot showed a decreasing oil-pressure trend with increasing modeled core vibration. The restoration plot showed recovery of modeled scavenge behavior and oil temperature after an intervention, followed by recurrence.

## Method and contracts

N-CMAPSS DS02-006 remains the sole native source. The generator reconstructs 648 per-flight operating profiles from nine source trajectories sampled every 100 native rows and resamples each profile to 24 points. Each synthetic aircraft uses one profile per flight for both engines. Calendar dates, flight spacing and five-minute sample intervals are synthetic, and profiles are reused and transformed rather than represented as independent original NASA flights. The mirror's checksum establishes correspondence to its own published hash. Equivalence to NASA's original file, original units and redistribution terms are unverified.

The fixed reference model is trained from external source observations. Its availability on 2021-12-31 is an explicit synthetic timeline assumption; no claim is made that this model existed in the real world on that date. All generated flights begin after that assumed availability date. Hidden source health is used for training selection, and generated fault states are stored only under `evaluation/ground_truth`. `simulator.access.FleetAccess` exposes bounded, cutoff-filtered operational telemetry, flights, maintenance and fleet comparisons without a ground-truth endpoint. Engine age and cycle values in inventory are baseline values; the access layer does not compute historical accumulated totals. Directory separation alone is not a security boundary.

Definitions and schemas are under `engineering/`. Generated current-record schemas describe flights, telemetry, maintenance and evaluation fault states. The future manual, rule, event, incident, investigation and citation schemas are provisional interface shapes with deliberately broad value types; later phases must refine and validate them before use. Generated Parquet may contain IEEE NaN for missing or undefined values and must convert those values to null for JSON.

## Limitations and outstanding work

- Five-minute sampling cannot resolve sub-five-minute transients or establish persistence below that interval. Higher-resolution investigation windows and validated transient dynamics remain outstanding.
- Most mechanisms are combinations of illustrative additive sensor responses. Only oil-to-bearing secondary propagation uses a delayed causal state. The models do not capture full pressure-flow dynamics, transient actuator dynamics, thermal inertia, detailed component wear or independent real-engine calibration.
- All fault scenarios passed direction and bounds tests, but those tests do not establish real-world physical validity. The relationship between modeled effects and approximately 15 simultaneous future diagnostic issues remains unverified until Phase 3.
- The global or fixed residual scale is not a conditionally calibrated uncertainty model. There is no multivariate reference-support calibration. Synthetic reference magnitudes, bounds and task descriptions are demonstration assumptions.
- Native units, source sampling semantics and license terms remain unconfirmed. A high-resolution ingestion/retention policy, rigorous schema validation across all outputs, temporal normalization studies for every fault and a comprehensive physics review remain outstanding.
- Histories reuse source operating profiles, all flights use the same 115-minute sample span and two-day cadence, and component maintenance narratives are intentionally generic. No separate phase summaries, true high-resolution event windows, independently authored incident records, or validated life-cycle extrapolation are generated.
- Generated outputs and raw datasets are ignored by Git. Preserve them separately or regenerate them in a future environment using the instructions in README. The generator refuses to overwrite existing outputs.

## Reproduction and validation

From the repository root, on a clean output directory:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -e '.[test]'
.venv/bin/python scripts/acquire.py
.venv/bin/python scripts/inspect_hdf5.py data/raw/N-CMAPSS_DS02-006.h5 --output evaluation/ground_truth/ncmapss_inspection.json
.venv/bin/python scripts/normalization_experiment.py
.venv/bin/python scripts/build_catalogues.py
.venv/bin/python scripts/generate_fleet.py
.venv/bin/python scripts/build_contracts.py
XDG_CACHE_HOME=/tmp/engine-cache MPLCONFIGDIR=/tmp/mpl-engine .venv/bin/python scripts/validate_fleet.py
.venv/bin/python -m pytest -q
```

The following earlier report is retained as a historical snapshot. Its zero counts describe the repository before this continuation.

---

# Phase 1 acceptance report — incomplete

## Status

Phase 1 is not accepted. This repository contains a reproducible native-data acquisition and inspection foundation, a fleet inventory, an offline normalization experiment, and initial catalogues. It does not yet implement the requested operational synthetic fleet dataset. No aircraft-maintenance or airworthiness use is appropriate.

## Environment and sources

On 2026-12-03 the machine reported Python 3.12.14, five available CPUs, 33 GiB reported RAM and 60 GiB initially available disk. The target remains a 16 GB machine. Peak memory and timings have not been measured. The selected source is N-CMAPSS DS02-006, 2,450,472,504 bytes, acquired from an independent Hugging Face mirror at the pinned revision and verified against the SHA-256 in `data/manifests/ncmapss_ds02.json`. This verifies the downloaded file against the mirror's published digest. Equivalence to the original NASA distribution and its redistribution terms remain unverified.

The historical NASA landing page for N-CMAPSS redirected without exposing the download. The PHM Society's linked validation file and NASA's catalogued older C-MAPSS archive each returned HTTP 403 in this environment. The scientific reference for N-CMAPSS is Arias Chao et al., *Aircraft Engine Run-to-Failure Dataset under Real Flight Conditions for Prognostics and Diagnostics*, Data 6(1), 5 (2021), https://doi.org/10.3390/data6010005. The PHM Society challenge documentation is https://data.phmsociety.org/2021-phm-conference-data-challenge/. The old C-MAPSS archive is documented at https://data.nasa.gov/dataset/cmapss-jet-engine-simulated-data.

## Inspected dataset

The acquired HDF5 contains `A`, `W`, `X_s`, `X_v`, `T` and `Y` for each of `dev` and `test`, plus variable name arrays. `A` contains unit, cycle, flight class and health-state indicator. `W` contains alt, Mach, TRA and T2. `X_s` contains 14 measured channels T24, T30, T48, T50, P15, P2, P21, P24, Ps30, P40, P50, Nf, Nc and Wf. `X_v` contains 14 virtual channels T40, P30, P45, W21, W22, W25, W31, W32, W48, W50, SmFan, SmLPC, SmHPC and phi. `T` holds ten component efficiency and flow modifiers, and `Y` holds RUL. None of the measured or operating fields contained nonfinite values in the inspected file. Units and original sampling frequency have not been independently verified in the source documentation and must not be inferred solely from names. The complete machine-generated inspection output, including hidden fields, is in ignored `evaluation/ground_truth/ncmapss_inspection.json` after reproduction.

The native development set contains 5,263,447 samples across six units with 63–89 cycles per unit. The test set contains 1,253,743 samples across three units with 59, 76 and 67 cycles. Native sample counts do not represent a generated fleet. Synthetic calendar times and flight phases have not been assigned.

## Implemented work

- The deterministic inventory contains 50 aircraft and 100 uniquely assigned engines, with 2 engines per aircraft, varied synthetic ages and accumulated cycles. These are initial metadata with no generated flight or maintenance histories. No operational health states are generated.
- `engineering/components.json` lists 14 systems and 43 proposed components. `engineering/fault_catalogue.json` lists 50 requested fault names. **Zero fault mechanisms are implemented.** Relationships, sensor definitions, task catalogue and fault coverage remain unimplemented.
- The `export_native.py` script writes measured signals and operating variables into chunked Parquet without exporting native health indicators, component modifiers, virtual sensors or RUL labels. Output retains native unit and cycle for research staging and is not yet the operational fleet contract. On this run `dev.parquet` is 757,474,272 bytes and `test.parquet` is 179,458,633 bytes. Their 6,517,190 rows are NASA-source records, not generated fleet telemetry. Original float64 values are preserved. Three sample positions per subset were checked against HDF5 for altitude and T24.
- The initial normalization experiment uses every 100th sample from healthy cycles 1–10 of units 2, 5, 10 and 16 for training and separate units 18 and 20 for evaluation. Four operating variables feed ordinary least-squares linear and quadratic models. There were 4,693 training and 2,540 held-out observations, of which 13 were outside the training featurewise range. Quadratic held-out RMSE was lower than a constant baseline for all 14 measured channels. For T30 the values were 0.629 versus 53.205 in the file's unverified native units. Global residual standard deviations are reported for research only. Conditional variance, chronological model availability, degraded-signal preservation, confidence calibration and historical leakage prevention have not been established. This experiment must not be used as a production normalization model.
- The initial inventory schema is `engineering/schemas/fleet.schema.json`. Stable, versioned contracts for flight, telemetry, maintenance, manuals, diagnostics and investigations remain outstanding. The only actual sensor inventory is the native HDF5 variable list. There are zero synthetic or derived fleet sensors.
- Ground-truth-bearing reports are stored under ignored `evaluation/ground_truth`; export deliberately excludes the health indicator and labels. This is not a complete ground-truth isolation system or a security boundary. Tests cover exclusion in a small fixture, but comprehensive leakage, identifiers, metadata, query and historical-cutoff checks remain outstanding.

## Verification

The editable install succeeded. `python -m pytest -q` passed five tests covering fleet pairing and determinism, HDF5 chunk summaries, export field isolation on a fixture, and linear regression with missing and out-of-distribution inputs. Dataset inspection, both native exports, deterministic inventory generation, checksum verification and the normalization experiment ran successfully. These checks do not validate the requested physical, temporal, maintenance or causal behavior. Full reproduction of the download from an empty directory has not been rerun through the sequential acquisition script, although the exact assembled file was checked by that script and its already-downloaded verification path was rerun successfully. Existing output Parquet files are protected from overwrite.

## Remaining work and handoff

The requested 50 implemented mechanisms, causal effects and interactions, 100-engine telemetry histories, flight calendars and paired operating conditions, maintenance records and effects, fault coverage, realistic sensor models, usable normalization, data access utilities, all future phase contracts, extensive quantitative validation and representative trajectories remain unimplemented. There are no generated fleet flights, telemetry samples, maintenance records or simulated fault instances. No evidence supports acceptance or the requested complex-engine diagnostic coverage. Phase 2, Phase 3 and Phase 4 have not been started. Complete these Phase 1 items and confirm source units, provenance and licensing before starting subsequent phases.

## Reproduction

From the repository root:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -e '.[test]'
.venv/bin/python scripts/acquire.py
.venv/bin/python scripts/inspect_hdf5.py data/raw/N-CMAPSS_DS02-006.h5 --output evaluation/ground_truth/ncmapss_inspection.json
.venv/bin/python scripts/fleet_inventory.py
.venv/bin/python scripts/export_native.py data/raw/N-CMAPSS_DS02-006.h5 data/intermediate/dev.parquet --subset dev
.venv/bin/python scripts/export_native.py data/raw/N-CMAPSS_DS02-006.h5 data/intermediate/test.parquet --subset test
.venv/bin/python scripts/normalization_experiment.py
.venv/bin/python -m pytest -q
```

The export commands expect output files not to exist. Generated data and raw data are Git-ignored and need regeneration in a new environment. The acquisition uses an external mirror whose availability is outside this project's control.
