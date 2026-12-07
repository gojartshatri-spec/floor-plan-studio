"""Mine ResPlan (CC BY 4.0) for apartment templates and room statistics.
Output: templates.json (slicing trees in Floor Plan Studio's format) and stats.json."""
import sys, math, json, collections
sys.path.insert(0, '/home/claude/rp_scripts')
from load import load
import numpy as np
from shapely.geometry import Polygon, MultiPolygon, box
from shapely import affinity

TYPES = {'living': 'living', 'bedroom': 'bed', 'bathroom': 'bath', 'kitchen': 'kitchen', 'storage': 'utility'}
CELL = 0.15  # m

def parts(g):
    if g is None or g.is_empty: return []
    if isinstance(g, Polygon): return [g]
    if isinstance(g, MultiPolygon): return list(g.geoms)
    try: return [x for x in g.geoms if isinstance(x, Polygon)]
    except Exception: return []

def rectness(p):
    r = p.minimum_rotated_rectangle
    return p.area / r.area if r.area else 0

def mrr_dims(p):
    r = p.minimum_rotated_rectangle
    c = list(r.exterior.coords)
    a = math.dist(c[0], c[1]); b = math.dist(c[1], c[2])
    return min(a, b), max(a, b)

def side_of(pt, bb):
    x0, y0, x1, y1 = bb
    d = {'top': abs(pt.y - y0), 'bottom': abs(pt.y - y1), 'left': abs(pt.x - x0), 'right': abs(pt.x - x1)}
    return min(d, key=d.get)

def win_sides(plan, bb, s):
    out = collections.Counter()
    for w in parts(plan.get('window')):
        c = w.centroid; L = max(mrr_dims(w)) * s
        out[side_of(c, bb)] += L
    return out

def orient(plan, s):
    """rotate/flip so the entrance is on the top edge (y=0, corridor side) and scale to metres"""
    inner = plan['inner']; bb = inner.bounds
    fd = plan.get('front_door')
    if fd is None or fd.is_empty: return None
    side = side_of(fd.centroid, bb)
    rot = {'top': 0, 'right': 90, 'bottom': 180, 'left': 270}[side]
    cx, cy = (bb[0] + bb[2]) / 2, (bb[1] + bb[3]) / 2
    def T(g):
        g = affinity.rotate(g, -rot if side in ('right','left') else rot, origin=(cx, cy))
        return g
    # simpler: rotate so that door side maps to top. Shapely rotate is counter-clockwise in a y-up frame;
    # we work in image frame (y down), so test which angle maps the door to the top.
    best = None
    for ang in (0, 90, 180, 270):
        di = affinity.rotate(fd.centroid, ang, origin=(cx, cy)); ii = affinity.rotate(inner, ang, origin=(cx, cy))
        if side_of(di, ii.bounds) == 'top': best = ang; break
    if best is None: return None
    R = lambda g: affinity.scale(affinity.rotate(g, best, origin=(cx, cy)), s, s, origin=(0, 0))
    return R

def raster(inner, rooms, x0, y0, nx, ny):
    lab = np.full((ny, nx), -1, dtype=np.int32)  # -1 outside, -2 hall, k>=0 room index
    xs = x0 + (np.arange(nx) + 0.5) * CELL; ys = y0 + (np.arange(ny) + 0.5) * CELL
    from shapely import contains_xy
    X, Y = np.meshgrid(xs, ys)
    ins = contains_xy(inner, X, Y)
    lab[ins] = -2
    for k, (t, p) in enumerate(rooms):
        m = contains_xy(p.buffer(CELL * 0.6), X, Y) & ins
        lab[m & (lab == -2)] = k
    return lab

def hall_components(lab):
    """split hall cells into connected pieces, numbered from 1000"""
    ny, nx = lab.shape; seen = np.zeros_like(lab, bool); nid = 1000
    for y in range(ny):
        for x in range(nx):
            if lab[y, x] == -2 and not seen[y, x]:
                st = [(y, x)]; seen[y, x] = True; cells = []
                while st:
                    a, b = st.pop(); cells.append((a, b))
                    for da, db in ((1,0),(-1,0),(0,1),(0,-1)):
                        c, d = a + da, b + db
                        if 0 <= c < ny and 0 <= d < nx and lab[c, d] == -2 and not seen[c, d]:
                            seen[c, d] = True; st.append((c, d))
                if len(cells) * CELL * CELL < 0.6:
                    for a, b in cells: lab[a, b] = -3  # tiny slivers: treat as wall/void
                else:
                    for a, b in cells: lab[a, b] = nid
                    nid += 1
    return lab

