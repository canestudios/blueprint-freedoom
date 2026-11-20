"""The game instance: where the Blueprint game keeps what Python keeps in module variables."""


class DoomGlobals(GameInstance):
    """Holds every module's tables and state (the build adds them as variables, and `init_tables` fills
    them when the game starts), and spawns actors for the function libraries, which have no world."""

    def spawn_actor(self, kind: Class[Actor], location: Vector, rotation: Rotator) -> Actor:
        return spawn(kind, location, rotation)
