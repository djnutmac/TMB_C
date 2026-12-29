"""Scarica gli orari statici Rodalies (Renfe) e FGC e crea file JSON leggeri per la webapp (data/rail/)."""
import csv, io, json, os, sys, urllib.request, zipfile

RENFE_URL = "https://ssl.renfe.com/ftransit/Fichero_CER_FOMENTO/fomento_transit.zip"
FGC_RECORDS = "https://dadesobertes.fgc.cat/api/explore/v2.1/catalog/datasets/gtfs_zip/records?limit=5"
BBOX = (40.5, 42.9, 0.1, 3.4)   # Catalogna (lat min, lat max, lon min, lon max)
OUT = os.path.join("data", "rail")

def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (barcelona-bus GitHub Action)"})
    return urllib.request.urlopen(req, timeout=300).read()

def rows(z, name):
    if name not in z.namelist():
        return
    with z.open(name) as f:
        yield from csv.DictReader(io.TextIOWrapper(f, encoding="utf-8-sig"))

def hexcol(v):
    v = (v or "").strip().lstrip("#")
    return "#" + v if len(v) == 6 else None

def fgc_zip_url():
    d = json.loads(get(FGC_RECORDS))
    for r in d.get("results", []):
        for v in r.values():
            if isinstance(v, dict) and v.get("url"):
                return v["url"]
    raise RuntimeError("URL GTFS FGC non trovato")

def process(data, use_bbox):
    z = zipfile.ZipFile(io.BytesIO(data))
    stops, names = {}, {}
    for s in rows(z, "stops.txt"):
        names[s["stop_id"].strip()] = s.get("stop_name", "").strip()
        try:
            la, lo = float(s["stop_lat"]), float(s["stop_lon"])
        except (ValueError, KeyError):
            continue
        if use_bbox and not (BBOX[0] <= la <= BBOX[1] and BBOX[2] <= lo <= BBOX[3]):
            continue
        stops[s["stop_id"].strip()] = {"id": s["stop_id"].strip(), "name": s.get("stop_name", "").strip(),
                                       "lat": round(la, 6), "lon": round(lo, 6)}
    trips = {t["trip_id"]: (t["route_id"], (t.get("trip_headsign") or "").strip()) for t in rows(z, "trips.txt")}
    touched, last = set(), {}
    for r in rows(z, "stop_times.txt"):
        tid, sid = r["trip_id"], r["stop_id"].strip()
        if sid in stops:
            touched.add(tid)
        try:
            seq = int(r["stop_sequence"])
        except ValueError:
            continue
        if tid not in last or seq > last[tid][0]:
            last[tid] = (seq, sid)
    out_trips, used_routes = {}, set()
    for tid in touched:
        if tid not in trips:
            continue
        rid, head = trips[tid]
        if not head and tid in last:
            head = names.get(last[tid][1], "")
        out_trips[tid] = [rid, head]
        used_routes.add(rid)
    routes = {}
    for r in rows(z, "routes.txt"):
        if r["route_id"] in used_routes:
            routes[r["route_id"]] = {"n": (r.get("route_short_name") or r.get("route_long_name") or "").strip(),
                                     "c": hexcol(r.get("route_color")), "t": hexcol(r.get("route_text_color"))}
    return {"stations": list(stops.values()), "routes": routes, "trips": out_trips}

def save(name, obj):
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, name), "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, separators=(",", ":"))
    print(f"OK {name}: {len(obj['stations'])} stazioni, {len(obj['routes'])} linee, {len(obj['trips'])} corse")

def main():
    errors = 0
    try:
        save("renfe.json", process(get(RENFE_URL), True))
    except Exception as e:
        errors += 1; print("ERRORE Renfe:", e)
    try:
        save("fgc.json", process(get(fgc_zip_url()), False))
    except Exception as e:
        errors += 1; print("ERRORE FGC:", e)
    if errors == 2:
        sys.exit(1)

if __name__ == "__main__":
    main()
