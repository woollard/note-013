"""Exact statistics used by the standalone verifiers (standard library only)."""
from math import comb


def pmf(k, n, p):
    return comb(n, k) * p ** k * (1 - p) ** (n - k)


def sf(k, n, p):
    """P(X >= k)."""
    return sum(pmf(i, n, p) for i in range(max(k, 0), n + 1))


def cdf(k, n, p):
    return sum(pmf(i, n, p) for i in range(0, k + 1))


def clopper_pearson(k, n, alpha=0.05):
    """Exact two-sided interval (bisection)."""
    def bis(f, lo=0.0, hi=1.0):
        for _ in range(80):
            mid = (lo + hi) / 2
            if f(mid):
                hi = mid
            else:
                lo = mid
        return (lo + hi) / 2
    lo = 0.0 if k == 0 else bis(lambda p: sf(k, n, p) >= alpha / 2)
    hi = 1.0 if k == n else bis(lambda p: cdf(k, n, p) <= alpha / 2)
    return [round(lo, 4), round(hi, 4)]


def sign_test(b, m):
    """Exact two-sided binomial (McNemar) p on b of m discordant pairs."""
    if m == 0:
        return 1.0
    lo = min(b, m - b)
    return min(1.0, 2 * sum(pmf(i, m, 0.5) for i in range(lo + 1)))


def holm(pvals, alpha=0.05):
    """Returns (reject list, Holm-adjusted p list)."""
    m = len(pvals)
    order = sorted(range(m), key=lambda i: pvals[i])
    rej, adj, running, stop = [False] * m, [None] * m, 0.0, False
    for j, i in enumerate(order):
        a = min(1.0, (m - j) * pvals[i])
        running = max(running, a)
        adj[i] = running
        if not stop and pvals[i] <= alpha / (m - j):
            rej[i] = True
        else:
            stop = True
    return rej, adj
