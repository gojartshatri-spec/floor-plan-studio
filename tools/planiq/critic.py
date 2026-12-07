"""Fit the plan critic on ResPlan (CC BY 4.0): log-normal room-share and proportion models by bedroom count,
plus how often rooms touch and how often a door joins two room types. Output: rp_out/critic.json"""
import sys, math, json, collections
sys.path.insert(0, '/home/claude/rp_scripts')
from load import load
import numpy as np
from shapely.geometry import Polygon, MultiPolygon
from shapely.strtree import STRtree

TYPES = {'living': 'living', 'bedroom': 'bed', 'bathroom': 'bath', 'kitchen': 'kitchen', 'storage': 'utility'}

def parts(g):
    if g is None or g.is_empty: return []
    if isinstance(g, Polygon): return [g]
    try: return [x for x in g.geoms if isinstance(x, Polygon)]
    except Exception: return []

def asp(p):
    r = p.minimum_rotated_rectangle; c = list(r.exterior.coords)
    a = math.dist(c[0], c[1]); b = math.dist(c[1], c[2])
    return max(a, b) / max(1e-6, min(a, b))

d = load('/home/claude/rp_data/ResPlan.pkl')
share = collections.defaultdict(list); aspect = collections.defaultdict(list); hallshare = collections.defaultdict(list)
touch = collections.Counter(); tN = collections.Counter(); door = collections.Counter(); dN = collections.Counter()
count = collections.defaultdict(list)
for p in d:
    inner = p.get('inner')
    if inner is None or inner.is_empty: continue
    rooms = [(t, g) for k, t in TYPES.items() for g in parts(p.get(k)) if g.area > 0]
    nb = sum(1 for t, _ in rooms if t == 'bed')
    if nb < 1 or nb > 4: continue
    if not any(t == 'living' for t, _ in rooms) or not any(t == 'kitchen' for t, _ in rooms): continue
    tot = inner.area
    by = collections.Counter()
    for t, g in rooms: by[t] += g.area
    for t in ('living', 'bed', 'bath', 'kitchen'):
        share[(t, nb)].append(by[t] / tot)
    hallshare[nb].append(max(0.01, (tot - sum(by.values())) / tot))
    count[('bath', nb)].append(sum(1 for t, _ in rooms if t == 'bath'))
    for t, g in rooms: aspect[t].append(asp(g))
    wd = (p.get('wall_depth') or 4) * 1.3
    present = set(t for t, _ in rooms)
    for a in present:
        for b in present:
            if a <= b: tN[(a, b)] += 1; dN[(a, b)] += 1
    seenT = set()
    for i in range(len(rooms)):
        for j in range(i + 1, len(rooms)):
            if rooms[i][1].buffer(wd).intersection(rooms[j][1]).area > wd * wd * 2:
                seenT.add(tuple(sorted((rooms[i][0], rooms[j][0]))))
    for k in seenT: touch[k] += 1
    # doors: which room types a door joins (one room only = the hall / circulation)
    seenD = set()
    for dr in parts(p.get('door')):
        hit = [t for t, g in rooms if g.buffer(wd * 0.8).intersects(dr)]
        if len(hit) >= 2: seenD.add(tuple(sorted(hit[:2])))
        elif len(hit) == 1: seenD.add(tuple(sorted((hit[0], 'hall'))))
    for k in seenD: door[k] += 1
    for a in present: dN[(a, 'hall') if a < 'hall' else ('hall', a)] += 1

def ln(v):
    v = np.log(np.clip(np.array(v), 1e-3, None)); return [round(float(v.mean()), 4), round(float(v.std() + 1e-3), 4), len(v)]
C = {'src': 'ResPlan (Agour et al., CC BY 4.0), %d plans' % len(hallshare[1] + hallshare[2] + hallshare[3] + hallshare[4]),
     'share': {f'{t}{nb}': ln(v) for (t, nb), v in share.items()},
     'hall': {str(nb): ln(v) for nb, v in hallshare.items()},
     'aspect': {t: ln(v) for t, v in aspect.items()},
     'baths': {str(nb): round(float(np.mean(v)), 2) for (t, nb), v in count.items()},
     'touch': {f'{a}-{b}': round(touch[(a, b)] / tN[(a, b)], 3) for (a, b) in tN if tN[(a, b)] > 300 and a != b or (a == b and a == 'bed')},
     'door': {f'{a}-{b}': round(door[(a, b)] / max(1, dN[(a, b)]), 3) for (a, b) in door if dN[(a, b)] > 300}}
json.dump(C, open('/home/claude/rp_out/critic.json', 'w'), indent=0)
print(json.dumps(C)[:3000])
