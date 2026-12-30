"""Scarica gli orari statici Rodalies (Renfe) e FGC e crea file JSON leggeri per la webapp (data/rail/)."""
import csv, io, json, os, sys, urllib.request, zipfile

RENFE_URL = "https://ssl.renfe.com/ftransit/Fichero_CER_FOMENTO/fomento_transit.zip"
FGC_RECORDS = "https://dadesobertes.fgc.cat/api/explore/v2.1/catalog/datasets/gtfs_zip/records?limit=50"
BBOX = (40.5, 42.9, 0.1, 3.4)   # Catalogna (lat min, lat max, lon min, lon max)
OUT = os.path.join("data", "rail")

def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (barcelona-bus GitHub Action)"})
    return urllib.request.urlopen(req, timeout=300).read()

def rows(z, name):
    if name not in z.namelist():
        return
    with z.open(name) as f:
        for r in csv.DictReader(io.TextIOWrapper(f, encoding="utf-8-sig")):
            # Renfe usa intestazioni/valori con spazi: li ripuliamo
            yield {(k or "").strip(): (v or "").strip() for k, v in r.items()}

def hexcol(v):
    v = (v or "").strip().lstrip("#")
    return "#" + v if len(v) == 6 else None

FGC_API = "https://dadesobertes.fgc.cat/api/explore/v2.1/catalog/datasets/gtfs_zip"

def collect_urls(obj, out):
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k in ("url", "href") and isinstance(v, str) and v.startswith("http"):
                out.append(v)
            else:
                collect_urls(v, out)
    elif isinstance(obj, list):
        for v in obj:
            collect_urls(v, out)

def fgc_zip():
    """Prova tutti i link del dataset gtfs_zip finche' trova un vero file ZIP."""
    urls = []
    for src in (FGC_RECORDS, FGC_API + "/attachments", FGC_API):
        try:
            collect_urls(json.loads(get(src)), urls)
        except Exception as e:
            print("  avviso FGC:", src, e)
    seen, parts = set(), {}
    for u in urls:
        if u in seen or "/catalog/datasets?" in u:
            continue
        seen.add(u)
        try:
            data = get(u)
        except Exception as e:
            print("  link FGC non scaricabile:", u, e); continue
        if data[:2] == b"PK":
            print("  ZIP FGC trovato:", u, len(data), "byte")
            return data
        # FGC pubblica i file GTFS separati: li riconosco dall'intestazione
        head = data[:300].decode("utf-8-sig", "ignore").split("\n")[0].replace(" ", "")
        cols = set(head.split(","))
        name = ("stop_times.txt" if {"trip_id", "stop_id", "stop_sequence"} <= cols else
                "trips.txt" if {"trip_id", "route_id", "service_id"} <= cols else
                "stops.txt" if {"stop_id", "stop_lat", "stop_lon"} <= cols else
                "routes.txt" if {"route_id", "route_short_name"} <= cols or {"route_id", "route_type"} <= cols else None)
        if name and name not in parts:
            parts[name] = data
            print("  file FGC:", name, len(data), "byte")
    if {"stops.txt", "trips.txt", "stop_times.txt", "routes.txt"} <= set(parts):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            for n, d in parts.items():
                z.writestr(n, d)
        return buf.getvalue()
    print("  file FGC trovati:", sorted(parts))
    raise RuntimeError("nessun file ZIP trovato fra %d link" % len(seen))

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
    touched, first, last = set(), {}, {}
    for r in rows(z, "stop_times.txt"):
        tid, sid = r["trip_id"], r["stop_id"].strip()
        if sid in stops:
            touched.add(tid)
        try:
            seq = int(r.get("stop_sequence", ""))
        except ValueError:
            continue
        if tid not in first or seq < first[tid][0]:
            first[tid] = (seq, sid)
        if tid not in last or seq > last[tid][0]:
            last[tid] = (seq, sid)
    out_trips, used_routes = {}, set()
    for tid in touched:
        if tid not in trips:
            continue
        rid, head = trips[tid]
        if not head and tid in last:
            head = names.get(last[tid][1], "")
        origin = names.get(first[tid][1], "") if tid in first else ""
        out_trips[tid] = [rid, head, origin]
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
        save("fgc.json", process(fgc_zip(), False))
    except Exception as e:
        errors += 1; print("ERRORE FGC:", e)
    if errors == 2:
        sys.exit(1)

if __name__ == "__main__":
    main()
