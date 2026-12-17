"""Extract time-aligned LMU events from a local DuckDB recording, read-only."""
import argparse
import bisect
import json
from pathlib import Path


def extract(db):
    hz=dict(db.execute("SELECT channelName,frequency FROM channelsList").fetchall())
    def channel(name):
        return [v for v, in db.execute(f'SELECT value FROM "{name}" ORDER BY rowid').fetchall()]
    laps=[x for x, in db.execute('SELECT ts FROM "Lap" ORDER BY ts').fetchall()]
    if len(laps)<3:
        raise ValueError("Missing lap transitions")
    tc=channel("TC")
    brake=channel("Brake Pos")
    steering=channel("Steering Pos")
    regen=channel("Regen Rate")
    distance=channel("Lap Dist")
    abs_t,abs_v=zip(*db.execute('SELECT ts,value FROM "ABS" ORDER BY ts').fetchall())
    rate=hz["TC"]
    if not 10<=rate<=400 or abs(abs_t[0]-laps[0])>.1:
        raise ValueError("Missing common time base")
    result=[]
    for end,seconds in db.execute('SELECT ts,value FROM "Lap Time" WHERE value>0 ORDER BY ts').fetchall():
        j=bisect.bisect_left(laps,end-.01)
        if not 0<j<len(laps) or abs(laps[j]-end)>.02 or abs(laps[j]-laps[j-1]-seconds)>.05:
            continue
        start=laps[j-1]
        trace=[]
        for i in range(round((start-laps[0])*rate),round((end-laps[0])*rate)):
            t=i/rate
            def take(data,k):
                return data[round(t*hz[k])]
            ai=bisect.bisect_right(abs_t,t+laps[0])-1
            if ai<0:
                raise ValueError("ABS timeline missing")
            d=take(distance,"Lap Dist")
            if t+laps[0]-start<.15 and d>1000:
                d=0
            if end-t-laps[0]<.15 and d<100:
                d=max(distance)
            trace.append(dict(t=round(t+laps[0]-start,5),d=round(d,2),absOn=abs_v[ai],tcOn=tc[i],
                              regen=take(regen,"Regen Rate"),brk=take(brake,"Brake Pos"),str=take(steering,"Steering Pos")/100))
        if trace and trace[0]["d"]<65 and trace[-1]["d"]>max(distance)-65:
            result.append(dict(time=round(seconds,3),trace=trace))
    if len({r["time"] for r in result})<2:
        raise ValueError("Need two distinct completed lap times")
    return dict(length=max(distance),laps=result)


if __name__=="__main__":
    import duckdb
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database",type=Path)
    parser.add_argument("output",type=Path,help="New archive file systems-<session id>.json")
    args=parser.parse_args()
    with duckdb.connect(str(args.database),read_only=True,config={"enable_external_access":"false"}) as db:
        data=extract(db)
    with args.output.open("x",encoding="utf8") as f:
        json.dump(data,f,allow_nan=False,separators=(",",":"))
