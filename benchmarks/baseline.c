#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static __attribute__((noinline)) uint16_t identity(uint16_t value) {
    return value;
}
static __attribute__((noinline)) void snapshot(uint16_t *dst, const uint16_t *src) {
    memcpy(dst, src, 256 * sizeof *src);
}
int main(int argc, char **argv) {
    if (argc != 3) return 2;
    const char *kind = argv[1];
    unsigned n = (unsigned)strtoul(argv[2], NULL, 10);
    volatile uint16_t total = 0;
    if (!strcmp(kind, "startup")) return 0;
    if (!strcmp(kind, "arithmetic")) {
        for (unsigned i = 0; i < n; ++i) total += 3;
    } else if (!strcmp(kind, "arrays")) {
        uint16_t *buf = calloc(n, sizeof *buf);
        if (!buf) return 2;
        volatile uint16_t *a = buf;
        for (unsigned i = 0; i < n; ++i) { a[i] = i+1; total += a[i]; }
        free(buf);
    } else if (!strcmp(kind, "stash")) {
        uint16_t a[256] = {7}, saved[256];
        for (unsigned i = 0; i < n; ++i) {
            snapshot(saved, a); a[0] = 99; snapshot(a, saved); total += a[0];
        }
    } else if (!strcmp(kind, "alias")) {
        volatile uint16_t value = 0, *alias = &value;
        for (unsigned i = 0; i < n; ++i) ++*alias;
        total = value;
    } else if (!strcmp(kind, "dispatch")) {
        volatile uint16_t arg = 42;
        for (unsigned i = 0; i < n; ++i) total += identity(arg);
        printf("%u\n0\n0\n", (unsigned)total); return 0;
    } else if (!strcmp(kind, "sieve")) {
        uint16_t *a = calloc(n, sizeof *a);
        if (!a) return 2;
        for (unsigned p = 2; p*p < n; ++p)
            if (!a[p]) for (unsigned j = p*p; j < n; j += p) a[j] = 1;
        for (unsigned i = 2; i < n; ++i) if (!a[i]) printf("%u\n", i);
        free(a); return 0;
    } else return 2;
    printf("%u\n", (unsigned)total);
    return 0;
}
