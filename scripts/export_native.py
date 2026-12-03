"""Export native measured signals and operating conditions, excluding hidden labels."""
import argparse
from pathlib import Path

import h5py
import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq


def names(dataset):
    return [value.decode("utf-8") for value in dataset[:]]


def export(source, destination, subset, chunk_rows=65536):
    if subset not in ("dev", "test") or chunk_rows < 1:
        raise ValueError("invalid subset or chunk size")
    with h5py.File(source, "r") as hdf:
        aux, operating, sensors = (hdf[f"{name}_{subset}"] for name in ("A", "W", "X_s"))
        aux_names, op_names, sensor_names = (names(hdf[f"{name}_var"]) for name in ("A", "W", "X_s"))
        if len(set(aux.shape[:1] + operating.shape[:1] + sensors.shape[:1])) != 1:
            raise ValueError("native datasets have inconsistent row counts")
        if "unit" not in aux_names or "cycle" not in aux_names:
            raise ValueError("missing unit or cycle metadata")
        if len(set(op_names + sensor_names)) != len(op_names + sensor_names):
            raise ValueError("duplicate measurement names")
        destination.parent.mkdir(parents=True, exist_ok=True)
        temporary = destination.with_suffix(destination.suffix + ".part")
        if destination.exists() or temporary.exists():
            raise FileExistsError("output or partial output already exists")
        writer = None
        try:
            for start in range(0, len(aux), chunk_rows):
                stop = min(start + chunk_rows, len(aux))
                a, w, x = aux[start:stop], operating[start:stop], sensors[start:stop]
                columns = {"source_row": pa.array(np.arange(start, stop, dtype=np.int64)),
                           "native_unit": pa.array(a[:, aux_names.index("unit")]),
                           "native_cycle": pa.array(a[:, aux_names.index("cycle")])}
                for idx, name in enumerate(op_names):
                    columns[f"op_{name}"] = pa.array(w[:, idx], from_pandas=True)
                for idx, name in enumerate(sensor_names):
                    columns[f"measured_{name}"] = pa.array(x[:, idx], from_pandas=True)
                table = pa.table(columns)
                if writer is None:
                    writer = pq.ParquetWriter(temporary, table.schema, compression="zstd")
                writer.write_table(table)
        except BaseException:
            if writer:
                writer.close()
            temporary.unlink(missing_ok=True)
            raise
        if writer is None:
            raise ValueError("empty source subset")
        writer.close()
        temporary.rename(destination)
        return len(aux)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--subset", choices=("dev", "test"), required=True)
    args = parser.parse_args()
    print(f"Exported {export(args.source, args.destination, args.subset)} rows to {args.destination}")


if __name__ == "__main__":
    main()
