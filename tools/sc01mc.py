#!/usr/bin/env python3
"""sc01mc.py: the data the MC-10's SC-01 control logic (src/sc01ctl.asm)
needs, as columns of at most 224 bytes (one fits a page routine's free
tail, $xx20-$xxFF, in SPEAK's player): the phoneme ROM's fields, the
registers' coordinate tables, the codebook entries' coordinates and
settings, and a k-d tree over each class (voiced, noisy) for the nearest
entry.  Also kdsearch(): the tree searched as the 6803 does, for checking.

  python3 tools/sc01mc.py flat ORG OUT.inc      the columns one after another from ORG (-: where they're included)
  python3 tools/sc01mc.py tails OUT.inc         one a page tail, $6020, $6120, ...

Public domain (Unlicense)."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sc01ctl as c                                 # noqa: E402

COL = 224                       # (a page tail's bytes)
LEAF = 4                        # (the most entries a k-d tree leaf holds)
# (the coordinate order of the partial distance: the widest first, so a far entry is given up soonest)
ORDER = (0, 3, 1, 2, 4, 5, 6)


def kdtree(ids, coord):
    """preorder nodes: ("leaf", [ids]) or ("node", dim, value, left, right)"""
    if len(ids) <= LEAF:
        return ("leaf", ids)
    j = max(range(7), key=lambda d: max(coord[i][d] for i in ids) - min(coord[i][d] for i in ids))
    ids = sorted(ids, key=lambda i: (coord[i][j], i))
    m = len(ids) // 2
    return ("node", j, coord[ids[m]][j], kdtree(ids[:m], coord), kdtree(ids[m:], coord))


def flatten(tree):
    """the tree as arrays: per node dim (bit 7: a leaf; then its count), value (the split, or the
    leaf's first index in the leaf list), right (the right child's node index; the left is the next)"""
    dims, vals, rights, leaves = [], [], [], []

    def go(t):
        n = len(dims)
        dims.append(0); vals.append(0); rights.append(0)
        if t[0] == "leaf":
            dims[n] = 0x80 | len(t[1])
            vals[n] = len(leaves)
            leaves.extend(t[1])
        else:
            _, j, v, l, r = t
            dims[n], vals[n] = j, v
            go(l)
            rights[n] = len(dims)
            go(r)
    go(tree)
    return dims, vals, rights, leaves


def leafrows(leaves_by_node, coord):
    """each leaf's entries as rows of 8 bytes (the entry, its seven
    coordinates), packed into blocks of at most COL bytes, no leaf split:
    [[bytes]] and each leaf node's (block, offset)"""
    blocks, where = [[]], {}
    for n, ids in leaves_by_node:
        rows = sum(([i] + coord[i] for i in ids), [])
        if len(blocks[-1]) + len(rows) > COL:
            blocks.append([])
        where[n] = (len(blocks) - 1, len(blocks[-1]))
        blocks[-1].extend(rows)
    return blocks, where


def data():
    """[(label, bytes)] and the trees' roots"""
    R = c.rom()
    ents, tabs = c.codebook()
    coord = [[tabs[j][e[j]] for j in range(7)] for e in ents]
    cols = []
    names = ("f1", "va", "f2", "fc", "f2q", "f3", "fa", "cld", "vd", "clo", "dur")
    # (the phoneme ROM: targets in the control logic's register order va fa fc f1 f2 f2q f3)
    order = ("va", "fa", "fc", "f1", "f2", "f2q", "f3")
    for k in order:
        cols.append((f"v_p{k}", [R[p][names.index(k)] for p in range(64)]))
    cols.append(("v_pcld", [R[p][7] for p in range(64)]))
    cols.append(("v_pvd", [R[p][8] for p in range(64)]))
    cols.append(("v_pclo", [R[p][9] for p in range(64)]))
    D = [(R[p][10] << 2) | 1 for p in range(64)]
    cols.append(("v_pdh", [d >> 8 for d in D]))
    cols.append(("v_pdl", [d & 255 for d in D]))
    cols.append(("v_ppause", [1 if p in (0x03, 0x3E) else 0 for p in range(64)]))
    # (the registers' coordinates)
    for j, k in enumerate(order):
        cols.append((f"v_t{k}", list(tabs[j])))
    # (the entries' settings: a commit's registers become its entry's; their coordinates are in the tree's rows)
    for j, k in enumerate(order):
        cols.append((f"v_s{k}", [e[j] for e in ents]))
    # (the trees: one per class; a leaf's entries as rows, kdlh/kdll its rows' address (filled in
    # when placed: the blocks' labels), kdval its split value or its count)
    roots = {}
    allc = {"dim": [], "val": [], "right": []}
    leaves_by_node = []
    for cls, noisy in (("v", False), ("n", True)):
        ids = [i for i, e in enumerate(ents) if (e[1] > 0) == noisy]
        dims, vals, rights, leaves = flatten(kdtree(ids, coord))
        base = len(allc["dim"])
        roots[cls] = base
        for n, (d, v) in enumerate(zip(dims, vals)):
            if d & 0x80:
                leaves_by_node.append((base + n, leaves[v:v + (d & 0x7F)]))
        allc["dim"] += dims
        allc["val"] += [d & 0x7F if d & 0x80 else v for d, v in zip(dims, vals)]
        allc["right"] += [r + base for r in rights]
    blocks, where = leafrows(leaves_by_node, coord)
    for k in ("dim", "val", "right"):
        cols.append((f"v_kd{k}", allc[k]))
    for b, rows in enumerate(blocks):
        cols.append((f"v_kdrows{b}", rows))
    # (the leaves' row addresses: symbolic, v_kdrowsB+offset; inner nodes 0)
    ptr = [f"v_kdrows{where[n][0]}+{where[n][1]}" if n in where else "0" for n in range(len(allc["dim"]))]
    cols.append(("v_kdlh", [("hi", x) for x in ptr]))
    cols.append(("v_kdll", [("lo", x) for x in ptr]))
    # (the update counter's steps to its next event: 0, 16, 32 (fa fc va) or 40 (the formants))
    cols.append(("v_ucstep", [min(((t - u - 1) % 0x30) + 1 for t in (0, 16, 32, 40)) for u in range(0x30)]))
    for lab, b in cols:
        assert len(b) <= COL and all(isinstance(v, tuple) or 0 <= v < 256 for v in b), (lab, len(b))
    return cols, roots, len(ents)


