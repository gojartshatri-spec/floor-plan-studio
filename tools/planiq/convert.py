"""Turn mined ResPlan slicing trees into Floor Plan Studio unit templates, keeping only plans that pass
functional checks. Output: rp_out/lib.json (compact trees) and a report."""
import json, collections, math

T = json.load(open('/home/claude/rp_out/templates_raw.json'))
NAMES = {'living': 'Living', 'bed': 'Bedroom', 'bath': 'Bathroom', 'kitchen': 'Kitchen', 'hall': 'Hall', 'utility': 'Store'}

def merge(t):
    if t[0] == 'L': return t
    a, b = merge(t[2]), merge(t[3])
    if a[0] == 'L' and b[0] == 'L' and a[2] == b[2]: return a
    return [t[0], t[1], a, b]

def rects(t, x, y, w, h, out):
    if t[0] == 'L': out.append({'type': t[1], 'k': t[2], 'x': x, 'y': y, 'w': w, 'h': h}); return
    r = t[1]
    if t[0] == 'h': rects(t[2], x, y, w, h * r, out); rects(t[3], x, y + h * r, w, h * (1 - r), out)
    else: rects(t[2], x, y, w * r, h, out); rects(t[3], x + w * r, y, w * (1 - r), h, out)

def shared(a, b):
    e = 1e-6
    if abs(a['x'] + a['w'] - b['x']) < e or abs(b['x'] + b['w'] - a['x']) < e:
        return max(0, min(a['y'] + a['h'], b['y'] + b['h']) - max(a['y'], b['y']))
    if abs(a['y'] + a['h'] - b['y']) < e or abs(b['y'] + b['h'] - a['y']) < e:
        return max(0, min(a['x'] + a['w'], b['x'] + b['w']) - max(a['x'], b['x']))
    return 0

def check(t):
    W, D = t['w'], t['d']
    tree = merge(t['tree']); L = []; rects(tree, 0, 0, W, D, L)
    why = []
    # rooms = groups of leaves with the same k
    rooms = collections.defaultdict(list)
    for i, l in enumerate(L): rooms[l['k']].append(i)
    if any(l['k'] < 0 for l in L): return None, ['void']
    A = lambda ids: sum(L[i]['w'] * L[i]['h'] for i in ids)
    adj = {}
    for i in range(len(L)):
        for j in range(i + 1, len(L)):
            s = shared(L[i], L[j])
            if s > 0.05: adj[(i, j)] = adj[(j, i)] = s
    # a room split into leaves must be connected through its own leaves
    for k, ids in rooms.items():
        if len(ids) > 1:
            seen = {ids[0]}; st = [ids[0]]
            while st:
                a = st.pop()
                for b in ids:
                    if b not in seen and adj.get((a, b), 0) > 0.6: seen.add(b); st.append(b)
            if len(seen) < len(ids): why.append('split-room')
    typ = {k: L[ids[0]]['type'] for k, ids in rooms.items()}
    # room adjacency (max shared edge)
    radj = collections.defaultdict(float)
    for (i, j), s in adj.items():
        a, b = L[i]['k'], L[j]['k']
        if a != b: radj[(a, b)] = max(radj[(a, b)], s)
    nb = lambda k: {b: s for (a, b), s in radj.items() if a == k}
    minw = lambda ids: min(min(L[i]['w'], L[i]['h']) for i in ids)
    circ = {k for k, ty in typ.items() if ty in ('hall', 'living')}
    for k, ids in rooms.items():
        ty = typ[k]; ar = A(ids); mw = minw(ids) if len(ids) == 1 else max(min(L[i]['w'], L[i]['h']) for i in ids)
        facade = any(L[i]['y'] + L[i]['h'] > D - 0.05 for i in ids)
        if ty == 'bed':
            if ar < 7.0 or mw < 2.3: why.append('bed-small')
            if not facade: why.append('bed-no-window')
            if not any(b in circ and s >= 0.9 for b, s in nb(k).items()): why.append('through-bedroom')
        if ty == 'living':
            if ar < 11: why.append('living-small')
            if not facade: why.append('living-no-window')
        if ty == 'kitchen':
            if ar < 4: why.append('kitchen-small')
            if not any(typ[b] == 'living' and s >= 0.9 for b, s in nb(k).items()): why.append('kitchen-not-by-living')
        if ty == 'bath':
            if ar < 2.2 or mw < 1.2: why.append('bath-small')
            ok = [b for b, s in nb(k).items() if s >= 0.85 and (typ[b] in ('hall', 'bed') or (typ[b] == 'living'))]
            if not ok: why.append('bath-no-access')
            if all(typ[b] == 'kitchen' for b, s in nb(k).items() if s >= 0.85): why.append('bath-off-kitchen')
        if ty == 'hall' and mw < 0.95 and ar > 0.6: why.append('hall-narrow')
        if ty == 'utility' and ar > 12: why.append('store-big')
    # entrance: a hall or living leaf must sit on the corridor edge
    if not any(L[i]['y'] < 0.05 and L[i]['type'] in ('hall', 'living') and L[i]['w'] >= 1.0 for i in range(len(L))): why.append('no-entry')
    # the whole unit must be reachable from the entrance through hall/living
    start = [k for k in circ if any(L[i]['y'] < 0.05 for i in rooms[k])]
    seen = set(start); st = list(start)
    while st:
        a = st.pop()
        for b, s in nb(a).items():
            if b not in seen and s >= 0.8:
                seen.add(b)
                if typ[b] in ('hall', 'living'): st.append(b)
    if len(seen) < len(rooms): why.append('unreachable')
    # aspect of habitable rooms
    for k, ids in rooms.items():
        if typ[k] in ('bed', 'living') and len(ids) == 1:
            l = L[ids[0]]; asp = max(l['w'], l['h']) / max(0.1, min(l['w'], l['h']))
            if asp > 2.3: why.append('long-room')
    return (tree, L, rooms, typ), why