def majority(block):
    sel = block[block >= 0] if (block >= 0).any() else block
    v, c = np.unique(sel, return_counts=True)
    i = int(np.argmax(c)); return int(v[i]), c[i] / max(1, np.sum(block >= 0) or block.size)

def cut(lab, depth=0):
    """greedy guillotine decomposition; returns nested tree in cells"""
    ny, nx = lab.shape
    lbl, purity = majority(lab)
    if purity >= 0.93 or depth > 9 or (nx * CELL < 1.4 and ny * CELL < 1.4):
        return ('L', lbl, purity, lab.size)
    best = None
    for axis in ('h', 'v'):
        n = ny if axis == 'h' else nx
        for i in range(int(1.0 / CELL), n - int(1.0 / CELL) + 1):
            a = lab[i - 1, :] if axis == 'h' else lab[:, i - 1]
            b = lab[i, :] if axis == 'h' else lab[:, i]
            same = np.mean((a == b) & (a >= 0))  # a room continuing across the cut
            bal = abs(i / n - 0.5)
            sc = same * 3 + bal * 0.15
            if best is None or sc < best[0]: best = (sc, axis, i)
    if best is None: return ('L', lbl, purity, lab.size)
    _, axis, i = best
    if axis == 'h': A, B = lab[:i, :], lab[i:, :]
    else: A, B = lab[:, :i], lab[:, i:]
    return (axis, i / (ny if axis == 'h' else nx), cut(A, depth + 1), cut(B, depth + 1))

def leaves(t):
    if t[0] == 'L': return [t]
    return leaves(t[2]) + leaves(t[3])

def fidelity(t, lab):
    """share of cells whose leaf label equals the true label"""
    def go(t, blk):
        if t[0] == 'L': return int(np.sum(blk == t[1]))
        ax, r = t[0], t[1]
        if ax == 'h':
            i = int(round(r * blk.shape[0])); return go(t[2], blk[:i, :]) + go(t[3], blk[i:, :])
        i = int(round(r * blk.shape[1])); return go(t[2], blk[:, :i]) + go(t[3], blk[:, i:])
    return go(t, lab) / max(1, np.sum(lab > -3))

