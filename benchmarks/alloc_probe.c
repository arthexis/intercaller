/* GNU ld --wrap instrumentation for calls made by the generated program
 * and static runtime. Not a replacement allocator; not timed. */
#include <stddef.h>
#include <stdio.h>
#include <stdint.h>
#include <inttypes.h>

void *__real_malloc(size_t);
void *__real_calloc(size_t, size_t);
void *__real_realloc(void *, size_t);
void __real_free(void *);
static uint64_t m, c, r, f, bytes;
void *__wrap_malloc(size_t n) { ++m; bytes += n; return __real_malloc(n); }
void *__wrap_calloc(size_t n, size_t size) { ++c; bytes += (uint64_t)n*size; return __real_calloc(n,size); }
void *__wrap_realloc(void *p,size_t n) { ++r; bytes += n; return __real_realloc(p,n); }
void __wrap_free(void *p) { if (p) ++f; __real_free(p); }
__attribute__((destructor)) static void report(void) {
    fprintf(stderr,"ALLOC {\"malloc\":%" PRIu64 ",\"calloc\":%" PRIu64
        ",\"realloc\":%" PRIu64 ",\"free_nonnull\":%" PRIu64
        ",\"requested_bytes\":%" PRIu64 "}\n",m,c,r,f,bytes);
}