out = []; fails = collections.Counter()
for t in T:
    r, why = check(t)
    if why:
        for w in set(why): fails[w] += 1
        continue
    tree, L, rooms, typ = r
    # names
    cnt = collections.Counter(); name = {}
    beds = sorted([k for k in rooms if typ[k] == 'bed'], key=lambda k: -sum(L[i]['w'] * L[i]['h'] for i in rooms[k]))
    for n, k in enumerate(beds): name[k] = 'Master bedroom' if n == 0 and len(beds) > 1 else ('Bedroom' if len(beds) == 1 else 'Bedroom %d' % (n + 1))
    baths = [k for k in rooms if typ[k] == 'bath']
    for n, k in enumerate(baths): name[k] = 'Bathroom' if n == 0 else 'Ensuite' if n == 1 else 'WC'
    for k in rooms:
        if k not in name:
            ty = typ[k]; cnt[ty] += 1; nm = NAMES[ty]
            name[k] = nm if cnt[ty] == 1 else nm + ' %d' % cnt[ty]
    multi = {k for k, ids in rooms.items() if len(ids) > 1}
    def ser(t):
        if t[0] == 'L':
            o = ['L', name[t[2]], t[1]]
            if t[2] in multi: o.append('g%d' % t[2])
            return o
        return [t[0], round(t[1], 4), ser(t[2]), ser(t[3])]
    cat = {0: 'studio', 1: 'b1', 2: 'b2', 3: 'b3'}[t['beds']]
    area = {}
    for k, ids in rooms.items(): area[name[k]] = round(sum(L[i]['w'] * L[i]['h'] for i in ids), 1)
    out.append({'src': t['id'], 'cat': cat, 'w': round(t['w'], 2), 'd': round(t['d'], 2), 'tree': ser(tree), 'areas': area})
print(len(out), collections.Counter(o['cat'] for o in out), fails.most_common())
json.dump(out, open('/home/claude/rp_out/lib.json', 'w'))
for o in out[:3]: print(o['w'], o['d'], o['areas'])
