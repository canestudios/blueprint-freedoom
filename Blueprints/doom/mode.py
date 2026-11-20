from doom import geometry, pylib
from doom.common import xy
from doom.data import HeapItem, IntPair, NoiseEdge, NoiseList, Portal, PortalList, RoutePath
from doom.level import LevelRuntime
from doom.rules import MONSTER_INFO

ROUTE_BUDGET = 4  # Path searches the monsters may start per frame; the others retry on their next think.
ADVANCE_DELAY = 8.0  # seconds the co-op intermission lasts before everyone moves on


class DoomHangarMode(LevelRuntime):
    """The simulation: runs on the server (or in the standalone game) and nowhere else."""

    sound_targets: dict[int, Actor]
    sound_graph: dict[int, NoiseList]
    sound_graph_ready: bool
    portals: dict[int, PortalList]
    route_cache: dict[int, RoutePath]

    def noise_graph(self) -> None:
        """Sector -> (neighbour sector, line, blocks sound) for every two-sided line (built on first use)."""
        if self.sound_graph_ready:
            return
        self.sound_graph.clear()
        for index, line in enumerate(self.data.lines):
            if line.left == 65535 or not line.flags & 4:
                continue
            a = self.data.sides[line.right].sector
            b = self.data.sides[line.left].sector
            blocks = bool(line.flags & 64)
            self.sound_graph[a].items.append(NoiseEdge(b, index, blocks))
            self.sound_graph[b].items.append(NoiseEdge(a, index, blocks))
        self.sound_graph_ready = True

    def noise_alert(self, source: Actor) -> None:
        """Wake the monsters that hear `source`: its sound spreads from sector to sector through open
        two-sided lines, and only one sound-blocking line may lie on the way."""
        self.noise_graph()
        x, y = xy(source)
        seen: dict[int, int] = {}  # sector -> sound-blocking lines crossed to reach it
        start = self.sector_at(x, y)
        seen[start] = 0
        stack: list[IntPair] = [IntPair(start, 0)]
        while stack:
            top = stack.pop()
            sector = top.a
            blocks = top.b
            self.sound_targets[sector] = source
            for edge in self.sound_graph[sector].items:
                line = self.data.lines[edge.line]
                front = self.data.sides[line.right].sector
                back = self.data.sides[line.left].sector
                opening = min(geometry.ceiling(self, front), geometry.ceiling(self, back)) - max(
                    self.sector_floor(front), self.sector_floor(back)
                )
                if opening <= 0:
                    continue
                if edge.blocks and blocks:
                    continue
                reached = blocks + (1 if edge.blocks else 0)
                if edge.other in seen and seen[edge.other] <= reached:
                    continue
                seen[edge.other] = reached
                stack.append(IntPair(edge.other, reached))

    def build_portals(self) -> None:
        """Sector graph for the monsters' path search, built once per level from the two-sided linedefs."""
        # A monster fits through a line only if it is wider than its diameter; portal = line midpoint.
        narrowest = 16
        first = True
        for kind in MONSTER_INFO:
            radius = MONSTER_INFO[kind].radius
            if radius and (first or radius < narrowest):
                narrowest = radius
                first = False
        narrowest = 2 * narrowest
        self.portals.clear()
        for line in self.data.lines:
            if line.left == 65535 or line.right == 65535:
                continue
            front = self.data.sides[line.right].sector
            back = self.data.sides[line.left].sector
            a = self.data.vertices[line.a]
            b = self.data.vertices[line.b]
            if front == back or math.hypot(b.x - a.x, b.y - a.y) < narrowest:
                continue
            self.portals[front].items.append(Portal(back, (a.x + b.x) / 2, (a.y + b.y) / 2))
            self.portals[back].items.append(Portal(front, (a.x + b.x) / 2, (a.y + b.y) / 2))
        self.route_version = -1
        self.route_cache.clear()

    def portal_open(self, a: int, b: int) -> bool:
        """Can a monster walk between two adjacent sectors right now (live floors and ceilings)?"""
        floor_a = self.sector_floor(a)
        floor_b = self.sector_floor(b)
        if abs(floor_a - floor_b) > 24:
            return False
        return min(geometry.ceiling(self, a), geometry.ceiling(self, b)) - max(floor_a, floor_b) >= 56

    def route(self, start: Vector2D, end: Vector2D) -> list[Vector2D]:
        """Portal points from start to end over the sector graph, then the goal; [] when unreachable."""
        # The graph search is only used by the enemy AI; level geometry stays exact.
        if self.route_version != self.geo_version:
            self.route_version = self.geo_version
            self.route_cache.clear()
        origin = self.sector_at(start.x, start.y)
        goal = self.sector_at(end.x, end.y)
        path: list[Vector2D] = []
        if origin == goal:
            path.append(end)
            return path
        key = origin * 65536 + goal
        if key not in self.route_cache:
            found, points = self.search_portals(origin, goal, start, end)
            self.route_cache[key] = RoutePath(found, points)
        cached = self.route_cache[key]
        if not cached.found:
            return path
        path = cached.points
        path.append(end)
        return path

    def search_portals(self, origin: int, goal: int, start: Vector2D, end: Vector2D) -> tuple[bool, list[Vector2D]]:
        points: dict[int, Vector2D] = {}
        costs: dict[int, float] = {}
        parents: dict[int, int] = {}
        queue: list[HeapItem] = []
        closed: set[int] = set()
        path: list[Vector2D] = []
        points[origin] = start
        costs[origin] = 0.0
        pylib.heappush(queue, 0.0, origin)
        while queue:
            sector = pylib.heappop(queue).value
            if sector in closed:
                continue
            closed.add(sector)
            if sector == goal:
                while sector != origin:
                    path.append(points[sector])
                    sector = parents[sector]
                KismetArrayLibrary.Array_Reverse(path)
                return True, path
            here = points[sector]
            for portal in self.portals[sector].items:
                if portal.other in closed or not self.portal_open(sector, portal.other):
                    continue
                cost = costs[sector] + math.hypot(portal.x - here.x, portal.y - here.y)
                if cost < costs.get(portal.other, math.inf):
                    costs[portal.other] = cost
                    parents[portal.other] = sector
                    points[portal.other] = KismetMathLibrary.MakeVector2D(portal.x, portal.y)
                    pylib.heappush(queue, cost + math.hypot(end.x - portal.x, end.y - portal.y), portal.other)
        return False, path