def kdsearch(q, noisy, cols, roots):
    """the tree searched as src/sc01ctl.asm does (an explicit stack: the
    far side pushed with its bound), ties to the lower entry: the entry"""
    C = dict(cols)
    rows = {lab: b for lab, b in cols if lab.startswith("v_kdrows")}

    def leaf_entries(n):
        lab, off = C["v_kdlh"][n][1].split("+")
        r = rows[lab]
        return [r[int(off) + 8 * k: int(off) + 8 * k + 8] for k in range(C["v_kdval"][n])]
    best, bd = None, None
    stack = [(roots["n" if noisy else "v"], 0)]
    while stack:
        n, lb = stack.pop()
        while True:
            if bd is not None and lb > bd:   # (not >=: an entry as near but lower wins the tie)
                break
            d = C["v_kddim"][n]
            if d & 0x80:
                for row in leaf_entries(n):
                    i, s = row[0], 0
                    for j in ORDER:
                        s += (q[j] - row[1 + j]) ** 2
                        if bd is not None and s > bd:
                            break
                    if bd is None or s < bd or (s == bd and i < best):
                        best, bd = i, s
                break
            diff = q[d] - C["v_kdval"][n]
            if diff < 0:
                near_, far_ = n + 1, C["v_kdright"][n]
            else:
                near_, far_ = C["v_kdright"][n], n + 1
            stack.append((far_, max(lb, diff * diff)))
            n = near_
    return best


def asm(cols, roots, n, place, org=None):
    L = ["; sc01data.inc: made by tools/sc01mc.py (don't edit): the SC-01 control logic's tables",
         f"V_NENT          equ     {n}",
         f"V_ROOTV         equ     {roots['v']}          ; (the voiced tree's root node)",
         f"V_ROOTN         equ     {roots['n']}          ; (the noisy tree's)"]
    if place == "flat" and org is not None:
        L.append(f"                org     ${org:04X}")
    for i, (lab, b) in enumerate(cols):
        if place == "tails":
            L.append(f"                org     ${0x6020 + i * 0x100:04X}")
        L.append(f"{lab}:")
        for k in range(0, len(b), 16):
            L.append("                fcb     " + ",".join((f"(({v[1]})>>8)" if v[0] == "hi" else f"(({v[1]})&255)")
                                                         if isinstance(v, tuple) else f"${v:02X}" for v in b[k:k + 16]))
    return "\n".join(L) + "\n"


def main():
    cols, roots, n = data()
    if sys.argv[1] == "flat":
        out = asm(cols, roots, n, "flat", None if sys.argv[2] == "-" else int(sys.argv[2], 16))
        path = sys.argv[3]
    else:
        assert len(cols) <= 64, f"sc01mc: {len(cols)} columns, 64 page tails"
        out = asm(cols, roots, n, "tails")
        path = sys.argv[2]
    open(path, "w").write(out)
    print(f"sc01mc: {len(cols)} columns, {sum(len(b) for _, b in cols)} bytes", file=sys.stderr)


if __name__ == "__main__":
    main()
