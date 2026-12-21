// Unit-scale I2_S kernel bridge; independent protocol implementation.
// Links the exact E03 pinned ggml CPU library. No upstream source copied.
#define _POSIX_C_SOURCE 200809L
#include <errno.h>
#include <time.h>
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

void ggml_gemv_i2_i8_s(int n, float *s, size_t bs, const void *vx,
                       const void *vy, int nr, int nc);
void ggml_gemm_i2_i8_s(int n, float *s, size_t bs, const void *vx,
                       const void *vy, int nr, int nc);

static int dimension(const char *s, size_t *out) {
    if (!*s) return 0;
    for (const char *p = s; *p; p++) if (*p < '0' || *p > '9') return 0;
    errno = 0;
    char *end;
    unsigned long n = strtoul(s, &end, 10);
    if (errno || *end || n == 0 || n > 131072) return 0;
    *out = n;
    return 1;
}

static int supported(void) {
#if defined(__x86_64__) && defined(__GNUC__)
    __builtin_cpu_init();
    return __builtin_cpu_supports("avx2") && __builtin_cpu_supports("fma") &&
           __builtin_cpu_supports("f16c") && __builtin_cpu_supports("bmi2") &&
           __builtin_cpu_supports("sse4.2");
#else
    return 0;
#endif
}

static int write_i64(int64_t value) {
    uint64_t bits = (uint64_t)value;
    uint8_t bytes[8];
    for (unsigned i = 0; i < 8; i++) bytes[i] = (uint8_t)(bits >> (8 * i));
    return fwrite(bytes, 1, sizeof bytes, stdout) == sizeof bytes;
}

static double clock_ms(void) {
    struct timespec t;
    if (clock_gettime(CLOCK_MONOTONIC, &t)) abort();
    return 1000.0 * (double)t.tv_sec + (double)t.tv_nsec / 1000000.0;
}

// One implementation of the existing tile packing for both raw and prepared modes.
static void pack_tile(uint8_t *packed, const int8_t *w, size_t m,
                      size_t k, size_t offset, size_t tile) {
    memset(packed, 0, m*tile/4 + 4096);
    for (size_t row = 0; row < m; row++) {
        for (size_t col = 0; col < tile; col++) {
            int value = w[row*k+offset+col];
            size_t within = col % 128;
            size_t index = row*(tile/4) + (col/128)*32 + within%32;
            packed[index] |= (uint8_t)((unsigned)(value+1) << (6-2*(within/32)));
        }
    }
}

#define SESSION_FRAMES 64
// Match the Rust prototype planner; only the logical weight cap changes.
#define MAX_WEIGHT_ELEMENTS (18u * 1048576u)
#define TILE_MAX (15u * 128u)

typedef struct { double pack, prepare, kernel, epilogue; } PhaseTimes;

// Execute exactly one independent frame; the session uses this same
// corrected arithmetic and scratch as the existing one-shot modes.
static int multiply_frame(const int8_t *x, const int8_t *w, size_t b, size_t m, size_t k,
                          int prepared, int profile, int8_t *xtile, uint8_t *packed,
                          float *out, int64_t *total, PhaseTimes *phases) {
    const size_t tile_max = TILE_MAX;
    for (size_t offset = 0; offset < k; offset += tile_max) {
        size_t tile = k - offset < tile_max ? k - offset : tile_max;
        double start = profile ? clock_ms() : 0;
        for (size_t row = 0; row < b; row++)
            memcpy(xtile + row*tile, x + row*k + offset, tile);
        if (profile) phases->prepare += clock_ms() - start;
        start = profile ? clock_ms() : 0;
        if (prepared) {
            // Tile order is contiguous, guard padding is recreated locally.
            memset(packed, 0, m*tile/4 + 4096);
            memcpy(packed, w + m*offset/4, m*tile/4);
        } else {
            pack_tile(packed, w, m, k, offset, tile);
        }
        if (profile) phases->pack += clock_ms() - start;
        start = profile ? clock_ms() : 0;
        for (size_t i = 0; i < b*m; i++) out[i] = NAN;
        for (size_t i = b*m; i < b*m+4096; i++) out[i] = -777777.0f;
        if (profile) phases->prepare += clock_ms() - start;
        start = profile ? clock_ms() : 0;
        size_t batch = b - b%4;
        if (batch) ggml_gemm_i2_i8_s((int)tile, out, m, packed, xtile, (int)batch, (int)m);
        for (size_t row = batch; row < b; row++)
            ggml_gemv_i2_i8_s((int)tile, out+row*m, m, packed, xtile+row*tile, 1, (int)m);
        if (profile) phases->kernel += clock_ms() - start;
        start = profile ? clock_ms() : 0;
        for (size_t i = b*m; i < b*m+4096; i++) if (out[i] != -777777.0f) return 0;
        for (size_t row = 0; row < b; row++) {
            int64_t sum = 0;
            for (size_t col = 0; col < tile; col++) sum += xtile[row*tile+col];
            for (size_t col = 0; col < m; col++) {
                float v = out[row*m+col];
                if (!isfinite(v) || truncf(v) != v || fabsf(v) > (float)(256*tile)) return 0;
                int64_t corrected = (int64_t)v - sum;
                if (corrected < -(int64_t)(128*tile) || corrected > (int64_t)(128*tile)) return 0;
                total[row*m+col] += corrected;
            }
        }
        if (profile) phases->epilogue += clock_ms() - start;
    }
    return 1;
}

