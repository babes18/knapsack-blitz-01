"""Exact 0/1 knapsack solver for the make.fun "0/1 Knapsack Blitz" bounty.

Reads one batch file from MAKEFUN_INPUT_DIR (default /input) -- the only *.in
file there -- and writes one answer line per case to MAKEFUN_OUTPUT_DIR/<id>.out.

Method per case (all exact, stdlib only):
  1. Drop items heavier than W and items of value 0; if everything usable fits,
     the answer is the sum of the values.
  2. Branch-and-bound first: items in value-density order, Dantzig (fractional
     knapsack) upper bound from prefix sums + binary search, exact integer
     arithmetic (the fractional term is rounded up), greedy incumbent, DFS.
     Node budget caps the attempt; on breach fall back to a bound-guaranteed
     method, so the answer stays exact.
  3. Fallback: meet-in-the-middle for n <= 30; otherwise a SWAR packed
     big-integer DP -- over capacities when n*W <= 2,000,000, over values
     (min weight per value) when n*total_value <= 2,000,000.  The DP packs
     one lane per weight/value into a single Python int and does each item's
     transition with a handful of C-level big-int ops; the lane-wise max/min
     uses the classic guard-bit SWAR trick.

Every case of the bounty meets at least one of the four bounds in the rules,
so some exact method above always applies.
"""

import os
from bisect import bisect_right
from itertools import accumulate

# Branch-and-bound attempt budget (nodes). Typical random cases need a few
# hundred nodes; the budget only bites on strongly correlated instances, where
# the SWAR fallback is faster anyway.
NODE_BUDGET = 2500

# The four bounds the rules guarantee per case.
DP_CELL_CAP = 2_000_000


# --------------------------------------------------------------------------
# branch and bound
# --------------------------------------------------------------------------

def branch_and_bound(ws, vs, W, budget=NODE_BUDGET):
    """Exact DFS branch-and-bound. Returns (value, proven): proven is True
    when the search finished; on a node-budget breach (or an unfixed density
    order) it returns the best incumbent found so far with proven False."""
    n = len(ws)
    if n == 0:
        return 0, True
    # Density order (float keys), then exact adjacent fix by cross
    # multiplication: the Dantzig bound is only valid in true density order,
    # and float keys can misorder densities that differ by < 1 ulp.
    dens = [v / w for v, w in zip(vs, ws)]
    order = sorted(range(n), key=dens.__getitem__, reverse=True)
    ws = [ws[i] for i in order]
    vs = [vs[i] for i in order]
    # Greedy incumbent (density order, skip items that do not fit). Feasible
    # in any order, so it is computed before the exact fix below.
    best = 0
    cw = 0
    for i in range(n):
        if cw + ws[i] <= W:
            cw += ws[i]
            best += vs[i]
    for _ in range(2):
        changed = False
        for k in range(n - 1):
            if vs[k] * ws[k + 1] < vs[k + 1] * ws[k]:
                ws[k], ws[k + 1] = ws[k + 1], ws[k]
                vs[k], vs[k + 1] = vs[k + 1], vs[k]
                changed = True
        if not changed:
            break
    else:
        return best, False
    PW = [0] + list(accumulate(ws))
    PV = [0] + list(accumulate(vs))

    stack = [(0, 0, 0)]
    nodes = 0
    while stack:
        lvl, val, wt = stack.pop()
        nodes += 1
        if nodes > budget:
            return best, False
        cap = W - wt
        # Break item: first j >= lvl with PW[j+1] - PW[lvl] > cap.
        j = bisect_right(PW, PW[lvl] + cap, lvl + 1, n + 1) - 1
        if j >= n:
            bound = val + (PV[n] - PV[lvl])
        else:
            rem = cap - (PW[j] - PW[lvl])
            # ceil(vs[j] * rem / ws[j]): exact integer math, rounds the
            # fractional term up, so the bound stays a valid upper bound.
            bound = val + (PV[j] - PV[lvl]) + (vs[j] * rem + ws[j] - 1) // ws[j]
        if bound <= best:
            continue
        if val > best:
            best = val
        if lvl == n:
            continue
        stack.append((lvl + 1, val, wt))  # skip item lvl (popped second)
        if wt + ws[lvl] <= W:
            stack.append((lvl + 1, val + vs[lvl], wt + ws[lvl]))  # take it
    return best, True


