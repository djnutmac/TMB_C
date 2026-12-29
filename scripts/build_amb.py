"""Scarica il GTFS AMB e crea piccoli file JSON per la webapp (data/amb/)."""
import csv, io, json, os, sys, urllib.request, zipfile
from collections import defaultdict

URL = os.environ.get("AMB_GTFS_URL", "https://www.ambmobilitat.cat/OpenData/google_transit.zip")
OUT = os.path.join("data", "amb")
MAX_SHAPE_POINTS = 500

def read(z, name):
    if name not in z.namelist():
        return []
    with z.open(name) as f:
        return list(csv.DictReader(io.TextIOWrapper(f, encoding="utf-8-sig")))

def iter_rows(z, name):
    with z.open(name) as f:
        yield from csv.DictReader(io.TextIOWrapper(f, encoding="utf-8-sig"))

def hexcol(v):
    v = (v or "").strip().lstrip("#")
    return "#" + v if len(v) == 6 else None

def main():
    src = sys.argv[1] if len(sys.argv) > 1 else None
    if src:
        data = open(src, "rb").read()
    else:
        print("Download:", URL)
        req = urllib.request.Request(URL, headers={"User-Agent": "Mozilla/5.0 (barcelona-bus GitHub Action)"})
        data = urllib.request.urlopen(req, timeout=180).read()
    z = zipfile.ZipFile(io.BytesIO(data))

    stops = {s["stop_id"]: s for s in read(z, "stops.txt")}
    routes = read(z, "routes.txt")
    trips = read(z, "trips.txt")
    trip_by_id = {t["trip_id"]: t for t in trips}

    # conteggio fermate per corsa
    trip_stops = defaultdict(list)
    for r in iter_rows(z, "stop_times.txt"):
        if r["trip_id"] in trip_by_id:
            trip_stops[r["trip_id"]].append((int(r["stop_sequence"]), r["stop_id"]))

    # per ogni linea e direzione: la corsa con più fermate
    best = {}
    for t in trips:
        n = len(trip_stops.get(t["trip_id"], []))
        if not n:
            continue
        d = t.get("direction_id", "").strip() or t.get("trip_headsign", "")
        key = (t["route_id"], d)
        if key not in best or n > best[key][0]:
            best[key] = (n, t)

    needed_shapes = {t.get("shape_id") for _, t in best.values() if t.get("shape_id")}
    shapes = defaultdict(list)
    if "shapes.txt" in z.namelist():
        for r in iter_rows(z, "shapes.txt"):
            if r["shape_id"] in needed_shapes:
                shapes[r["shape_id"]].append((int(r["shape_pt_sequence"]), round(float(r["shape_pt_lat"]), 5), round(float(r["shape_pt_lon"]), 5)))

    os.makedirs(OUT, exist_ok=True)
    for f in os.listdir(OUT):
        os.remove(os.path.join(OUT, f))

    lines = []
    for rt in routes:
        rid = rt["route_id"]
        dirs = sorted([(k[1], v) for k, v in best.items() if k[0] == rid], key=lambda x: -x[1][0])[:2]
        if not dirs:
            continue
        out_dirs = []
        for _, (n, t) in sorted(dirs, key=lambda x: x[0]):
            seq = [sid for _, sid in sorted(trip_stops[t["trip_id"]])]
            st = []
            for sid in seq:
                s = stops.get(sid)
                if not s:
                    continue
                st.append({"id": sid, "code": (s.get("stop_code") or "").strip(), "name": s.get("stop_name", ""),
                           "lat": round(float(s["stop_lat"]), 6), "lon": round(float(s["stop_lon"]), 6)})
            shp = [[la, lo] for _, la, lo in sorted(shapes.get(t.get("shape_id"), []))]
            if len(shp) > MAX_SHAPE_POINTS:
                step = len(shp) / MAX_SHAPE_POINTS
                shp = [shp[int(i * step)] for i in range(MAX_SHAPE_POINTS)] + [shp[-1]]
            out_dirs.append({"headsign": t.get("trip_headsign") or (st[-1]["name"] if st else ""), "stops": st, "shape": shp})
        name = (rt.get("route_short_name") or rt.get("route_long_name") or rid).strip()
        lines.append({"id": rid, "name": name, "desc": rt.get("route_long_name", ""),
                      "color": hexcol(rt.get("route_color")), "text": hexcol(rt.get("route_text_color")),
                      "dirs": [d["headsign"] for d in out_dirs]})
        safe = "".join(c if c.isalnum() or c in "-_" else "_" for c in rid)
        with open(os.path.join(OUT, f"line_{safe}.json"), "w", encoding="utf-8") as f:
            json.dump({"id": rid, "dirs": out_dirs}, f, ensure_ascii=False, separators=(",", ":"))
        lines[-1]["file"] = f"line_{safe}.json"

    with open(os.path.join(OUT, "lines.json"), "w", encoding="utf-8") as f:
        json.dump({"source": URL, "lines": lines}, f, ensure_ascii=False, separators=(",", ":"))
    print(f"OK: {len(lines)} linee AMB scritte in {OUT}")

if __name__ == "__main__":
    main()
