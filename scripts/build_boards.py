"""Genera data/rail/board.json per Barcelona Sants ed Estacio de Franca.
Deduplica i servizi Regional presenti sia in CER sia in LD, mantenendo la sigla R.
"""
import csv, io, json, re, sys, unicodedata, urllib.request, zipfile
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

FEEDS = {
    'CER': 'https://ssl.renfe.com/ftransit/Fichero_CER_FOMENTO/fomento_transit.zip',
    'LD': 'https://ssl.renfe.com/gtransit/Fichero_AV_LD/google_transit.zip',
}
STATIONS = {
    'sants': ('Barcelona Sants', ['barcelona', 'sants']),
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
    ymd = day.strftime('%Y%m%d')
    wd = ['monday','tuesday','wednesday','thursday','friday','saturday','sunday'][day.weekday()]
    act = {r['service_id'] for r in table(z, 'calendar.txt')
           if r.get('start_date','') <= ymd <= r.get('end_date','') and r.get(wd) == '1'}
    for r in table(z, 'calendar_dates.txt'):
        if r.get('date') == ymd:
            (act.add if r.get('exception_type') == '1' else act.discard)(r['service_id'])
    return act

def train_number(tid, short):
    """Preferisce il numero commerciale GTFS; altrimenti estrae quello dal trip_id Renfe.
    Non inventa un numero se il formato non e' riconosciuto.
    """
    short = (short or '').strip()
    if re.fullmatch(r'\d{4,6}', short):
        return short
    m = re.match(r'^\d{4}X(\d{5})R\d+', tid or '', re.I)
    if m:
        return m.group(1)
    m = re.match(r'^(\d{5})\d20\d{2}-\d{2}-\d{2}$', tid or '')
    if m:
        return m.group(1)
    return short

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
        print(f' {key}: fermate {sorted(ids)} {[stops[i] for i in ids]}')
    routes = {r['route_id']: r for r in table(z, 'routes.txt')}
    trips = {r['trip_id']: r for r in table(z, 'trips.txt')}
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
        mid = datetime(day.year, day.month, day.day, 12, tzinfo=TZ).timestamp() - 43200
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
                train_number(tid, t.get('trip_short_name', '')), src])

def deduplicate(rows):
    """Elimina solo il doppione LD Regional di un servizio CER R, mai AVE/AVANT/Alvia.
    Confronta numero, direzione, orario (entro 3 minuti) e destinazione/provenienza.
    """
    cer = [r for r in rows if r[9] == 'CER' and re.fullmatch(r'R\d+[A-Z]?', str(r[3]), re.I) and r[8]]
    kept, removed = [], 0
    for r in rows:
        if r[9] != 'LD' or norm(r[3]) not in ('regional', 'regional expres', 'regionals') or not r[8]:
            kept.append(r)
            continue
        def same(c):
            if c[8] != r[8]:
                return False
            # Distinguere arrivo e partenza; confrontare solo orari effettivamente presenti.
            for ix in (0, 1):
                if (c[ix] is None) != (r[ix] is None):
                    return False
                if c[ix] is not None and abs(c[ix] - r[ix]) > 180:
                    return False
            # Non fondere servizi che hanno lo stesso numero e ora ma
            # destinazioni diverse (es. R13 La Plana vs Regional Lleida).
            # In caso di nomi mancanti o diversi, e' piu' sicuro conservarli.
            if not c[7] or not r[7] or norm(c[7]).strip() != norm(r[7]).strip():
                return False
            return True
        if any(same(c) for c in cer):
            removed += 1
        else:
            kept.append(r)
    return kept, removed

out = {k: {'name': n, 'ids': [], 'rows': []} for k, (n, _) in STATIONS.items()}
errors = []
for src, url in FEEDS.items():
    try:
        load(src, url, out)
    except Exception as e:
        errors.append(f'{src}: {e}')
        print('ERRORE', src, e)
for k in out:
    before = len(out[k]['rows'])
    out[k]['rows'], removed = deduplicate(out[k]['rows'])
    out[k]['rows'].sort(key=lambda r: r[1] if r[1] is not None else (r[0] if r[0] is not None else 0))
    print(k, len(out[k]['rows']), 'passaggi;', removed, 'duplicati Regional rimossi su', before)
if not any(out[k]['rows'] for k in out):
    sys.exit('Nessun dato generato: ' + '; '.join(errors))
import os
os.makedirs('data/rail', exist_ok=True)
with open('data/rail/board.json', 'w', encoding='utf-8') as f:
    json.dump({'generated': datetime.now(TZ).isoformat(timespec='minutes'), 'errors': errors, 'stations': out},
              f, ensure_ascii=False, separators=(',', ':'))
print('Scritto data/rail/board.json')
