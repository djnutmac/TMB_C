#!/usr/bin/env python3
"""Generate observed GTFS scheduled bus stop-to-stop travel durations (seconds)."""
import csv, io, json, os, statistics, sys, urllib.parse, urllib.request, zipfile
from collections import defaultdict
from pathlib import Path

def rows(z, name):
    with z.open(name) as f:
        yield from csv.DictReader(io.TextIOWrapper(f, encoding='utf-8-sig'))

def seconds(t):
    try:
        h,m,s=map(int,t.split(':'));return h*3600+m*60+s
    except (ValueError,AttributeError):return None

def build(z):
    routes={r['route_id']:r.get('route_short_name','').strip().upper() for r in rows(z,'routes.txt') if r.get('route_short_name','').strip().upper() in {'46','L77','L80','1140'}}
    trips={r['trip_id']:(routes[r['route_id']],r.get('direction_id','')) for r in rows(z,'trips.txt') if r['route_id'] in routes}
    stops={r['stop_id']:r.get('stop_name','') for r in rows(z,'stops.txt')}
    grouped=defaultdict(list)
    for r in rows(z,'stop_times.txt'):
        if r['trip_id'] in trips:
            grouped[r['trip_id']].append((int(r['stop_sequence']),r['stop_id'],seconds(r.get('arrival_time')),seconds(r.get('departure_time'))))
    samples=defaultdict(list)
    for trip, seq in grouped.items():
        line,direction=trips[trip];seq.sort()
        for i,(n,a,arrival,departure) in enumerate(seq):
            if departure is None:continue
            for _,b,arr,_ in seq[i+1:]:
                if arr is None:continue
                delta=arr-departure
                if 30<=delta<=7200:
                    samples[(line,direction,stops.get(a,''),stops.get(b,''))].append(delta)
    records=[]
    for (line,direction,a,b),values in samples.items():
        if a and b:
            records.append([line,direction,a,b,round(statistics.median(values)),len(values)])
    return {'source':'TMB GTFS scheduled stop_times','method':'median scheduled time over trips; not real-time','records':records,'lines':sorted(set(routes.values()))}

def main():
    if len(sys.argv)>1:
        with zipfile.ZipFile(sys.argv[1]) as z:data=build(z)
    else:
        app_id=os.environ['TMB_APP_ID'];key=os.environ['TMB_APP_KEY']
        url='https://api.tmb.cat/v1/static/datasets/gtfs.zip?'+urllib.parse.urlencode({'app_id':app_id,'app_key':key})
        with urllib.request.urlopen(url,timeout=120) as resp:
            with zipfile.ZipFile(io.BytesIO(resp.read())) as z:data=build(z)
    target=Path('data/bus/bus_durations.json');target.parent.mkdir(parents=True,exist_ok=True)
    target.write_text(json.dumps(data,ensure_ascii=False,separators=(',',':')),encoding='utf-8')
    print('Lines:',data['lines'],'records:',len(data['records']))
    if not data['records']:raise SystemExit('No bus records found: refusing to publish empty data')
if __name__=='__main__':main()
