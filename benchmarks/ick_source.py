import math

def source(case, n, extension=False, batches=1):
    if not 1 <= batches <= 65535 or (batches != 1 and case in ('startup', 'dispatch', 'sieve')):
        raise ValueError('unsupported batch count')
    lines = []
    next_label = 20001
    def emit(*items): lines.extend(items)
    def new():
        nonlocal next_label
        next_label += 1
        return next_label
    def jump(label): emit(f"DO ({label}) NEXT")
    def mark(label): emit(f"({label}) DO FORGET #1")
    def branch(value, zero, nonzero):
        a, b = new(), new()
        emit(f"""DO .30 <- '?"'{value}~{value}'~#1"$#1'~#3""")
        jump(a)
        jump(nonzero)
        emit(f"({a}) DO ({b}) NEXT", "DO FORGET #1")
        jump(zero)
        emit(f"({b}) DO RESUME .30")
    def op(a, b, label, dest):
        emit(f"DO .1 <- {a}", f"DO .2 <- {b}", f"DO ({label}) NEXT", f"DO {dest} <- .3")
    def increment(dest): op(dest, "#1", 1000, dest)
    def loop(body):
        start, end = new(), new()
        if batches != 1:
            outer, finish = new(), new()
            emit(f"DO .21 <- #{batches}")
            jump(outer)
            mark(outer)
        emit(f"DO .20 <- #{n}")
        if case == "arrays" and batches != 1:
            emit("DO .12 <- #1")
        jump(start)
        mark(start)
        body()
        op(".20", "#1", 1010, ".20")
        branch(".20", end, start)
        mark(end)
        if batches != 1:
            op(".21", "#1", 1010, ".21")
            branch(".21", finish, outer)
            mark(finish)
    if case == "startup":
        pass
    elif case == "arithmetic":
        emit("DO .11 <- #0")
        loop(lambda: op(".11", "#3", 1009, ".11"))
        emit("DO READ OUT .11")
    elif case == "arrays":
        emit(f"DO ,1 <- #{n}", "DO .11 <- #0", "DO .12 <- #1")
        def body():
            emit("DO ,1 SUB .12 <- .12", "DO .13 <- ,1 SUB .12")
            op(".11", ".13", 1009, ".11")
            increment(".12")
        loop(body)
        emit("DO READ OUT .11")
    elif case == "stash":
        emit("DO ,1 <- #256", "DO ,1 SUB #1 <- #7", "DO .11 <- #0")
        def body():
            emit("DO STASH ,1", "DO ,1 SUB #1 <- #99", "DO RETRIEVE ,1", "DO .12 <- ,1 SUB #1")
            op(".11", ".12", 1009, ".11")
        loop(body)
        emit("DO READ OUT .11")
    elif case == "control":
        loop(lambda: None)
        emit("DO READ OUT .20")
    elif case == "scalar-stash":
        emit("DO .12 <- #7", "DO .11 <- #0")
        def body():
            emit("DO STASH .12", "DO .12 <- #99", "DO RETRIEVE .12")
            op(".11", ".12", 1009, ".11")
        loop(body)
        emit("DO READ OUT .11")
    elif case == "direct-increment":
        emit("DO .11 <- #0")
        loop(lambda: op(".11", "#1", 1009, ".11"))
        emit("DO READ OUT .11")
    elif case == "alias":
        emit("DO .11 <- #0", "DO .12 <- #0", "DO .13 <- .12/.11")
        loop(lambda: op(".12", "#1", 1009, ".12"))
        emit("DO READ OUT .11")
    elif case == "dispatch":
        emit("DO .11 <- #0", "DO .8 <- #0", "DO .9 <- #99", "DO .10 <- #99")
        def body():
            emit("DO .1 <- #42", f"DO ({15800 if extension else 20001}) NEXT")
            op(".11", ".8", 1009, ".11")
        loop(body)
        emit("DO READ OUT .11 + .9 + .10", "DO GIVE UP")
        if not extension:
            emit("(20001) DO .8 <- .1", "DO .9 <- #0", "DO .10 <- #0", "DO RESUME #1")
    elif case == "sieve":
        assert n <= 65536 and n & (n - 1) == 0
        emit(f"DO ,1 <- #{n-1}", "DO .11 <- #2")
        p, mark_start, mark_loop, advance, scan_start, scan, out, scan_next, done = [new() for _ in range(9)]
        jump(p)
        mark(p)
        emit("DO .14 <- ,1 SUB .11")
        branch(".14", mark_start, advance)
        mark(mark_start)
        op(".11", ".11", 1030, ".12")
        jump(mark_loop)
        mark(mark_loop)
        emit("DO ,1 SUB .12 <- #1")
        op(".12", ".11", 1009, ".12")
        if n == 65536:
            emit("DO .14 <- .4~#2")
        else:
            emit(f"DO .14 <- .12~#{65536-n}")
        branch(".14", mark_loop, advance)
        mark(advance)
        increment(".11")
        op(".11", f"#{math.isqrt(n-1)+1}", 1010, ".14")
        branch(".14", scan_start, p)
        mark(scan_start)
        emit("DO .11 <- #2")
        jump(scan)
        mark(scan)
        emit("DO .14 <- ,1 SUB .11")
        branch(".14", out, scan_next)
        mark(out)
        emit("DO READ OUT .11")
        jump(scan_next)
        mark(scan_next)
        op(".11", f"#{n-1}", 1010, ".14")
        cont = new()
        branch(".14", done, cont)
        mark(cont)
        increment(".11")
        jump(scan)
        mark(done)
    emit("DO GIVE UP")
    if case == "startup": return "DO .1 <- #0\nPLEASE DO .2 <- #0\nDO GIVE UP\n"
    return "\n".join(line.replace("DO ", "PLEASE DO ", 1) if i % 4 == 0 else line for i,line in enumerate(lines))+"\n"
