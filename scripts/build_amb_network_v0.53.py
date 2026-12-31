#!/usr/bin/env python3
"""Generate schedules for every AMB route, partitioned by service day."""
import csv
import io
import json
import os
import re
import urllib.request
import zipfile
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

FEED_URL = 'https://www.ambmobilitat.cat/OpenData/google_transit.zip'
OUTPUT = Path(os.environ.get('OUTPUT_PATH', 'data/amb/schedules'))
TZ = ZoneInfo('Europe/Madrid')


def read_rows(z, filename):
    path = next((n for n in z.namelist() if n.rsplit('/', 1)[-1].lower() == filename), None)
    if not path:
        if filename == 'calendar.txt':
            return []
        raise ValueError('GTFS file missing: ' + filename)
    with z.open(path) as f:
        return list(csv.DictReader(io.TextIOWrapper(f, encoding='utf-8-sig', newline='')))


def secs(t):
    h, m, s = map(int, t.split(':'))
    return h * 3600 + m * 60 + s


def active_services(z, days):
    active = {d: set() for d in days}
    for r in read_rows(z, 'calendar.txt'):
        try:
            start = date.fromisoformat(r['start_date'][:4] + '-' + r['start_date'][4:6] + '-' + r['start_date'][6:])
            end = date.fromisoformat(r['end_date'][:4] + '-' + r['end_date'][4:6] + '-' + r['end_date'][6:])
            for d in days:
                if start <= d <= end and r[d.strftime('%A').lower()] == '1':
                    active[d].add(r['service_id'])
        except (KeyError, ValueError):
            continue
    for r in read_rows(z, 'calendar_dates.txt'):
        try:
            d = date(int(r['date'][:4]), int(r['date'][4:6]), int(r['date'][6:]))
            if d not in active:
                continue
            if r['exception_type'] == '1':
                active[d].add(r['service_id'])
            elif r['exception_type'] == '2':
                active[d].discard(r['service_id'])
        except (KeyError, ValueError):
            continue
    return active


def build(z, today=None, horizon=8):
    today = today or datetime.now(TZ).date()
    # Include yesterday for GTFS times beyond 24:00.
    days = [today + timedelta(days=i) for i in range(-1, horizon)]
    services = active_services(z, days)
    routes = {r['route_id']: re.sub(r'\s+', '', r.get('route_short_name', '').upper())
              for r in read_rows(z, 'routes.txt') if r.get('route_short_name', '').strip()}
    trips = {r['trip_id']: (routes[r['route_id']], r.get('direction_id', ''), r['service_id'])
             for r in read_rows(z, 'trips.txt') if r.get('route_id') in routes}
    times = defaultdict(list)
    for r in read_rows(z, 'stop_times.txt'):
        tid = r.get('trip_id')
        if tid not in trips:
            continue
        try:
            times[tid].append([int(r['stop_sequence']), r['stop_id'], secs(r['arrival_time']), secs(r['departure_time'])])
        except (KeyError, ValueError):
            continue
    result = {}
    for d in days:
        by_day = []
        for tid, (line, direction, service) in trips.items():
            if service not in services[d] or tid not in times:
                continue
            stops = sorted(times[tid])
            if len(stops) < 2:
                continue
            # Preserve the exact trip sequence and scheduled arrival/departure seconds.
            by_day.append([line, direction, tid, [[sid, arr, dep] for _, sid, arr, dep in stops]])
        result[d.isoformat()] = by_day
    if not any(result.values()):
        raise RuntimeError('No active AMB trips found; output not replaced')
    stop_ids = {sid for day in result.values() for _, _, _, rows in day for sid, _, _ in rows}
    stops = {r['stop_id']: [r.get('stop_name', ''), r.get('stop_lat', ''), r.get('stop_lon', '')]
             for r in read_rows(z, 'stops.txt') if r['stop_id'] in stop_ids}
    return {'schema_version': '0.53', 'timezone': 'Europe/Madrid',
            'generated_utc': datetime.now(timezone.utc).isoformat(),
            'source': 'AMB full network GTFS scheduled trips (not live)',
            'trip_fields': ['line', 'direction_id', 'trip_id', 'stops'],
            'stop_fields': ['stop_id', 'arrival_seconds', 'departure_seconds'],
            'days': result, 'stops': stops,
            'note': 'Seconds may exceed 86400; interpret relative to GTFS service date in Europe/Madrid.'}


def main():
    local = os.getenv('GTFS_ZIP_PATH')
    if local:
        z = zipfile.ZipFile(local)
    else:
        request = urllib.request.Request(FEED_URL, headers={'User-Agent': 'TMB_C-GTFS/0.53'})
        with urllib.request.urlopen(request, timeout=120) as response:
            z = zipfile.ZipFile(io.BytesIO(response.read()))
    with z:
        result = build(z)
    OUTPUT.mkdir(parents=True, exist_ok=True)
    manifest = {'schema_version': '0.53', 'timezone': 'Europe/Madrid',
                'generated_utc': result['generated_utc'], 'source': result['source'],
                'days': {}, 'routes': sorted({t[0] for ts in result['days'].values() for t in ts})}
    for day, trips in result['days'].items():
        payload = {'schema_version': '0.53', 'timezone': 'Europe/Madrid',
                   'date': day, 'trip_fields': result['trip_fields'],
                   'stop_fields': result['stop_fields'], 'trips': trips}
        target = OUTPUT / (day + '.json')
        target.write_text(json.dumps(payload, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')
        manifest['days'][day] = {'file': target.name, 'trips': len(trips)}
    (OUTPUT / 'stops.json').write_text(json.dumps(result['stops'], ensure_ascii=False, separators=(',', ':')), encoding='utf-8')
    (OUTPUT / 'manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')
    print('AMB routes:', len(manifest['routes']), 'days:', len(manifest['days']),
          'trips:', sum(x['trips'] for x in manifest['days'].values()))


if __name__ == '__main__':
    main()
