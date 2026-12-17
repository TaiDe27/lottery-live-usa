/* Simulated-annealing improver for lottery wheels (covering designs), used by build_wheels.py.
 *
 * Lines are 64-bit masks, so pools of up to 63 numbers.
 * Usage: cover_sa v k t m seconds seed [t0 cool tmin stuck maxiter]  < initial_lines  > best_lines
 * stdin: one line per ticket, each a bitmask (decimal) of its k pool positions; may be empty.
 * stdout: the smallest fully covering set of lines found, same format.
 *
 * A line L covers an m-subset S of the pool when |L & S| >= t. Starting from the given lines (or a
 * sampled greedy cover when none are given), it repeatedly drops one line and anneals the rest
 * (Nurmela-Ostergard style moves: swap one number of a line toward a random uncovered m-set) until
 * the smaller set covers everything again, keeping the best full cover found within the time budget.
 * The caller re-verifies the result exhaustively; nothing printed here is trusted on its own.
 */
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

static int V, K, T, M, NS;
static uint64_t *ms;      /* all m-subsets as bitmasks */
static int **byel;        /* byel[x] = indices of m-subsets containing x */
static int *byel_n;
static int *cov;          /* number of current lines covering each m-subset */
static int *unc, *upos, nunc;  /* uncovered list with positions */

static uint64_t rs;
static double T0 = 0.8, COOL = 0.99999, TMIN = 0.25;
static long STUCK = 2000000, MAXITER = 20000000;
static inline uint64_t rnd(void) { rs ^= rs << 13; rs ^= rs >> 7; rs ^= rs << 17; return rs; }
static inline int rint_(int n) { return (int)(rnd() % (uint64_t)n); }
static inline double rdbl(void) { return (rnd() >> 11) * (1.0 / 9007199254740992.0); }
static inline int covers(uint64_t L, uint64_t S) { return __builtin_popcountll(L & S) >= T; }

static double now(void) { struct timespec ts; clock_gettime(CLOCK_MONOTONIC, &ts); return ts.tv_sec + ts.tv_nsec * 1e-9; }

static void unc_add(int s) { upos[s] = nunc; unc[nunc++] = s; }
static void unc_del(int s) { int p = upos[s], last = unc[--nunc]; unc[p] = last; upos[last] = p; upos[s] = -1; }

static void load(uint64_t *lines, int n) {
  memset(cov, 0, sizeof(int) * NS);
  nunc = 0;
  for (int s = 0; s < NS; s++) {
    for (int i = 0; i < n; i++) if (covers(lines[i], ms[s])) cov[s]++;
    upos[s] = -1;
    if (!cov[s]) unc_add(s);
  }
}

static void addline(uint64_t L, int sign) {
  for (int s = 0; s < NS; s++) if (covers(L, ms[s])) {
    if (sign > 0) { if (cov[s]++ == 0) unc_del(s); }
    else { if (--cov[s] == 0) unc_add(s); }
  }
}

/* Change in uncovered count when one line goes from L to L2 = L - a + b. */
static int delta(uint64_t L, uint64_t L2, int a, int b) {
  int d = 0;
  uint64_t ab = (1ull << a) | (1ull << b);
  for (int pass = 0; pass < 2; pass++) {
    int x = pass ? b : a;
    for (int j = 0; j < byel_n[x]; j++) {
      int s = byel[x][j];
      if (pass && (ms[s] & (1ull << a))) continue; /* already seen in pass 0 */
      (void)ab;
      int o = covers(L, ms[s]), n = covers(L2, ms[s]);
      if (o && !n && cov[s] == 1) d++;
      else if (!o && n && cov[s] == 0) d--;
    }
  }
  return d;
}

static void apply(uint64_t L, uint64_t L2, int a, int b) {
  for (int pass = 0; pass < 2; pass++) {
    int x = pass ? b : a;
    for (int j = 0; j < byel_n[x]; j++) {
      int s = byel[x][j];
      if (pass && (ms[s] & (1ull << a))) continue;
      int o = covers(L, ms[s]), n = covers(L2, ms[s]);
      if (o && !n) { if (--cov[s] == 0) unc_add(s); }
      else if (!o && n) { if (cov[s]++ == 0) unc_del(s); }
    }
  }
}

static int pick_bit(uint64_t mask) { /* uniformly random set bit */
  int c = __builtin_popcountll(mask), r = rint_(c);
  while (r--) mask &= mask - 1;
  return __builtin_ctzll(mask);
}