def main():
    d = load('/home/claude/rp_data/ResPlan.pkl')
    stats = collections.defaultdict(list)
    adj = collections.Counter(); adjN = collections.Counter()
    temps = []; why = collections.Counter()
    for idx, p in enumerate(d):
        inner = p.get('inner'); a = p.get('area') or 0
        if inner is None or inner.is_empty or a <= 0: why['noarea'] += 1; continue
        na = p.get('net_area') or 0
        a = float(na) if na and na > 0 else a * 0.79
        s = math.sqrt(a / inner.area)
        rooms = []
        for k, t in TYPES.items():
            for g in parts(p.get(k)): rooms.append((t, g))
        beds = [r for r in rooms if r[0] == 'bed']; baths = [r for r in rooms if r[0] == 'bath']
        nb = len(beds)
        # ---- statistics over every plan (rooms in m) ----
        for t, g in rooms:
            ar = g.area * s * s; w, l = mrr_dims(g); w *= s; l *= s
            if 0.8 < ar < 80: stats[t].append((round(ar, 2), round(w, 2), round(l / max(w, 0.1), 2), nb))
        # adjacency by shared wall (rooms touching within one wall thickness)
        wd = (p.get('wall_depth') or 4) * 1.3
        for i in (range(len(rooms)) if idx < 5000 else []):
            for j in range(i + 1, len(rooms)):
                ti, tj = sorted((rooms[i][0], rooms[j][0]))
                adjN[(ti, tj)] += 1
                if rooms[i][1].buffer(wd).intersection(rooms[j][1]).area > (wd * wd * 2): adj[(ti, tj)] += 1
        # ---- template candidates: compact single-level apartments ----
        if any(not (p.get(k) is None or p.get(k).is_empty) for k in ('garden', 'parking', 'pool', 'stair')): why['house'] += 1; continue
        if not (22 <= a <= 125): why['size'] += 1; continue
        if nb > 3: why['beds'] += 1; continue
        if len(baths) > max(1, nb): why['baths'] += 1; continue
        if not any(r[0] == 'kitchen' for r in rooms) or not any(r[0] == 'living' for r in rooms): why['nokl'] += 1; continue
        if rectness(inner) < 0.8: why['shape'] += 1; continue
        if any(rectness(g) < 0.72 for _, g in rooms): why['roomshape'] += 1; continue
        R = orient(p, s)
        if R is None: why['nodoor'] += 1; continue
        inn = R(inner); rr = [(t, R(g)) for t, g in rooms]
        # axis alignment
        mrr = inn.minimum_rotated_rectangle; c = list(mrr.exterior.coords)
        ang = abs(math.degrees(math.atan2(c[1][1] - c[0][1], c[1][0] - c[0][0]))) % 90
        if min(ang, 90 - ang) > 2: why['angle'] += 1; continue
        x0, y0, x1, y1 = inn.bounds; W, D = x1 - x0, y1 - y0
        if W < 4.5 or D < 5.5 or D > 14: why['dims'] += 1; continue
        ws = win_sides({'window': R(p.get('window'))} if p.get('window') is not None else {}, inn.bounds, 1)
        tot = sum(ws.values()) or 1
        if ws.get('bottom', 0) / tot < 0.5: why['aspect'] += 1; continue  # light must come from the side opposite the entrance
        nx, ny = int(round(W / CELL)), int(round(D / CELL))
        lab = hall_components(raster(inn, rr, x0, y0, nx, ny))
        tree = cut(lab)
        fid = fidelity(tree, lab)
        lv = leaves(tree)
        if fid < 0.84 or len(lv) > 16: why['fidelity'] += 1; continue
        # every room must survive as at least one leaf
        kept = {l[1] for l in lv}
        if any(k not in kept for k in range(len(rr))): why['lost'] += 1; continue
        temps.append({'id': int(p.get('id', 0)), 'beds': nb, 'baths': len(baths), 'w': round(W, 2), 'd': round(D, 2), 'area': round(a, 1),
                      'fid': round(fid, 3), 'win': {k: round(v / tot, 2) for k, v in ws.items()},
                      'rooms': [(t, round(g.area, 2)) for t, g in rr], 'tree': tree, 'lab_types': {k: rr[k][0] for k in range(len(rr))}})
    print('templates', len(temps), dict(why))
    by = collections.Counter(t['beds'] for t in temps); print('by beds', sorted(by.items()))
    # write raw results
    def ser(t, types):
        if t[0] == 'L':
            k = t[1]; typ = types.get(k, 'hall' if k >= 1000 else 'utility')
            return ['L', typ, k]
        return [t[0], round(t[1], 4), ser(t[2], types), ser(t[3], types)]
    out = [{k: v for k, v in t.items() if k not in ('tree', 'lab_types')} | {'tree': ser(t['tree'], t['lab_types'])} for t in temps]
    json.dump(out, open('/home/claude/rp_out/templates_raw.json', 'w'))
    S = {}
    for t, rows in stats.items():
        A = np.array(rows)
        S[t] = {'n': len(rows), 'area': np.percentile(A[:, 0], [5, 10, 25, 50, 75, 90, 95]).round(2).tolist(),
                'width': np.percentile(A[:, 1], [5, 10, 25, 50, 75, 90, 95]).round(2).tolist(),
                'aspect': np.percentile(A[:, 2], [5, 25, 50, 75, 95]).round(2).tolist()}
    S['adjacency'] = {f'{a}-{b}': round(adj[(a, b)] / adjN[(a, b)], 3) for (a, b) in adjN if adjN[(a, b)] > 200}
    json.dump(S, open('/home/claude/rp_out/stats.json', 'w'), indent=1)
    print(json.dumps(S, indent=1)[:2500])

if __name__ == '__main__':
    main()
