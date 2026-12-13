"""Run the benchmarks in a packaged Shipping build of the Python game, its modules as bytecode or compiled.

    python bench/run_packaged_python.py [--native | --typed] [--package | --package-only] [--micro | --frames]
                                        [--source <unrealpy-freedoom checkout>]

A Shipping game runs only its StartupModule, so the benchmarks are packaged into the game. That happens in a copy
of the project (Saved/pybench/UnrealPyDoom), never in unrealpy-freedoom: its tracked files from `git archive`,
links to its plugins and imported Unreal assets, a copy of its extracted Freedoom data (staging requires
real files), and the package `doombench` (bench/packaged/doombench and
bench/python_bench.py) as the StartupModule. The copy's own `Config/DefaultUnrealPy.ini` picks the flavor (a
BuildCookRun -CustomConfig does not reach UnrealPy's staging):

- bytecode (UnrealPy's default): the game's modules ship as bytecode (`NativeModules` emptied). UnrealPy still
  compiles its own `ue` package with Cython, as every package does.
- `--native` (UnrealPy Native): the game's modules and the benchmarks compiled with Cython (`NativeModules`).
- `--typed`: everything UnrealPy can compile, compiled with Cython's annotation typing (`NativeAnnotationTyping`):
  the game's modules but doom.wad (below), the benchmarks, UnrealPy's `ue` package and `typing_extensions`, from
  canestudios' fork whose annotations hold at run time (4.16.0's do not). NumPy ships its own compiled modules;
  the standard library is the engine's.

Packages with the plugin's `unrealpy package --config Shipping` when the flavor has no package yet or with
`--package` (`--package-only` stops there), then starts the game without a renderer, stepping by a fixed 1/30 s.
Writes Saved/bench/python-shipping.json (bytecode), python-native.json or python-typed.json in the form of
python.json.
"""

from __future__ import annotations

import io
import json
import os
import stat
import shutil
import subprocess
import sys
import tarfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
COPY = REPO / "Saved" / "pybench" / "UnrealPyDoom"
OUT = REPO / "Saved" / "bench"
# Linked into the copy rather than copied: git ignores them in unrealpy-freedoom.
LINKS = ("Plugins/UnrealPy", "Plugins/ScriptCore", "Content/FreedoomLocal")
PROJECT_PYTHON = Path("Content/Python/unrealpy")
DATA = PROJECT_PYTHON / "doom_local_freedoom1"
DATA_SKIP = {"music", "sounds", "sprites", "saves"}  # the game reads these from Content, as on the web
STARTUP = "StartupModule=doom.game:play"
NATIVE = "+NativeModules=doom.*"
FLAVORS = {"bytecode": "python-shipping.json", "native": "python-native.json", "typed": "python-typed.json"}
# What each flavor adds to the project's NativeModules line (the bytecode flavor removes it).
FLAVOR_SETTINGS = {
    "native": ["+NativeModules=doombench.*"],
    "typed": [
        "+NativeModules=doombench.*",
        "+NativeDependencies=typing_extensions",
        "+NativeAnnotationTyping=doombench.*",
        "+NativeAnnotationTyping=ue.*",
        "+NativeAnnotationTyping=typing_extensions",
    ],
}
# Game modules the typed flavor compiles without annotation typing: Cython cannot compile doom.wad typed (its sRGB
# curve raises a double to a double, which Cython types as complex and then fails to turn into a float).
UNTYPED = {"wad"}
# typing_extensions 4.16.0 with annotations that hold under annotation typing (typed, 4.16.0's own import raises
# TypeError): branch cython-annotation-typing-4.16.0 of canestudios' fork, version 4.16.0+cython.1.
TYPING_EXTENSIONS_FORK = ("https://github.com/canestudios/typing_extensions",
                          "598c0e77838b785ec7ddbbecc5e7a2a6fe6f4962")


def is_junction(path: Path) -> bool:
    try:
        return getattr(path.lstat(), 'st_reparse_tag', 0) == stat.IO_REPARSE_TAG_MOUNT_POINT
    except FileNotFoundError:
        return False


def link(path: Path, target: Path) -> None:
    if path.exists() or is_junction(path):
        if is_junction(path) and Path(os.path.realpath(path)) == Path(os.path.realpath(target)):
            return
        if is_junction(path):
            path.rmdir()
        else:
            raise SystemExit(f"{path} exists and is not a link")
    path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["cmd", "/c", "mklink", "/J", str(path), str(target)], check=True, capture_output=True)


