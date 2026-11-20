"""The Doom level on one machine: map data, materials, geometry and the queries over them.

`LevelRuntime` is the base class of the game mode (the server, or the standalone game) and of the game state
(the client, which has no game mode): both build the same native geometry from the same map, and the sound,
effect and sector queries the rest of the game makes through `mode_now()` mean the same on either side.
"""

from doom import dataset, specials
from doom.data import MapData, SectorHit
from doom.records import Ceiling, Door, Mover


class LevelRuntime(Actor):
    """Level state and queries shared by `DoomHangarMode` and `DoomGameState`."""

    data: MapData
    marker: str
    skill: int
    doors: dict[int, Door]
    movers: dict[int, Mover]
    ceilings: dict[int, Ceiling]
    sector_cache: dict[int, SectorHit]
    geo_version: int
    route_version: int
    route_budget: int
    elapsed: float
    level_clock: float

    def load_data(self, marker: str) -> None:
        self.marker = marker
        self.data = dataset.load_map(marker)

    def sector_at(self, x: float, y: float) -> int:
        key = round(x) * 46341 + round(y)
        cached, found = self.sector_cache.find(key)
        if found and cached.x == x and cached.y == y:
            return cached.sector
        sector = self.locate_sector(x, y)
        if len(self.sector_cache) > 4096:
            self.sector_cache.clear()
        self.sector_cache[key] = SectorHit(x, y, sector)
        return sector

    def locate_sector(self, x: float, y: float) -> int:
        index = len(self.data.nodes) - 1 if self.data.nodes else 0x8000
        while not index & 0x8000:
            node = self.data.nodes[index]
            index = node.right if node.dx * (y - node.y) - node.dy * (x - node.x) <= 0 else node.left
        leaf = self.data.leaves[index & 0x7FFF]
        seg = self.data.segs[leaf.first]
        line = self.data.lines[seg.line]
        return self.data.sides[line.right if seg.side == 0 else line.left].sector

    def sector_floor(self, index: int) -> float:
        mover = self.movers.get(index)
        return self.data.sectors[index].floor + (mover.offset if mover else 0.0)

    def floor(self, x: float, y: float) -> float:
        return self.sector_floor(self.sector_at(x, y))

    def neighbours(self, index: int) -> set[int]:
        found: set[int] = set()
        for line in self.data.lines:
            if line.left != 65535:
                a = self.data.sides[line.right].sector
                b = self.data.sides[line.left].sector
                if index == a or index == b:
                    found.add(b if a == index else a)
        found.discard(index)
        return found

    def plan_movers(self) -> None:
        specials.plan(self)

    def lowest_floor(self, index: int) -> float:
        floor = self.data.sectors[index].floor
        mover = self.movers.get(index)
        return floor + min(0.0, mover.target) if mover else floor

    def build_portals(self) -> None:
        """The monsters' path graph; only the simulation (the game mode) has one."""