# --------------------------------------------------------------------------
# meet in the middle (n <= 30)
# --------------------------------------------------------------------------

def meet_in_the_middle(ws, vs, W):
    """Exact meet-in-the-middle for n <= 30.

    Subsets are packed into single ints (weight in the high bits, value in
    the low bits) so sorting is a C-level int sort; the right half is pruned
    to its Pareto frontier and the left half is swept in decreasing weight,
    so the best right match only moves forward."""
    n = len(ws)
    tot_v = sum(vs)
    VB = tot_v.bit_length()
    VMASK = (1 << VB) - 1
    h = n // 2
    left = [0]
    for i in range(h):
        p = (ws[i] << VB) | vs[i]
        w = ws[i]
        left += [s + p for s in left if (s >> VB) + w <= W]
    right = [0]
    for i in range(h, n):
        p = (ws[i] << VB) | vs[i]
        w = ws[i]
        right += [s + p for s in right if (s >> VB) + w <= W]
    right.sort()
    rw = []
    rv = []
    mv = -1
    for x in right:
        v = x & VMASK
        if v > mv:
            rw.append(x >> VB)
            rv.append(v)
            mv = v
    best = 0
    # Left in decreasing weight => remaining capacity only grows, so the
    # best right index only moves forward.
    left.sort(reverse=True)
    j = -1
    nr = len(rw)
    for x in left:
        w = x >> VB
        v = x & VMASK
        rem = W - w
        while j + 1 < nr and rw[j + 1] <= rem:
            j += 1
        if j >= 0:
            t = v + rv[j]
            if t > best:
                best = t
    return best


# --------------------------------------------------------------------------
# SWAR packed DP (big-int lanes)
# --------------------------------------------------------------------------

_setup_cache = {}


def _swar_setup(lanes, bits):
    """(ALL, H, ONES, REPUNIT) for `lanes` lanes of `bits` bits each.
    H has the guard (top) bit of every lane set; REPUNIT has a 1 in the
    bottom bit of every lane; ONES is a full lane of 1 bits."""
    key = (lanes, bits)
    got = _setup_cache.get(key)
    if got is None:
        ALL = (1 << (lanes * bits)) - 1
        ONES = (1 << bits) - 1
        REPUNIT = ALL // ONES
        H = REPUNIT << (bits - 1)
        got = (ALL, H, ONES, REPUNIT)
        _setup_cache[key] = got
    return got


def swar_cap(ws, vs, W, tot_v):
    """DP over capacities: lane w holds the max value with weight <= w."""
    B = tot_v.bit_length() + 1  # values < 2**(B-1); +1 guard bit
    ALL, H, ONES, REPUNIT = _swar_setup(W + 1, B)
    dp = 0
    Bm1 = B - 1
    for wt, val in zip(ws, vs):
        # cand[w] = dp[w-wt] + val for w >= wt, else 0.
        cand = ((dp + val * REPUNIT) << (wt * B)) & ALL
        # Lane-wise max via the guard-bit trick.
        t = (dp | H) - cand
        m = ((t & H) >> Bm1) * ONES
        dp = (dp & m) | (cand & ~m)
    return (dp >> (W * B)) & ONES


def swar_val(ws, vs, W, tot_w, tot_v):
    """DP over values: lane v holds the min weight for value v (INF if none).
    Answer is the largest v whose lane weight is <= W."""
    # +2 guard bits: lane values reach INF + max weight during transitions,
    # which must stay below 2**(B-1) so no lane carries into the next.
    B = (tot_w + 1).bit_length() + 2
    ALL, H, ONES, REPUNIT = _swar_setup(tot_v + 1, B)
    INF = tot_w + 1
    dp = INF * (REPUNIT - 1)  # lane 0 = 0, every other lane = INF
    INFREP = INF * REPUNIT
    Bm1 = B - 1
    lowinf = {}  # val -> INF in lanes < val, 0 elsewhere (cached per val)
    for wt, val in zip(ws, vs):
        li = lowinf.get(val)
        if li is None:
            li = INFREP & ((1 << (val * B)) - 1)
            lowinf[val] = li
        # cand[v] = dp[v-val] + wt for v >= val, INF below val.
        cand = (((dp + wt * REPUNIT) << (val * B)) & ALL) | li
        # Lane-wise min via the guard-bit trick.
        t = (cand | H) - dp
        m = ((t & H) >> Bm1) * ONES
        dp = (dp & m) | (cand & ~m)
    # Lanes with weight <= W: guard-bit test against W+1 in every lane.
    u = (dp | H) - (W + 1) * REPUNIT
    g = (u & H) >> Bm1  # 1 bit at each lane start whose weight > W
    good = REPUNIT & ~g  # 1 bit at each lane start whose weight <= W
    return (good.bit_length() - 1) // B


