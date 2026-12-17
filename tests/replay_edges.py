"""Read-only validation of LMU DuckDB exports. Optional Python package: duckdb."""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pc"))
import atlasz


def replay(db, length, output=None):
    cols = [db.execute(f'SELECT value FROM "{name}" ORDER BY rowid').fetchall()
            for name in ("Lap Dist", "Track Edge", "Path Lateral")]
    if len(set(map(len, cols))) != 1:
        raise ValueError("Channel lengths differ")
    traces = []
    lap = None
    prev = 0
    for (d,), (edge,), (lat,) in zip(*cols):
        if d is None:
            continue
        if prev > .95*length and d < .05*length:
            if lap and lap[0]["edgeD"] < 65 and lap[-1]["edgeD"] > length-65:
                traces.append(dict(trace=lap))
            lap = []
        prev = d
        p = atlasz.measurement(d,edge,lat,length)
        if p and lap is not None:
            lap.append(p)
    result = atlasz.coverage(traces, length)
    result.update(laps=len(traces), samples=len(cols[0]))
    if output:
        times=[round(v,3) for v, in db.execute('SELECT DISTINCT value FROM "Lap Time" WHERE value>0').fetchall()]
        if len(times)<2:
            raise ValueError("Two distinct timed laps required")
        with Path(output).open("x", encoding="utf8") as f:
            json.dump(dict(times=times,length=length,traces=traces),f,allow_nan=False)
    return result


if __name__ == "__main__":
    import duckdb
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database", type=Path)
    parser.add_argument("length", type=float)
    parser.add_argument("--output", type=Path, help="New archive file edges-<session id>.json")
    args = parser.parse_args()
    with duckdb.connect(str(args.database), read_only=True, config={"enable_external_access":"false"}) as conn:
        print(json.dumps(replay(conn, args.length, args.output)))