static int read_batch(size_t *batch) {
    uint8_t bytes[4];
    if (fread(bytes, 1, sizeof bytes, stdin) != sizeof bytes) return 0;
    uint32_t value = (uint32_t)bytes[0] | (uint32_t)bytes[1] << 8 |
                     (uint32_t)bytes[2] << 16 | (uint32_t)bytes[3] << 24;
    if (value == 0 || value > 131072) return 0;
    *batch = value;
    return 1;
}

int main(int argc, char **argv) {
    size_t first, m, k;
    int profile = argc == 5 && strcmp(argv[4], "--profile") == 0;
    int pack_only = argc == 5 && strcmp(argv[4], "--pack-v1") == 0;
    int session = argc == 5 && strcmp(argv[4], "--session-v1") == 0;
    int prepared = session || (argc == 5 && strcmp(argv[4], "--prepared-v1") == 0);
    PhaseTimes phases = {0};
    if ((argc != 4 && !profile && !pack_only && !prepared) || !supported() ||
        !dimension(argv[1], &first) || !dimension(argv[2], &m) || !dimension(argv[3], &k))
        return 2;
    // Raw (code*x), not just corrected ternary output, must fit exact f32:
    // |code*x| <= 256, so K <= 65536. All shape products fit size_t on x86-64.
    if ((pack_only && first != 1) || k % 128 || k > 65536 || m*k > MAX_WEIGHT_ELEMENTS ||
        (session && first > SESSION_FRAMES)) return 2;
    size_t count = session ? first : 1;
    size_t batches[SESSION_FRAMES], b = 0, max_batch = 0;
    for (size_t i = 0; i < count; i++) {
        if (session) {
            if (!read_batch(&batches[i])) return 2;
        } else {
            batches[i] = first;
        }
        b += batches[i];
        if (batches[i] > max_batch) max_batch = batches[i];
    }
    // Apply the same per-operation bounds to the entire finite session.
    if (b > 131072 || b*k > 4194304 || b*m > 4194304 || b*m*k > 134217728) return 2;

    size_t wbytes = prepared ? m*k/4 : m*k;
    int8_t *x = malloc(b*k), *w = malloc(wbytes);
    // GEMV accumulates 16-bit lanes over up to 32 blocks at the pin.
    // At most eight terms per lane per block, each absolute value <=256.
    // 15 blocks therefore bound the lane at 30720 before widening.
    const size_t tile_max = TILE_MAX;
    const size_t scratch_k = k < tile_max ? k : tile_max;
    int8_t *xtile = malloc(max_batch * scratch_k);
    uint8_t *packed = calloc(m*scratch_k/4 + 4096, 1);
    float *out = malloc((max_batch*m + 4096) * sizeof *out);
    int64_t *total = calloc(b*m, sizeof *total);
    int rc = 3;
    if (!x || !w || !xtile || !packed || !out || !total) goto cleanup;
    if ((!pack_only && fread(x, 1, b*k, stdin) != b*k) ||
        fread(w, 1, wbytes, stdin) != wbytes || fgetc(stdin) != EOF || ferror(stdin)) goto cleanup;
    if (prepared) {
        for (size_t i = 0; i < wbytes; i++) {
            uint8_t v = (uint8_t)w[i];
            // No reserved binary 11 code in any of the four 2-bit lanes.
            if ((v & (v >> 1) & 0x55u) != 0) goto cleanup;
        }
    } else {
        for (size_t i = 0; i < wbytes; i++) if (w[i] < -1 || w[i] > 1) goto cleanup;
    }
    if (pack_only) {
        for (size_t offset = 0; offset < k; offset += tile_max) {
            size_t tile = k - offset < tile_max ? k - offset : tile_max;
            pack_tile(packed, w, m, k, offset, tile);
            if (fwrite(packed, 1, m*tile/4, stdout) != m*tile/4) goto cleanup;
        }
        if (fflush(stdout) != 0) goto cleanup;
        rc = 0;
        goto cleanup;
    }
    size_t row_offset = 0;
    for (size_t frame = 0; frame < count; frame++) {
        size_t frame_batch = batches[frame];
        if (!multiply_frame(x + row_offset*k, w, frame_batch, m, k, prepared,
                            profile, xtile, packed, out, total + row_offset*m, &phases))
            goto cleanup;
        row_offset += frame_batch;
    }
    for (size_t i = 0; i < b*m; i++) if (!write_i64(total[i])) goto cleanup;
    if (fflush(stdout) != 0) goto cleanup;
    if (profile) fprintf(stderr, "phases_ms %.9f %.9f %.9f %.9f\n", phases.pack, phases.prepare, phases.kernel, phases.epilogue);
    rc = 0;
cleanup:
    free(x); free(w); free(xtile); free(packed); free(out); free(total);
    return rc;
}
