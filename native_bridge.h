#ifndef _POSIX_C_SOURCE
#define _POSIX_C_SOURCE 200809L
#endif
/* POSIX native adapter. Generated bindings embed this implementation. */
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <unistd.h>
#include <poll.h>
#include <signal.h>
#include <sys/wait.h>
#include <time.h>
#include <errno.h>
#include <string.h>

static long long ic_ms(void) {
    struct timespec ts;
    if (clock_gettime(CLOCK_MONOTONIC, &ts) != 0) return -1;
    return (long long)ts.tv_sec * 1000 + ts.tv_nsec / 1000000;
}

static void ic_call(const char *python, const char *runtime, const char *policy,
                    const char *descriptor, uint32_t value,
                    uint32_t *status, uint32_t *result, uint32_t *detail) {
    int fd[2], code = 0, reaped = 0, eof = 0;
    char number[16], response[96];
    size_t used = 0;
    long long start = ic_ms(), deadline = start + 8000;
    *status = 3; *result = 0; *detail = 0;
    if (start < 0 || pipe(fd) != 0) return;
    snprintf(number, sizeof number, "%u", (unsigned)value);
    pid_t child = fork();
    if (child == 0) {
        close(fd[0]);
        if (dup2(fd[1], STDOUT_FILENO) < 0) _exit(126);
        if (fd[1] != STDOUT_FILENO) close(fd[1]);
        execl(python, python, "-I", "-B", runtime, "_invoke", policy, descriptor, number, (char *)0);
        _exit(127);
    }
    close(fd[1]);
    if (child < 0) { close(fd[0]); return; }
    while (1) {
        long long now = ic_ms();
        if (now < 0 || now >= deadline) { *status = 4; break; }
        if (!reaped) {
            pid_t got = waitpid(child, &code, WNOHANG);
            if (got == child) reaped = 1;
            else if (got < 0 && errno != EINTR) break;
        }
        if (eof && reaped) {
            unsigned s, r, d;
            int consumed = 0;
            response[used] = 0;
            if (WIFEXITED(code) && WEXITSTATUS(code) == 0 &&
                sscanf(response, "%u %u %u%n", &s, &r, &d, &consumed) == 3 &&
                s <= 5 && d <= 65535 && (size_t)consumed + 1 == used &&
                response[consumed] == '\n') {
                *status = s; *result = r; *detail = d;
            }
            break;
        }
        struct pollfd pfd = {fd[0], POLLIN, 0};
        int slice = (int)(deadline - now);
        if (slice > 20) slice = 20;
        int ready = poll(eof ? NULL : &pfd, eof ? 0 : 1, slice);
        if (ready < 0 && errno != EINTR) break;
        if (!eof && ready > 0) {
            ssize_t n = read(fd[0], response + used, sizeof response - 1 - used);
            if (n == 0) eof = 1;
            else if (n < 0 && errno != EINTR) break;
            else if (n > 0) {
                used += (size_t)n;
                if (used == sizeof response - 1) break;
            }
        }
    }
    close(fd[0]);
    if (!reaped) {
        kill(child, SIGKILL);
        while (waitpid(child, &code, 0) < 0 && errno == EINTR) {}
    }
}