# --------------------------------------------------------------------------
# per-case dispatch
# --------------------------------------------------------------------------

def solve_case(ws, vs, W, tot_w, tot_v):
    n = len(ws)
    # Weight-class reduction: for capacity W, any solution takes at most
    # W//w items of weight w, so per weight class only the W//w most
    # valuable items can matter (exchange argument). Applies when the item
    # count dwarfs the capacity (many items share few weights).
    if n > 600 and W <= 5000:
        by_w = {}
        for w, v in zip(ws, vs):
            if w in by_w:
                by_w[w].append(v)
            else:
                by_w[w] = [v]
        kept = 0
        for w, vals in by_w.items():
            k = W // w
            kept += len(vals) if len(vals) < k else k
        if kept < n // 2:
            nws = []
            nvs = []
            for w, vals in by_w.items():
                k = W // w
                if len(vals) > k:
                    vals.sort(reverse=True)
                    vals = vals[:k]
                nws.extend([w] * len(vals))
                nvs.extend(vals)
            ws, vs = nws, nvs
            n = len(ws)
            tot_w = sum(ws)
            tot_v = sum(vs)
            if tot_w <= W:
                return tot_v
    # Tiny cases: meet-in-the-middle beats the branch-and-bound setup cost.
    if n <= 12:
        return meet_in_the_middle(ws, vs, W)
    # Large cases where only the value DP applies: branch-and-bound trees
    # explode on tiny-value instances (measured 500+ ms), the SWAR value
    # DP is the fast exact method, so skip the attempt.
    if n >= 200 and n * W > DP_CELL_CAP and n * tot_v <= DP_CELL_CAP:
        return swar_val(ws, vs, W, tot_w, tot_v)
    ans, proven = branch_and_bound(ws, vs, W)
    if proven:
        return ans
    if n <= 30:
        return meet_in_the_middle(ws, vs, W)
    if n * W <= DP_CELL_CAP:
        return swar_cap(ws, vs, W, tot_v)
    if n * tot_v <= DP_CELL_CAP:
        return swar_val(ws, vs, W, tot_w, tot_v)
    # Unreachable under the rules' four bounds; last resort is a long B&B
    # run, returning its best incumbent rather than crashing.
    ans, _proven = branch_and_bound(ws, vs, W, budget=200_000)
    return ans


def solve_all(data):
    """data: flat list of ints. Returns the list of answers."""
    p = 0
    T = data[p]
    p += 1
    out = []
    for _ in range(T):
        n = data[p]
        W = data[p + 1]
        p += 2
        if n == 0 or W == 0:
            p += 2 * n
            out.append(0)
            continue
        ws = data[p:p + 2 * n:2]
        vs = data[p + 1:p + 2 * n:2]
        p += 2 * n
        if max(ws) <= W:
            uw, uv = ws, vs
        else:
            uw = []
            uv = []
            for w, v in zip(ws, vs):
                if w <= W:
                    uw.append(w)
                    uv.append(v)
        tot_w = sum(uw)
        tot_v = sum(uv)
        if tot_w <= W:
            out.append(tot_v)
            continue
        if 0 in uv:
            uw = [w for w, v in zip(uw, uv) if v > 0]
            uv = [v for v in uv if v > 0]
            if not uv:
                out.append(0)
                continue
            tot_w = sum(uw)
            tot_v = sum(uv)
            if tot_w <= W:
                out.append(tot_v)
                continue
        out.append(solve_case(uw, uv, W, tot_w, tot_v))
    return out


def main():
    in_dir = os.environ.get("MAKEFUN_INPUT_DIR", "/input")
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR", "/output")
    names = sorted(os.listdir(in_dir))
    in_name = next(nm for nm in names if nm.endswith(".in"))
    case_id = in_name[:-3]
    with open(os.path.join(in_dir, in_name), "rb") as f:
        data = list(map(int, f.read().split()))
    answers = solve_all(data)
    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, case_id + ".out"), "w") as f:
        f.write("\n".join(map(str, answers)) + "\n")


if __name__ == "__main__":
    main()
