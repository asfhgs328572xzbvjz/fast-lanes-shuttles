"""Median highway speed per line: from the last report after leaving the P&R lot to the first report at the
first destination stop (buses send nothing on the Ayalon). Uses Open Bus SIRI data for Thu 10.12.2026."""
import json, statistics, sys, urllib.request
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

B = "https://open-bus-stride-api.hasadna.org.il"
G = json.load(open(sys.argv[1], encoding='utf-8'))
HOURS = ['04','05','06','07','08','09','10','11','12','13','14','15','16','17','18']  # UTC

def fetch(args):
    ref, h = args
    u = f"{B}/siri_vehicle_locations/list?siri_routes__line_ref={ref}&recorded_at_time_from=2026-12-10T{h}:00:00Z&recorded_at_time_to=2026-12-10T{h}:59:59Z&limit=15000"
    for _ in range(3):
        try:
            return ref, json.load(urllib.request.urlopen(u, timeout=90))
        except Exception:
            pass
    return ref, []

jobs = [(r, h) for L in G.values() for r in L['refs'] for h in HOURS]
with ThreadPoolExecutor(4) as ex:
    res = list(ex.map(fetch, jobs))

by_ref = defaultdict(list)
for ref, d in res:
    by_ref[ref] += d
out = {}
for L, g in sorted(G.items()):
    s1 = g['stops'][1]['sdt']
    rides = defaultdict(dict)
    for ref in g['refs']:
        for x in by_ref[ref]:
            rides[x['siri_ride__id']][x['recorded_at_time']] = x
    speeds, mins = [], []
    for pts in rides.values():
        pts = sorted(pts.values(), key=lambda x: x['recorded_at_time'])
        T = lambda p: datetime.fromisoformat(p['recorded_at_time']).timestamp()
        lot = [p for p in pts if (p['distance_from_journey_start'] or 0) < 1500]
        b = [p for p in pts if (p['distance_from_journey_start'] or 0) >= s1 - 300]
        st = pts[0].get('siri_ride__scheduled_start_time')
        if not lot or not b or not st:
            continue
        t0 = max(T(lot[-1]), datetime.fromisoformat(st).timestamp())
        d0 = lot[-1]['distance_from_journey_start'] or 0
        dt = T(b[0]) - t0; dd = b[0]['distance_from_journey_start'] - d0
        if 300 < dt < 3600 and dd > 5000:
            speeds.append(dd / dt); mins.append(dt / 60)
    out[L] = {'n': len(speeds), 'speed_kmh': round(statistics.median(speeds) * 3.6, 1) if speeds else None,
              'minutes': round(statistics.median(mins), 1) if mins else None, 'stop1_km': round(s1 / 1000, 1)}
    print(L, out[L])
json.dump(out, open(sys.argv[2], 'w'), indent=1)
