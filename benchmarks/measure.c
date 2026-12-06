#define _DEFAULT_SOURCE
#define _POSIX_C_SOURCE 200809L
#include <errno.h>
#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
#include <inttypes.h>
#include <sys/resource.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>

/* Launch from a small native process rather than a large Python heap.
 * The measured child's descendants are included in Linux wait4 accounting. */
static uint64_t ns(void) {
    struct timespec t;
    if (clock_gettime(CLOCK_MONOTONIC, &t)) exit(125);
    return (uint64_t)t.tv_sec*1000000000ull + t.tv_nsec;
}
int main(int argc, char **argv) {
    if (argc < 3) return 125;
    uint64_t begin = ns();
    pid_t child = fork();
    if (child == 0) {
        execv(argv[2], argv+2);
        _exit(127);
    }
    if (child < 0) return 125;
    int status;
    struct rusage usage;
    pid_t got;
    do { got = wait4(child, &status, 0, &usage); } while (got < 0 && errno == EINTR);
    uint64_t elapsed = ns()-begin;
    if (got != child) return 125;
    FILE *out = fopen(argv[1], "w");
    if (!out) return 125;
    fprintf(out, "{\"wall_ns\":%" PRIu64 ",\"max_rss_kib\":%ld,\"cpu_seconds\":%.6f}\n",
            elapsed, usage.ru_maxrss,
            usage.ru_utime.tv_sec + usage.ru_stime.tv_sec +
            (usage.ru_utime.tv_usec + usage.ru_stime.tv_usec)/1000000.0);
    if (fclose(out)) return 125;
    return WIFEXITED(status) ? WEXITSTATUS(status) : 128+WTERMSIG(status);
}