/* Anneal n lines toward zero uncovered; returns 1 on success. */
static int anneal(uint64_t *lines, int n, long maxiter, double deadline) {
  load(lines, n);
  double temp = T0;
  int best = nunc;
  long since = 0;
  for (long it = 0; it < maxiter && nunc; it++) {
    if ((it & 1023) == 0 && now() > deadline) return 0;
    uint64_t U = ms[unc[rint_(nunc)]];
    /* Nurmela-Ostergard neighbourhood: move a line that already shares the most numbers with U
       (t-1 at best), so a single swap makes it cover U. */
    int i = 0, bo = -1, ties = 0;
    for (int j = 0; j < n; j++) {
      int o = __builtin_popcountll(lines[j] & U);
      if (o > bo) { bo = o; i = j; ties = 1; }
      else if (o == bo && rint_(++ties) == 0) i = j;
    }
    uint64_t L = lines[i];
    int a = pick_bit(L & ~U), b = pick_bit(U & ~L);
    uint64_t L2 = (L & ~(1ull << a)) | (1ull << b);
    int d = delta(L, L2, a, b);
    if (d <= 0 || rdbl() < exp(-d / temp)) { apply(L, L2, a, b); lines[i] = L2; }
    temp *= COOL;
    if (temp < TMIN) temp = TMIN;
    if (nunc < best) { best = nunc; since = 0; }
    else if (++since > STUCK) { temp = T0; since = 0; best = nunc; } /* reheat when stuck */
  }
  return nunc == 0;
}

static uint64_t randline(void) {
  uint64_t L = 0;
  while (__builtin_popcountll(L) < K) L |= 1ull << rint_(V);
  return L;
}

/* Sampled greedy cover, for tables too large for the exhaustive Python greedy. */
static int greedy(uint64_t *lines, int cap) {
  int n = 0;
  load(lines, 0);
  while (nunc && n < cap) {
    uint64_t bestL = 0; int bestg = -1;
    for (int c = 0; c < 400; c++) {
      uint64_t U = ms[unc[rint_(nunc)]], L = U;
      /* start from a line covering U: take K elements, preferring those in U */
      while (__builtin_popcountll(L) > K) L &= ~(1ull << pick_bit(L));
      while (__builtin_popcountll(L) < K) L |= 1ull << rint_(V);
      int g = 0;
      for (int s = 0; s < NS; s++) if (!cov[s] && covers(L, ms[s])) g++;
      if (g > bestg) { bestg = g; bestL = L; }
    }
    lines[n++] = bestL;
    addline(bestL, 1);
  }
  return n;
}

int main(int argc, char **argv) {
  if (argc < 7) { fprintf(stderr, "usage: cover_sa v k t m seconds seed\n"); return 2; }
  V = atoi(argv[1]); K = atoi(argv[2]); T = atoi(argv[3]); M = atoi(argv[4]);
  double secs = atof(argv[5]);
  rs = 0x9E3779B97F4A7C15ull ^ (uint64_t)atoll(argv[6]) * 0x2545F4914F6CDD1Dull;
  if (!rs) rs = 1;
  if (argc > 7) T0 = atof(argv[7]);
  if (argc > 8) COOL = atof(argv[8]);
  if (argc > 9) TMIN = atof(argv[9]);
  if (argc > 10) STUCK = atol(argv[10]);
  if (argc > 11) MAXITER = atol(argv[11]);
  double deadline = now() + secs;

  /* enumerate m-subsets */
  int cap = 1;
  for (int i = 0; i < M; i++) cap = cap * (V - i) / (i + 1);
  ms = malloc(sizeof(uint64_t) * cap);
  NS = 0;
  /* all M-bit masks below 2^V in increasing order (Gosper's hack); pools of up to 63 numbers */
  for (uint64_t x = (1ull << M) - 1; x < (1ull << V); ) {
    ms[NS++] = x;
    uint64_t c = x & -x, r = x + c;
    x = (((r ^ x) >> 2) / c) | r;
  }
  byel = malloc(sizeof(int *) * V); byel_n = calloc(V, sizeof(int));
  for (int e = 0; e < V; e++) {
    byel[e] = malloc(sizeof(int) * NS);
    for (int s = 0; s < NS; s++) if (ms[s] & (1ull << e)) byel[e][byel_n[e]++] = s;
  }
  cov = malloc(sizeof(int) * NS); unc = malloc(sizeof(int) * NS); upos = malloc(sizeof(int) * NS);

  int maxlines = 100000;
  uint64_t *best = malloc(sizeof(uint64_t) * maxlines), *cur = malloc(sizeof(uint64_t) * maxlines);
  int nb = 0; unsigned long long x;
  while (nb < maxlines && scanf("%llu", &x) == 1) best[nb++] = (uint64_t)x;
  if (!nb) nb = greedy(best, maxlines);
  load(best, nb);
  if (nunc) { fprintf(stderr, "initial lines do not cover\n"); return 1; }

  long maxiter = MAXITER;
  while (now() < deadline && nb > 1) {
    /* drop the line whose removal uncovers the fewest m-subsets, ties random */
    int drop = 0, fewest = 1 << 30;
    for (int i = 0; i < nb; i++) {
      int u = 0;
      for (int s = 0; s < NS; s++) if (cov[s] == 1 && covers(best[i], ms[s])) u++;
      if (u < fewest || (u == fewest && rint_(2))) { fewest = u; drop = i; }
    }
    if (rint_(4) == 0) drop = rint_(nb); /* diversify */
    int n = 0;
    for (int i = 0; i < nb; i++) if (i != drop) cur[n++] = best[i];
    if (anneal(cur, n, maxiter, deadline)) {
      memcpy(best, cur, sizeof(uint64_t) * n); nb = n;
    }
    load(best, nb);
  }
  for (int i = 0; i < nb; i++) printf("%llu\n", (unsigned long long)best[i]);
  return 0;
}
