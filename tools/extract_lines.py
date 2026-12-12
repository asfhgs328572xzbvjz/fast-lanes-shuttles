"""Extract the 9 Fast Lanes shuttle lines (811-815, 861-864) from the MoT GTFS zip:
route geometry, stops, operating days and frequency periods. Writes lines_gtfs.json."""
import csv, io, json, math, sys, zipfile
from collections import defaultdict
from datetime import date, timedelta

ZIP, OUT = sys.argv[1], sys.argv[2]
LINES = {'811', '812', '813', '814', '815', '861', '862', '863', '864'}
z = zipfile.ZipFile(ZIP)

def rows(name):
    with z.open(name) as f:
        yield from csv.DictReader(io.TextIOWrapper(f, encoding='utf-8-sig'))

# routes -> line refs (route_id is the SIRI line_ref)
routes = {}
for r in rows('routes.txt'):
    if r['route_short_name'] in LINES and r['agency_id'] == '39':
        routes[r['route_id']] = r['route_short_name']
print('routes', sorted((v, k) for k, v in routes.items()))

trips = {}
for t in rows('trips.txt'):
    if t['route_id'] in routes:
        trips[t['trip_id']] = t
print('trips', len(trips))

cal = {}
for c in rows('calendar.txt'):
    cal[c['service_id']] = c
need_services = {t['service_id'] for t in trips.values()}

# first departure of every trip + full stop list of each trip (only our trips)
first = {}
seq = defaultdict(list)
for st in rows('stop_times.txt'):
    tid = st['trip_id']
    if tid not in trips:
        continue
    seq[tid].append((int(st['stop_sequence']), st['stop_id'], st['departure_time'], st.get('shape_dist_traveled')))
print('stop_times collected for', len(seq), 'trips')

stops = {}
need_stop_ids = {s[1] for v in seq.values() for s in v}
for s in rows('stops.txt'):
    if s['stop_id'] in need_stop_ids:
        stops[s['stop_id']] = {'code': s['stop_code'], 'name': s['stop_name'], 'lat': float(s['stop_lat']), 'lon': float(s['stop_lon'])}

need_shapes = {t['shape_id'] for t in trips.values() if t['shape_id']}
shapes = defaultdict(list)
for p in rows('shapes.txt'):
    if p['shape_id'] in need_shapes:
        shapes[p['shape_id']].append((int(p['shape_pt_sequence']), float(p['shape_pt_lat']), float(p['shape_pt_lon'])))
print('shapes', {k: len(v) for k, v in shapes.items()})

def hm2min(s):
    h, m, _ = s.split(':')
    return int(h) * 60 + int(m)

def active(service_id, d):
    c = cal[service_id]
    day = ['monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday', 'sunday'][d.weekday()]
    return c[day] == '1' and c['start_date'] <= d.strftime('%Y%m%d') <= c['end_date']

def dp(pts, eps):
    """Douglas-Peucker on (lat, lon), eps in metres."""
    if len(pts) < 3:
        return pts
    lat0 = math.radians(pts[0][0])
    xy = [(p[1] * 111320 * math.cos(lat0), p[0] * 110540) for p in pts]
    keep = [False] * len(pts); keep[0] = keep[-1] = True
    stack = [(0, len(pts) - 1)]
    while stack:
        a, b = stack.pop()
        (ax, ay), (bx, by) = xy[a], xy[b]
        dx, dy = bx - ax, by - ay; L = math.hypot(dx, dy) or 1e-9
        best, bi = 0, None
        for i in range(a + 1, b):
            px, py = xy[i]
            d = abs(dy * px - dx * py + bx * ay - by * ax) / L
            if d > best:
                best, bi = d, i
        if bi is not None and best > eps:
            keep[bi] = True; stack += [(a, bi), (bi, b)]
    return [p for p, k in zip(pts, keep) if k]

# representative weekday = the next Sunday from the GTFS date range
today = date(2026, 12, 13)
week = [today + timedelta(days=i) for i in range(7)]  # Sun..Sat
out = {}
for L in sorted(LINES):
    refs = sorted(r for r, l in routes.items() if l == L)
    ltrips = [t for t in trips.values() if t['route_id'] in refs]
    days = []
    deps_by_day = {}
    for d in week:
        deps = sorted(hm2min(min(seq[t['trip_id']])[2]) for t in ltrips if t['trip_id'] in seq and active(t['service_id'], d))
        deps_by_day[d.strftime('%a')] = deps
        if deps:
            days.append((d.weekday() + 1) % 7)  # 0=Sun
    deps = deps_by_day['Sun']
    # frequency periods: runs of equal headway
    per = []
    for a, b in zip(deps, deps[1:]):
        h = b - a
        if per and per[-1][2] == h and per[-1][1] == a:
            per[-1][1] = b
        else:
            per.append([a, b, h])
    # representative trip: earliest Sunday trip of direction 1 route
    rep = min((t for t in ltrips if t['trip_id'] in seq and active(t['service_id'], week[0])), key=lambda t: (t['route_id'], min(seq[t['trip_id']])[2]))
    st = sorted(seq[rep['trip_id']])
    sh = [(p[1], p[2]) for p in sorted(shapes[rep['shape_id']])]
    out[L] = {
        'refs': [int(r) for r in refs],
        'days': sorted(set(days)),
        'deps_count': {k: len(v) for k, v in deps_by_day.items()},
        'first': deps[0] if deps else None, 'last': deps[-1] if deps else None,
        'per': per,
        'shape_id': rep['shape_id'], 'shape_pts_raw': len(sh),
        'stops': [{'seq': s[0], **stops[s[1]], 'sdt': float(s[3]) if s[3] else None} for s in st],
        'shape': [[round(a, 5), round(b, 5)] for a, b in dp(sh, 3.0)],
        'shapes_differ_between_refs': len({t['shape_id'] for t in ltrips}) > 1,
    }
    o = out[L]
    print(L, 'refs', o['refs'], 'days', o['days'], 'deps', o['deps_count'], 'first', o['first'], 'last', o['last'], 'shape', o['shape_pts_raw'], '->', len(o['shape']), 'stops', len(o['stops']), 'multi-shape', o['shapes_differ_between_refs'])
    print('   per', [(f"{a//60:02d}:{a%60:02d}", f"{b//60:02d}:{b%60:02d}", h) for a, b, h in per])

json.dump(out, open(OUT, 'w', encoding='utf-8'), ensure_ascii=False)
print('written', OUT)
