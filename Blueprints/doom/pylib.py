"""What Python gives the game for free and a Blueprint has to spell out: loading by path, a binary heap, list
equality."""

from doom.data import HeapItem


def load_object(path: str) -> Object:
    """The asset at `path` (as `ue.load_object`): None when there is none."""
    return KismetSystemLibrary.LoadAsset_Blocking(
        KismetSystemLibrary.Conv_SoftObjPathToSoftObjRef(KismetSystemLibrary.MakeSoftObjectPath(path))
    )


def pattern_element(pattern: str, p: int, c: str) -> tuple[int, bool]:
    """The pattern element at `p` (a character, `?` or a `[...]` class): how many characters of the pattern it
    takes, and whether character `c` matches it."""
    if pattern[p] == "?":
        return 1, True
    if pattern[p] == "[":
        i = p + 1
        negate = False
        if i < len(pattern) and pattern[i] == "!":
            negate = True
            i += 1
        end = -1
        j = i + 1 if i < len(pattern) and pattern[i] == "]" else i  # a ] first in the class is a character
        while j < len(pattern):
            if pattern[j] == "]":
                end = j
                break
            j += 1
        if end < 0:
            return 1, c == "["  # no closing bracket: a plain [
        code = KismetStringLibrary.GetCharacterAsNumber(c, 0)
        hit = False
        k = i
        while k < end:
            if k + 2 < end and pattern[k + 1] == "-":
                low = KismetStringLibrary.GetCharacterAsNumber(pattern, k)
                high = KismetStringLibrary.GetCharacterAsNumber(pattern, k + 2)
                if low <= code and code <= high:
                    hit = True
                k += 3
            else:
                if pattern[k] == c:
                    hit = True
                k += 1
        return end + 1 - p, hit != negate
    return 1, pattern[p] == c


def fnmatchcase(name: str, pattern: str) -> bool:
    """`fnmatch.fnmatchcase`: `*`, `?` and `[...]` classes (ranges, `!` to negate), with case."""
    n = 0
    p = 0
    star = -1
    mark = 0
    while n < len(name):
        if p < len(pattern) and pattern[p] == "*":
            star = p
            mark = n
            p += 1
            continue
        if p < len(pattern):
            width, ok = pattern_element(pattern, p, name[n])
            if ok:
                p += width
                n += 1
                continue
        if star < 0:
            return False
        p = star + 1  # the last * takes one more character
        mark += 1
        n = mark
    while p < len(pattern) and pattern[p] == "*":
        p += 1
    return p == len(pattern)


def same_ints(a: list[int], b: list[int]) -> bool:
    """`a == b` of two lists of ints."""
    if len(a) != len(b):
        return False
    for i in range(len(a)):
        if a[i] != b[i]:
            return False
    return True


def same_floats(a: list[float], b: list[float]) -> bool:
    """`a == b` of two lists of floats."""
    if len(a) != len(b):
        return False
    for i in range(len(a)):
        if a[i] != b[i]:
            return False
    return True


def heappush(heap: list[HeapItem], cost: float, value: int) -> None:
    """`heapq.heappush` of (cost, value)."""
    heap.append(HeapItem(cost, value))
    child = len(heap) - 1
    while child > 0:
        parent = (child - 1) // 2
        if heap[parent].cost < heap[child].cost or (
            heap[parent].cost == heap[child].cost and heap[parent].value <= heap[child].value
        ):
            break
        held = heap[parent]
        heap[parent] = heap[child]
        heap[child] = held
        child = parent


def heappop(heap: list[HeapItem]) -> HeapItem:
    """`heapq.heappop`: the smallest (cost, value)."""
    top = heap[0]
    last = heap.pop()
    count = len(heap)
    if count == 0:
        return top
    heap[0] = last
    parent = 0
    while True:
        child = 2 * parent + 1
        if child >= count:
            break
        other = child + 1
        if other < count and (
            heap[other].cost < heap[child].cost
            or (heap[other].cost == heap[child].cost and heap[other].value < heap[child].value)
        ):
            child = other
        if heap[parent].cost < heap[child].cost or (
            heap[parent].cost == heap[child].cost and heap[parent].value <= heap[child].value
        ):
            break
        held = heap[parent]
        heap[parent] = heap[child]
        heap[child] = held
        parent = child
    return top
