#!/usr/bin/env python3
"""Build scheduled bus stop-to-stop durations with original GTFS stop IDs.

Environment: TMB_APP_ID and TMB_APP_KEY (GitHub Actions secrets).
Optional: GTFS_ZIP_PATH for offline input, OUTPUT_PATH for JSON output.
Requires only Python standard library.
"""
import csv
import io
import json
import os
import re
import statistics
import urllib.parse
import urllib.request
import zipfile
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

API_URL = 'https://api.tmb.cat/v1/static/datasets/gtfs.zip'
TARGET_LINES = {'46', 'L77', 'L80', '1140'}
OUTPUT = Path(os.getenv('OUTPUT_PATH', 'data/bus/bus_durations.json'))


def rows(z, filename):
    name = next((n for n in z.namelist() if n.rsplit('/', 1)[-1].lower() == filename), None)
    if not name:
        raise ValueError('GTFS missing ' + filename)
    with z.open(name) as stream:
        yield from csv.DictReader(io.TextIOWrapper(stream, encoding='utf-8-sig', newline=''))


def seconds(value):
    parts = value.split(':')
    if len(parts) != 3:
        raise ValueError('Invalid GTFS time: ' + value)
    return int(parts[0])*3600 + int(parts[1])*60 + int(parts[2])


def normalize_route(short_name):
    return re.sub(r'\s+', '', (short_name or '').upper())


def get_zip():
    local = os.getenv('GTFS_ZIP_PATH')
    if local:
        return zipfile.ZipFile(local)
    app_id, app_key = os.getenv('TMB_APP_ID'), os.getenv('TMB_APP_KEY')
    if not app_id or not app_key:
        raise RuntimeError('Missing TMB_APP_ID or TMB_APP_KEY environment secrets')
    url = API_URL + '?' + urllib.parse.urlencode({'app_id': app_id, 'app_key': app_key})
    with urllib.request.urlopen(url, timeout=120) as response:
        data = response.read()
    return zipfile.ZipFile(io.BytesIO(data))


def build(z):
    routes = {r['route_id']: normalize_route(r.get('route_short_name')) for r in rows(z, 'routes.txt')
              if normalize_route(r.get('route_short_name')) in TARGET_LINES}
    if not routes:
        raise RuntimeError('No requested bus lines in GTFS; refusing to overwrite output')
    trips = {r['trip_id']: (routes[r['route_id']], r.get('direction_id', ''), r.get('service_id', ''))
             for r in rows(z, 'trips.txt') if r.get('route_id') in routes}
    stops = {r['stop_id']: {'name': r.get('stop_name', ''), 'lat': r.get('stop_lat', ''),
                            'lon': r.get('stop_lon', ''), 'parent_station': r.get('parent_station', '')}
             for r in rows(z, 'stops.txt')}
    by_trip = defaultdict(list)
    for r in rows(z, 'stop_times.txt'):
        trip_id = r.get('trip_id')
        if trip_id not in trips:
            continue
        try:
            seq = int(r['stop_sequence'])
            arrival = seconds(r['arrival_time'])
            departure = seconds(r['departure_time'])
        except (KeyError, ValueError):
            continue
        by_trip[trip_id].append((seq, r['stop_id'], arrival, departure))
    samples = defaultdict(list)
    for trip_id, seqs in by_trip.items():
        line, direction, service = trips[trip_id]
        seqs.sort()
        for i, (_, origin, _, departure) in enumerate(seqs):
            for _, destination, arrival, _ in seqs[i+1:]:
                duration = arrival - departure
                if origin != destination and 0 < duration <= 4*3600:
                    samples[(line, direction, origin, destination)].append(duration)
    records = []
    used_stops = set()
    for (line, direction, origin, destination), values in sorted(samples.items()):
        used_stops.update((origin, destination))
        records.append([line, direction, origin, destination, int(statistics.median(values)), len(values)])
    if not records:
        raise RuntimeError('No stop pairs generated; refusing to overwrite output')
    return {
        'schema_version': '0.43', 'source': 'TMB GTFS scheduled stop_times',
        'method': 'median scheduled travel seconds over trips; not real-time',
        'generated_utc': datetime.now(timezone.utc).isoformat(),
        'record_fields': ['line', 'direction_id', 'from_stop_id', 'to_stop_id', 'seconds', 'samples'],
        'records': records,
        'stops': {sid: stops.get(sid, {'name': ''}) for sid in sorted(used_stops)},
        'lines': sorted(set(r[0] for r in records)),
        'note': 'GTFS stop_id is preserved exactly. It may differ from TMB iBus stop codes. Direction IDs are GTFS-specific.'
    }


def main():
    with get_zip() as z:
        payload = build(z)
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    temporary = OUTPUT.with_suffix('.json.tmp')
    temporary.write_text(json.dumps(payload, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')
    temporary.replace(OUTPUT)
    print(f'Generated {len(payload["records"])} pairs for {payload["lines"]} at {OUTPUT}')


if __name__ == '__main__':
    main()
