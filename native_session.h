/* Linux private session bridge. No child process, retry, or fallback. */
#include <sys/socket.h>
#include <sys/un.h>
#include <sys/random.h>
#include <limits.h>

static int ic_ready(int fd, short event, long long deadline) {
    for (;;) {
        long long now = ic_ms();
        if (now < 0 || now >= deadline) return 0;
        struct pollfd p = {fd, event, 0};
        int n = poll(&p, 1, (int)(deadline-now));
        if (n > 0) return (p.revents & event) ? 1 : -1;
        if (n == 0) return 0;
        if (errno != EINTR) return -1;
    }
}

static void ic_session_call(const char *policy_json, const char *descriptor,
                            uint32_t value, uint32_t *status,
                            uint32_t *result, uint32_t *detail) {
    *status = 3; *result = 0; *detail = 0;
    const char *env = getenv("INTERCALLER_SESSION_FD");
    if (!env || !*env) return;
    char *end;
    errno = 0;
    long number = strtol(env, &end, 10);
    if (errno || *end || number < 3 || number > INT_MAX) return;
    int fd = (int)number, type;
    socklen_t len = sizeof(type);
    struct sockaddr_un addr;
    if (getsockopt(fd, SOL_SOCKET, SO_TYPE, &type, &len) ||
        type != SOCK_SEQPACKET) return;
    len = sizeof(addr);
    if (getsockname(fd, (struct sockaddr *)&addr, &len) ||
        addr.sun_family != AF_UNIX) return;
    unsigned char random[16];
    if (getrandom(random, sizeof random, GRND_NONBLOCK) != sizeof random) return;
    char nonce[33], request[65537], reply[256], expected[256];
    size_t i;
    for (i = 0; i < sizeof random; ++i)
        snprintf(nonce+2*i, 3, "%02x", (unsigned)random[i]);
    int n = snprintf(request, sizeof request,
        "{\"descriptor\":%s,\"nonce\":\"%s\",\"policy\":%s,\"value\":%u}",
        descriptor, nonce, policy_json, (unsigned)value);
    if (n < 0 || n >= (int)sizeof request) { *status = 1; return; }
    long long now = ic_ms();
    if (now < 0) return;
    long long deadline = now + 7000;
    int ready = ic_ready(fd, POLLOUT, deadline);
    if (ready != 1) goto broken;
    if (send(fd, request, n, MSG_DONTWAIT | MSG_NOSIGNAL) != n) goto broken;
    ready = ic_ready(fd, POLLIN, deadline);
    if (ready != 1) goto broken;
    ssize_t got = recv(fd, reply, sizeof reply-1, MSG_DONTWAIT | MSG_TRUNC);
    if (got <= 0 || got >= (ssize_t)sizeof reply) goto broken;
    reply[got] = 0;
    unsigned long long s, r, d;
    char returned[33];
    if (sscanf(reply, "{\"nonce\":\"%32[0-9a-f]\",\"result\":[%10llu,%10llu,%10llu]}",
        returned, &s, &r, &d) != 4 || strcmp(returned, nonce) ||
        s > 5 || r > 4294967295ULL || d > 65535) goto broken;
    int count = snprintf(expected, sizeof expected,
        "{\"nonce\":\"%s\",\"result\":[%llu,%llu,%llu]}", nonce, s, r, d);
    if (count != got || memcmp(reply, expected, got)) goto broken;
    *status = s; *result = r; *detail = d;
    return;
broken:
    /* Ambiguous calls are not replayed; poison only this private channel. */
    if (ready == 0) *status = 4;
    shutdown(fd, SHUT_RDWR);
}
