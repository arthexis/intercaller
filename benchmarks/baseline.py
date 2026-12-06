import sys

case, n = sys.argv[1], int(sys.argv[2])
if case == "startup":
    sys.exit(0)

from array import array

def identity(value):
    return value

total = 0
if case == "arithmetic":
    for _ in range(n):
        total = (total + 3) & 65535
elif case == "arrays":
    a = array("H", [0]) * n
    for i in range(n):
        a[i] = i+1
        total = (total + a[i]) & 65535
elif case == "stash":
    a = array("H", [7] + [0]*255)
    stack = []
    for _ in range(n):
        stack.append(a[:])
        a[0] = 99
        a = stack.pop()
        total = (total + a[0]) & 65535
elif case == "alias":
    a = [0]
    alias = a
    for _ in range(n):
        alias[0] = (alias[0] + 1) & 65535
    total = a[0]
elif case == "dispatch":
    for _ in range(n):
        total = (total + identity(42)) & 65535
    print(total, 0, 0, sep="\n")
    sys.exit(0)
elif case == "sieve":
    a = array("H", [0]) * n
    p = 2
    while p*p < n:
        if not a[p]:
            for j in range(p*p, n, p):
                a[j] = 1
        p += 1
    for i in range(2, n):
        if not a[i]:
            print(i)
    sys.exit(0)
else:
    raise ValueError(case)
print(total)
