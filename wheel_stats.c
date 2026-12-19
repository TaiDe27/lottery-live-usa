/* Prize spread of one abbreviated wheel table, for the Budget Wheel Finder's minimum / maximum.
 *
 * Input (stdin): k v m L, then L lines of k pool indices (0..v-1).
 * For every set S of exactly m drawn numbers inside the pool (the guarantee's condition), counts how many
 * lines match S in t numbers and prints each distinct cumulative vector C_1..C_k (C_t = lines matching
 * at least t) once. With prizes p_t that never fall as t rises, a draw's total is sum_t C_t (p_t - p_{t-1}),
 * so the minimum and maximum over all draws lie on the vectors no other is below everywhere ("L" lines) and
 * those no other is above everywhere ("U" lines); only those are printed.
 * First output line: "A total n0 s_1..s_k": all draws counted, the draws where no line matches all k, and the
 * sums of C_t over those draws (for the average that leaves out the top match).
 *
 * Build: cc -O3 -march=native -o wheel_stats wheel_stats.c */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>

typedef unsigned __int128 u128;
static int k, v, m, L;
static u128 *lines;
static uint64_t total = 0, n0 = 0, sums[8];

/* Distinct vectors: open-addressing hash set of packed vectors (k <= 7 counts of <= 16 bits). */
typedef struct { uint64_t lo, hi; int used; } Slot;
static Slot *table;
static size_t cap = 1 << 16, size = 0;

static uint64_t mix(uint64_t x) { x ^= x >> 33; x *= 0xff51afd7ed558ccdULL; x ^= x >> 33; x *= 0xc4ceb9fe1a85ec53ULL; return x ^ (x >> 33); }
static void insert(uint64_t lo, uint64_t hi);
static void grow(void) {
  Slot *old = table; size_t oc = cap;
  cap *= 2; table = calloc(cap, sizeof(Slot)); size = 0;
  for (size_t i = 0; i < oc; i++) if (old[i].used) insert(old[i].lo, old[i].hi);
  free(old);
}
static void insert(uint64_t lo, uint64_t hi) {
  if (size * 2 >= cap) grow();
  size_t i = mix(lo ^ mix(hi)) & (cap - 1);
  while (table[i].used) {
    if (table[i].lo == lo && table[i].hi == hi) return;
    i = (i + 1) & (cap - 1);
  }
  table[i].lo = lo; table[i].hi = hi; table[i].used = 1; size++;
}

/* qsort by vector sum (element 0). */
static unsigned short (*V)[8];
static int cmp(const void *a, const void *b) { return (int)V[*(const int *)a][0] - (int)V[*(const int *)b][0]; }

static inline int pc(u128 x) { return __builtin_popcountll((uint64_t)x) + __builtin_popcountll((uint64_t)(x >> 64)); }

static void leaf(u128 s) {
  int cnt[8] = {0};
  for (int i = 0; i < L; i++) cnt[pc(s & lines[i])]++;
  /* cumulative C_t for t = 1..k, packed 16 bits each: t=1..4 in lo, t=5..7 in hi */
  uint64_t lo = 0, hi = 0; int c = 0;
  total++;
  if (!cnt[k]) { n0++; int cc = 0; for (int t = k; t >= 1; t--) { cc += cnt[t]; sums[t] += cc; } }
  for (int t = k; t >= 1; t--) {
    c += cnt[t];
    if (t <= 4) lo |= (uint64_t)c << (16 * (t - 1)); else hi |= (uint64_t)c << (16 * (t - 5));
  }
  insert(lo, hi);
}

static void rec(int start, int depth, u128 s) {
  if (depth == m) { leaf(s); return; }
  for (int x = start; x <= v - (m - depth); x++) rec(x + 1, depth + 1, s | ((u128)1 << x));
}

int main(void) {
  if (scanf("%d %d %d %d", &k, &v, &m, &L) != 4 || k > 7 || v > 127 || L > 65535) return 2;
  lines = calloc(L, sizeof(u128));
  for (int i = 0; i < L; i++) for (int j = 0; j < k; j++) { int x; if (scanf("%d", &x) != 1) return 2; lines[i] |= (u128)1 << x; }
  table = calloc(cap, sizeof(Slot));
  rec(0, 0, 0);
  printf("A %llu %llu", (unsigned long long)total, (unsigned long long)n0);
  for (int t = 1; t <= k; t++) printf(" %llu", (unsigned long long)sums[t]);
  printf("\n");
  /* Unpack, then keep the two fronts. Sorting by sum first means a vector can only be dominated (from below)
   * by one that comes earlier, so each front is built in one pass against the front so far. */
  int n = 0;
  unsigned short (*vec)[8] = malloc(size * sizeof *vec);
  for (size_t i = 0; i < cap; i++) if (table[i].used) {
    for (int t = 1; t <= k; t++) vec[n][t] = t <= 4 ? (table[i].lo >> (16 * (t - 1))) & 0xffff : (table[i].hi >> (16 * (t - 5))) & 0xffff;
    vec[n][0] = 0; for (int t = 1; t <= k; t++) vec[n][0] += vec[n][t];
    n++;
  }
  int *idx = malloc(n * sizeof(int)), *front = malloc(n * sizeof(int));
  for (int i = 0; i < n; i++) idx[i] = i;
  V = vec;
  qsort(idx, n, sizeof(int), cmp);
  for (int pass = 0; pass < 2; pass++) {
    int f = 0;
    for (int ii = 0; ii < n; ii++) {
      int x = idx[pass == 0 ? ii : n - 1 - ii], dom = 0;
      for (int j = 0; j < f && !dom; j++) {
        int y = front[j], all = 1;
        for (int t = 1; t <= k && all; t++) all = pass == 0 ? vec[y][t] <= vec[x][t] : vec[y][t] >= vec[x][t];
        dom = all;
      }
      if (!dom) front[f++] = x;
    }
    for (int j = 0; j < f; j++) {
      printf(pass == 0 ? "L" : "U");
      for (int t = 1; t <= k; t++) printf(" %u", vec[front[j]][t]);
      printf("\n");
    }
  }
  return 0;
}
