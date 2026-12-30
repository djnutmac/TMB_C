"""Genera data/rail/board.json: orari programmati di oggi e domani per
Barcelona Sants ed Estació de França (Rodalies + AV/Lunga/Media Distanza Renfe)."""
import csv, io, json, re, sys, unicodedata, urllib.request, zipfile
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

FEEDS = {
    'CER': 'https://ssl.renfe.com/ftransit/Fichero_CER_FOMENTO/fomento_transit.zip',
    'LD':  'https://ssl.renfe.com/gtransit/Fichero_AV_LD/google_transit.zip',
}
STATIONS = {  # chiave: (nome mostrato, parole che devono comparire nel nome fermata)
    'sants':  ('Barcelona Sants', ['barcelona', 'sants']),
    'franca': ('Estació de França', ['barcelona', 'franca']),
}
TZ = ZoneInfo('Europe/Madrid')

def norm(t):
    return unicodedata.normalize('NFD', str(t or '')).encode('ascii', 'ignore').decode().lower()

def table(z, name):
    f = next((n for n in z.namelist() if n.lower().endswith(name)), None)
    if not f:
        return []
    txt = z.read(f).decode('utf-8-sig', errors='replace')
    rows = csv.reader(io.StringIO(txt))
    head = [h.strip().lstrip('\ufeff') for h in next(rows, [])]
    return ({h: (v or '').strip() for h, v in zip(head, r)} for r in rows)

def secs(t):
    if not t:
        return None
    h, m, s = (int(x) for x in t.split(':'))
    return h * 3600 + m * 60 + s

def color(v, d):
    return '#' + v if re.fullmatch(r'[0-9A-Fa-f]{6}', v or '') else d

def active_services(z, day):
    ymd, wd = day.strftime('%Y%m%d'), ['monday','tuesday','wednesday','thursday','friday','saturday','sunday'][day.weekday()]
    act = {r['service_id'] for r in table(z, 'calendar.txt')
           if r.get('start_date','') <= ymd <= r.get('end_date','') and r.get(wd) == '1'}
    for r in table(z, 'calendar_dates.txt'):
        if r.get('date') == ymd:
            (act.add if r.get('exception_type') == '1' else act.discard)(r['service_id'])
    return act

def load(src, url, out):
    print('Scarico', src, url)
    req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0 (board-builder)'})
    z = zipfile.ZipFile(io.BytesIO(urllib.request.urlopen(req, timeout=180).read()))
    stops = {r['stop_id']: r.get('stop_name', '') for r in table(z, 'stops.txt')}
    want = {}
    for key, (_, words) in STATIONS.items():
        ids = {i for i, n in stops.items() if all(w in norm(n) for w in words)}
        for i in ids:
            want[i] = key
        out[key]['ids'] = sorted(set(out[key]['ids']) | ids)
        print(f'  {key}: fermate {sorted(ids)} {[stops[i] for i in ids]}')
    routes = {r['route_id']: r for r in table(z, 'routes.txt')}
    trips = {r['trip_id']: r for r in table(z, 'trips.txt')}
    # primo/ultimo stop di ogni viaggio + passaggi nelle stazioni volute
    first, last, hits = {}, {}, []
    for r in table(z, 'stop_times.txt'):
        tid, seq = r['trip_id'], int(r.get('stop_sequence') or 0)
        if tid not in first or seq < first[tid][0]: first[tid] = (seq, r['stop_id'])
        if tid not in last or seq > last[tid][0]: last[tid] = (seq, r['stop_id'])
        if r['stop_id'] in want:
            hits.append((tid, seq, want[r['stop_id']], secs(r.get('arrival_time')), secs(r.get('departure_time'))))
    today = datetime.now(TZ).date()
    for day in (today, today + timedelta(days=1)):
        act = active_services(z, day)
        mid = datetime(day.year, day.month, day.day, 12, tzinfo=TZ).timestamp() - 43200  # regola GTFS: mezzogiorno - 12h
        for tid, seq, key, a, d in hits:
            t = trips.get(tid)
            if not t or t.get('service_id') not in act:
                continue
            ro = routes.get(t.get('route_id'), {})
            is_first, is_last = first[tid][0] == seq, last[tid][0] == seq
            line = ro.get('route_short_name') or ro.get('route_long_name') or src
            out[key]['rows'].append([
                None if is_first or a is None else int(mid + a),
                None if is_last or d is None else int(mid + d),
                tid, line[:10],
                color(ro.get('route_color'), '#7a1d84' if src == 'LD' else '#e0001a'),
                color(ro.get('route_text_color'), '#ffffff'),
                stops.get(first[tid][1], ''), t.get('trip_headsign') or stops.get(last[tid][1], ''),
                t.get('trip_short_name', ''), src])

out = {k: {'name': n, 'ids': [], 'rows': []} for k, (n, _) in STATIONS.items()}
errors = []
for src, url in FEEDS.items():
    try:
        load(src, url, out)
    except Exception as e:
        errors.append(f'{src}: {e}'); print('ERRORE', src, e)
for k in out:
    out[k]['rows'].sort(key=lambda r: r[1] or r[0])
    print(k, len(out[k]['rows']), 'passaggi')
if not any(out[k]['rows'] for k in out):
    sys.exit('Nessun dato generato: ' + '; '.join(errors))
json.dump({'generated': datetime.now(TZ).isoformat(timespec='minutes'), 'errors': errors, 'stations': out},
          open('data/rail/board.json', 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
print('Scritto data/rail/board.json')
