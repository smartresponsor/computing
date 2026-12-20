// E03 BitNet I2_S qualification harness (standalone artifact, not part of
// the computing-oracle library). Links the pinned BitNet ggml fork's
// libggml-cpu and compares ggml_gemv_i2_i8_s / ggml_gemm_i2_i8_s against
// an exact i64 oracle on identical inputs.
//
// I2_S semantics at the pin (ggml-cpu/quants.c, ggml-cpu/ggml-cpu-i2s.c,
// caller in ggml-cpu/ggml-cpu.c): codes 0/1/2 map to weights -1/0/+1,
// packed 2 bits per weight, planar within 128-element blocks (byte gp
// holds k = gp, 32+gp, 64+gp, 96+gp). The kernel computes sum(code*x);
// the caller subtracts sum(x) per activation column and applies
// weight_scale/act_scale. With unit scales the exact result is
// kernel_out - act_sum. K must be a multiple of 128 (nb = n/128).
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

void ggml_gemv_i2_i8_s(int n, float *s, size_t bs, const void *vx,
                       const void *vy, int nr, int nc);
void ggml_gemm_i2_i8_s(int n, float *s, size_t bs, const void *vx,
                       const void *vy, int nr, int nc);

static uint64_t rng_state = 0x9e3779b97f4a7c15ULL;
static uint64_t rnd(void) {
    rng_state ^= rng_state << 13; rng_state ^= rng_state >> 7;
    rng_state ^= rng_state << 17; return rng_state;
}

// pack ternary W[M,K] (values -1/0/+1) into I2_S planar layout
static void pack_i2s(const int8_t *w, int M, int K, uint8_t *out) {
    memset(out, 0, (size_t)M * K / 4);
    for (int m = 0; m < M; m++)
        for (int k = 0; k < K; k++) {
            int code = w[(size_t)m * K + k] + 1; // 0,1,2
            int block = k / 128, within = k % 128;
            int gp = within % 32, lane = within / 32;
            uint8_t *byte = out + (size_t)m * (K / 4) + block * 32 + gp;
            *byte |= (uint8_t)(code << (6 - 2 * lane));
        }
}

static int run_case(const char *name, int B, int M, int K, int zero_pct,
                    int mode) {
    // mode: 0 random, 1 x=-128 w=+1, 2 x=127 w=+1, 3 alternating, 4 zeros
    int8_t *x = malloc((size_t)B * K), *w = malloc((size_t)M * K);
    for (int i = 0; i < B * K; i++) x[i] = (int8_t)(rnd() & 0xff);
    for (int i = 0; i < M * K; i++) {
        int r = rnd() % 100;
        w[i] = r < zero_pct ? 0 : (rnd() & 1 ? 1 : -1);
    }
    if (mode == 1) { memset(x, -128, B*K); memset(w, 1, M*K); }
    if (mode == 2) { memset(x, 127, B*K); memset(w, 1, M*K); }
    if (mode == 3) {
        for (int i = 0; i < B*K; i++) x[i] = i & 1 ? 127 : -128;
        for (int i = 0; i < M*K; i++) w[i] = i & 1 ? 1 : -1;
    }
    if (mode == 4) { memset(w, 0, M*K); }
    uint8_t *packed = malloc((size_t)M * K / 4 + 4096);
    pack_i2s(w, M, K, packed);
    float *out = malloc(((size_t)B * M + 4096) * sizeof(float));
    for (int i = 0; i < B * M + 4096; i++) out[i] = -777777.0f;
    int32_t *asum = calloc(B, sizeof(int32_t));
    for (int b = 0; b < B; b++)
        for (int k = 0; k < K; k++) asum[b] += x[(size_t)b * K + k];
    // caller pattern: GEMM in 4-column chunks, GEMV for the remainder
    int done = 0;
    if (B >= 4) {
        int cols = B - B % 4;
        ggml_gemm_i2_i8_s(K, out, M, packed, x, cols, M);
        done = cols;
    }
    for (int b = done; b < B; b++)
        ggml_gemv_i2_i8_s(K, out + (size_t)b * M, M, packed,
                          x + (size_t)b * K, 1, M);
    long bad = 0; double first_want = 0, first_got = 0;
    for (int b = 0; b < B; b++)
        for (int m = 0; m < M; m++) {
            int64_t want = 0;
            for (int k = 0; k < K; k++)
                want += (int64_t)x[(size_t)b*K+k] * w[(size_t)m*K+k];
            double got = (double)out[(size_t)b*M+m] - asum[b];
            if (got != (double)want) {
                if (!bad) { first_want = want; first_got = got; }
                bad++;
            }
        }
    long overwritten = 0;
    for (int i = B * M; i < B * M + 4096; i++)
        if (out[i] != -777777.0f) overwritten++;
    printf("%-28s B=%-3d M=%-5d K=%-5d bad=%ld/%d sentinel_overwritten=%ld",
           name, B, M, K, bad, B * M, overwritten);
    if (bad) printf(" first want=%.0f got=%.0f", first_want, first_got);
    printf("\n");
    free(x); free(w); free(packed); free(out); free(asum);
    return bad != 0;
}

