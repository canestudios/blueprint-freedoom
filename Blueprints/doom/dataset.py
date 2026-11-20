"""The data set the game plays: the content root its assets were imported under, and its baked manifest."""

from doom import pylib
from doom.data import ManifestData, MapData

# Unreal content root of the imported data set (the retail one when it was imported, else Freedoom).
CONTENT: Global[str] = "/Game/FreedoomLocal"
_manifest: Global[ManifestData] = None


def manifest() -> ManifestData:
    """The data set's manifest: its maps, their titles and par times."""
    if _manifest is None:
        retail = cast(ManifestData, pylib.load_object("/Game/DoomLocal/bp/manifest.manifest"))
        if retail is not None:
            CONTENT = "/Game/DoomLocal"
            _manifest = retail
        else:
            _manifest = cast(ManifestData, pylib.load_object(CONTENT + "/bp/manifest.manifest"))
    return _manifest


def save_root() -> str:
    """Where the saves of this data set go. Python's is the data set's extraction folder, which holds
    saves/slot-<n>.json; the engine keeps every SaveGame slot in Saved/SaveGames, so here it is a name that the
    data set's slot names start with: its content folder's ("FreedoomLocal")."""
    manifest()
    return CONTENT[6:]


def load_map(marker: str) -> MapData:
    """One map of the data set (what the Python game reads from `<marker>.json`)."""
    manifest()
    return cast(MapData, pylib.load_object(CONTENT + "/bp/" + marker + "." + marker))
