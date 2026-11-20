"""What Python gives the game for free and a Blueprint has to spell out: loading by path, a binary heap."""

from doom.data import HeapItem


def load_object(path: str) -> Object:
    """The asset at `path` (as `ue.load_object`): None when there is none."""
    return KismetSystemLibrary.LoadAsset_Blocking(
        KismetSystemLibrary.Conv_SoftObjPathToSoftObjRef(KismetSystemLibrary.MakeSoftObjectPath(path))
    )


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