static double now_ms(void) {
    struct timespec ts; clock_gettime(CLOCK_MONOTONIC, &ts);
    return ts.tv_sec * 1e3 + ts.tv_nsec / 1e6;
}
static int cmp_d(const void *a, const void *b) {
    double d = *(double*)a - *(double*)b; return d < 0 ? -1 : d > 0;
}
static void bench(int B, int M, int K, int reps) {
    int8_t *x = malloc((size_t)B * K), *w = malloc((size_t)M * K);
    for (int i = 0; i < B * K; i++) x[i] = (int8_t)(rnd() & 0xff);
    for (int i = 0; i < M * K; i++) w[i] = (rnd() % 3) - 1;
    uint8_t *packed = malloc((size_t)M * K / 4);
    pack_i2s(w, M, K, packed);
    float *out = malloc((size_t)B * M * sizeof(float));
    double *t = malloc(reps * sizeof(double));
    for (int r = -3; r < reps; r++) {
        double t0 = now_ms();
        if (B >= 4) ggml_gemm_i2_i8_s(K, out, M, packed, x, B, M);
        else ggml_gemv_i2_i8_s(K, out, M, packed, x, 1, M);
        double dt = now_ms() - t0;
        if (r >= 0) t[r] = dt;
    }
    qsort(t, reps, sizeof(double), cmp_d);
    double med = t[reps / 2];
    printf("bench B=%-3d M=%d K=%d median=%.3f ms  dense-equiv=%.1f GOPS  "
           "min=%.3f max=%.3f checksum=%.0f\n", B, M, K, med,
           2.0 * B * M * K / (med / 1e3) / 1e9, t[0], t[reps-1],
           (double)out[0] + out[B*M-1]);
    free(x); free(w); free(packed); free(out); free(t);
}

int main(void) {
    int fails = 0;
    fails += run_case("random 33% zero", 1, 64, 128, 33, 0);
    fails += run_case("random 33% zero", 1, 128, 640, 33, 0);
    fails += run_case("random 90% zero", 1, 64, 3072, 90, 0);
    fails += run_case("random 33% zero", 4, 64, 640, 33, 0);
    fails += run_case("random 50% zero", 16, 128, 1024, 50, 0);
    fails += run_case("random B=3 remainder", 3, 64, 1024, 33, 0);
    fails += run_case("random B=5 gemm+gemv", 5, 64, 1024, 33, 0);
    fails += run_case("M=20 not mult 16", 1, 20, 640, 33, 0);
    fails += run_case("M=18 not mult 4", 4, 18, 640, 33, 0);
    fails += run_case("M=1", 1, 1, 128, 0, 0);
    fails += run_case("x=-128 w=+1", 2, 64, 640, 0, 1);
    fails += run_case("x=127 w=+1", 2, 64, 640, 0, 2);
    fails += run_case("alternating extremes", 2, 64, 640, 0, 3);
    fails += run_case("all zero weights", 2, 64, 640, 0, 4);
    fails += run_case("large K exactness", 1, 64, 16384, 33, 0);
    printf("fails=%d\n", fails);
    bench(1, 1024, 1024, 21);
    bench(1, 4096, 4096, 21);
    bench(16, 4096, 4096, 7);
    return fails;
}