def prepare_copy(source: Path, flavor: str) -> None:
    """The copy of the project at the source's committed state, with the benchmark package and the flavor's
    settings."""
    source = source.resolve()
    extracted = source / DATA
    if not (extracted / "manifest.json").is_file():
        raise SystemExit(f"No extracted Freedoom data in {extracted}; import it in unrealpy-freedoom first")
    archive = subprocess.run(["git", "-C", str(source), "archive", "HEAD"], check=True, capture_output=True).stdout
    with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
        if f"{PROJECT_PYTHON.as_posix()}/doom/__init__.py" not in tar.getnames():
            raise SystemExit(f"{source}: commit the Freedoom Python sources under {PROJECT_PYTHON} before packaging")
        copy_root = COPY.resolve()
        if source.is_relative_to(copy_root) or not copy_root.is_relative_to(REPO.resolve()):
            raise SystemExit(f"Expected a benchmark copy inside {REPO}: {COPY}")
        content = COPY / "Content"
        # The benchmark writes Python under Content and links only the imported Unreal assets.
        if content.is_symlink():
            content.unlink()
        elif is_junction(content):
            content.rmdir()
        for relative in ("Python", "Content/Python", "Config", "Source"):
            path = COPY / relative
            if path.is_symlink():
                path.unlink()
            elif is_junction(path):
                path.rmdir()
            elif path.exists():
                if not path.resolve().is_relative_to(copy_root):
                    raise SystemExit(f"Expected a directory inside the benchmark copy: {path}")
                shutil.rmtree(path)
        COPY.mkdir(parents=True, exist_ok=True)
        tar.extractall(COPY, filter="data")
    for relative in LINKS:
        if relative == "Plugins/ScriptCore" and not (source / relative).is_dir():
            continue  # The Fab plugin includes ScriptCore.
        link(COPY / relative, Path(os.path.realpath(source / relative)))
    data = COPY / DATA
    shutil.copytree(extracted, data,
                    ignore=lambda folder, names: DATA_SKIP & set(names) if Path(folder) == extracted else set())
    bench = COPY / PROJECT_PYTHON / "doombench"
    shutil.copytree(REPO / "bench" / "packaged" / "doombench", bench)
    shutil.copyfile(REPO / "bench" / "python_bench.py", bench / "python_bench.py")
    config = COPY / "Config" / "DefaultUnrealPy.ini"
    text = config.read_text(encoding="utf-8")
    if text.count(STARTUP) != 1 or text.count(NATIVE) != 1:
        raise SystemExit(f"{config}: expected one {STARTUP!r} and one {NATIVE!r}")
    text = text.replace(STARTUP, "StartupModule=doombench:main")
    added = list(FLAVOR_SETTINGS.get(flavor, []))
    if flavor == "typed":
        modules = sorted(path.stem for path in (COPY / PROJECT_PYTHON / "doom").glob("*.py"))
        added += [f"+NativeAnnotationTyping=doom.{name}" for name in modules if name not in UNTYPED | {"__init__"}]
    text = text.replace(NATIVE, "\n".join([NATIVE, *added]) if added else "")
    config.write_text(text, encoding="utf-8")
    if flavor == "typed":
        url, rev = TYPING_EXTENSIONS_FORK
        pyproject = COPY / "pyproject.toml"
        pyproject.write_text(pyproject.read_text(encoding="utf-8")
                             + f'\n[tool.uv.sources]\ntyping-extensions = {{ git = "{url}", rev = "{rev}" }}\n',
                             encoding="utf-8")
        subprocess.run(["uv", "lock", "-q"], cwd=COPY, check=True)  # packaging syncs with --locked


def archive_dir(flavor: str) -> Path:
    return COPY / "Saved" / f"Packaged-{flavor}"


def game(flavor: str) -> Path:
    return archive_dir(flavor) / "Windows" / "UnrealPyDoom.exe"


def package(flavor: str) -> int:
    log = OUT / f"package-python-{flavor}.log"
    launcher = Path(os.path.realpath(COPY / "Plugins" / "UnrealPy")) / "Tools" / "unrealpy.cmd"
    command = [str(launcher), "package", "--config", "Shipping", "--archive-dir", str(archive_dir(flavor))]
    print(f"packaging the {flavor} flavor (log in {log})")
    with log.open("w", encoding="utf-8", errors="replace") as out:
        code = subprocess.run(command, cwd=COPY, stdout=out, stderr=subprocess.STDOUT).returncode
    if code != 0:
        print(f"packaging failed: exit {code}; see {log}")
    return code


def main(argv: list[str]) -> int:
    flavor = "typed" if "--typed" in argv else "native" if "--native" in argv else "bytecode"
    source = Path(argv[argv.index("--source") + 1]) if "--source" in argv else REPO.parent / "unrealpy-freedoom"
    parts = [part for part in ("micro", "frames") if f"--{part}" in argv] or ["micro", "frames"]
    OUT.mkdir(parents=True, exist_ok=True)
    if "--package" in argv or "--package-only" in argv or not game(flavor).exists():
        prepare_copy(source, flavor)
        code = package(flavor)
        if code != 0 or "--package-only" in argv:
            return code
    target = OUT / FLAVORS[flavor]
    previous = json.loads(target.read_text(encoding="utf-8")) if target.exists() else {}
    fresh = OUT / f"python-{flavor}-run.json"
    fresh.unlink(missing_ok=True)
    env = dict(
        os.environ, DOOM_IWAD="freedoom1", BENCH_SPEC=str(REPO / "bench" / "benches.json"),
        BENCH_PARTS=",".join(parts), BENCH_RESULT=str(fresh),
    )
    command = [
        str(game(flavor)), "-nullrhi", "-unattended", "-nosplash", "-nopause",
        # Every frame advances the game by exactly 1/30 s, as on the other sides (a Shipping game takes no -FPS, so its fixed step stays the engine's 1/30 s).
        "-UseFixedTimeStep", "-FPS=30",
    ]
    print(f"running the packaged {flavor} game")
    try:
        code = subprocess.run(command, cwd=game(flavor).parent, env=env, stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL, timeout=3 * 3600).returncode
    except subprocess.TimeoutExpired:
        subprocess.run(["taskkill", "/F", "/IM", "UnrealPyDoom-Win64-Shipping.exe"], capture_output=True)
        print("the game did not finish within three hours")
        return 1
    result = json.loads(fresh.read_text(encoding="utf-8")) if fresh.exists() else {}
    value = result.get("value")
    if not isinstance(value, dict):
        print(f"exit {code}; no result: {json.dumps(result)[:4000]}")
        return code or 1
    merged = previous if len(parts) < 2 else {}
    if "frames" in parts:
        merged.pop("_frame", None)
    merged.update(value)
    target.write_text(json.dumps(merged, indent=1), encoding="utf-8")
    fresh.unlink()
    print(f"exit {code}; compiled modules: {value.get('_compiled')} ({value.get('_loaded_from')}); results in {target}")
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
