/* Exhaustive checker for wheel tables of any pool size up to 96, used by build_weak_wheels.py.
 *
 * Usage: weak_verify v k t m  < lines     (one line per ticket: its k pool positions 0..v-1, space separated)
 * Exit 0 and prints "ok" when every m-subset of the pool shares at least t numbers with some line;
 * exit 1 and prints a counterexample otherwise; exit 2 on bad input.
 *
 * Instead of testing all C(v, m) subsets one by one (C(52, 7) is 133 million), it searches for a
 * counterexample directly. An m-subset S fails exactly when none of its t-subsets lies inside a line,
 * and that property holds for every subset of S as well, so a depth-first search that only ever extends
 * a set with numbers creating no covered t-subset reaches every failing S. Finding none proves the
 * guarantee for all of them.
 */
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define MAXV 96
static int V, K, T, M;
static uint64_t B[MAXV + 1][12]; /* binomials C(n, r) for r <= 11 */
static uint8_t *covered;          /* bitset over t-subsets, colex rank */
static int S[16];

static uint64_t rank_of(const int *a, int n) { /* a sorted ascending, colex rank */
  uint64_t r = 0;
  for (int i = 0; i < n; i++) r += B[a[i]][i + 1];
  return r;
}
static int is_cov(uint64_t r) { return covered[r >> 3] >> (r & 7) & 1; }

static void mark(const int *line, int start, int depth, int *pick) {
  if (depth == T) { uint64_t r = rank_of(pick, T); covered[r >> 3] |= 1 << (r & 7); return; }
  for (int i = start; i <= K - (T - depth); i++) { pick[depth] = line[i]; mark(line, i + 1, depth + 1, pick); }
}

/* Does x (larger than every element of S[0..n-1]) complete a covered t-subset with t-1 of them? */
static int creates_cover(int n, int x, int start, int depth, int *pick) {
  if (depth == T - 1) { pick[T - 1] = x; return is_cov(rank_of(pick, T)); }
  for (int i = start; i <= n - (T - 1 - depth); i++) {
    pick[depth] = S[i];
    if (creates_cover(n, x, i + 1, depth + 1, pick)) return 1;
  }
  return 0;
}

static long long nodes;
static int search(int n, int from) {
  if (n == M) return 1;
  int pick[16];
  for (int x = from; x <= V - (M - n); x++) {
    nodes++;
    if (n >= T - 1 && creates_cover(n, x, 0, 0, pick)) continue;
    S[n] = x;
    if (search(n + 1, x + 1)) return 1;
  }
  return 0;
}

static int cmp(const void *a, const void *b) { return *(const int *)a - *(const int *)b; }

int main(int argc, char **argv) {
  if (argc != 5) { fprintf(stderr, "usage: weak_verify v k t m < lines\n"); return 2; }
  V = atoi(argv[1]); K = atoi(argv[2]); T = atoi(argv[3]); M = atoi(argv[4]);
  if (V < 1 || V > MAXV || K < 1 || K > 15 || T < 1 || T > 11 || M < T || M > 15 || M > V) { fprintf(stderr, "bad arguments\n"); return 2; }
  for (int n = 0; n <= MAXV; n++) { B[n][0] = 1; for (int r = 1; r < 12; r++) B[n][r] = n ? B[n - 1][r - 1] + B[n - 1][r] : 0; }
  uint64_t total = B[V][T];
  covered = calloc(total / 8 + 1, 1);
  int line[16], pick[16], n = 0, x, lines = 0;
  while (scanf("%d", &x) == 1) {
    if (x < 0 || x >= V) { fprintf(stderr, "number %d out of range\n", x); return 2; }
    line[n++] = x;
    if (n == K) {
      qsort(line, K, sizeof(int), cmp);
      for (int i = 1; i < K; i++) if (line[i] == line[i - 1]) { fprintf(stderr, "repeated number in a line\n"); return 2; }
      mark(line, 0, 0, pick);
      n = 0; lines++;
    }
  }
  if (n) { fprintf(stderr, "incomplete last line\n"); return 2; }
  if (search(0, 0)) {
    printf("FAIL lines=%d uncovered m-set:", lines);
    for (int i = 0; i < M; i++) printf(" %d", S[i]);
    printf("\n");
    return 1;
  }
  printf("ok lines=%d nodes=%lld\n", lines, nodes);
  return 0;
}
