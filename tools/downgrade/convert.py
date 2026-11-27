"""Rebuild this project's Blueprint assets for UE 5.8 from a UE 5.9 checkout of experiment/wasm.

    python tools/downgrade/convert.py --source C:/path/to/blueprint-freedoom-on-experiment-wasm

An engine opens assets saved by its own version or an older one, never a newer one, so the 5.9 assets cannot be
loaded here. The Blueprints are authored on experiment/wasm (tools/build.py writes graphs with 5.9's
BlueprintToolsets); this script carries them over as text:

1. checks that both checkouts have the same Blueprints/doom sources, and builds the BlueprintTransfer editor plugin
   for both engines into Saved/downgrade (again when its sources are newer than the build);
2. the 5.9 editor, on the source checkout, exports every struct and Blueprint under /Game/DoomBP as JSON
   (export_assets.py): struct members, Blueprint variables, components, class defaults, and each graph's nodes in the
   format the editor copies them in;
3. Content/DoomBP here is deleted, and the 5.8 editor rebuilds it from the JSON (import_assets.py) and saves it;
4. a new 5.8 editor loads the saved assets and exports them again, and the two exports must match (compare.py).

The plugin is loaded with -PLUGIN for these three editor runs only: the project stays a Blueprint project. The exit
code is 1 if an asset could not be rebuilt, has a compile error, or differs from its source; compile warnings are
listed. UE58_ROOT and UE59_ROOT override the engines' launcher paths.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

from compare import compare

REPO = Path(__file__).resolve().parents[2]
PLUGIN_DIR = REPO / "tools" / "downgrade" / "BlueprintTransfer"
WORK = REPO / "Saved" / "downgrade"
ENGINES = {
    "5.8": Path(os.environ.get("UE58_ROOT", r"C:\Program Files\Epic Games\UE_5.8")),
    "5.9": Path(os.environ.get("UE59_ROOT", r"C:\Program Files\Epic Games\UE_5.9")),
}
EDITOR_TIMEOUT = 3600  # seconds; a conversion takes a few minutes


def build_plugin(version: str, rebuild: bool) -> Path:
    """The plugin built for one engine, built first when missing, older than its sources, or asked for."""
    out = WORK / f"plugin-{version}"
    built = out / "BlueprintTransfer.uplugin"
    sources = [p for p in PLUGIN_DIR.rglob("*") if p.is_file()]
    if rebuild or not built.exists() or max(p.stat().st_mtime for p in sources) > built.stat().st_mtime:
        uat = ENGINES[version] / "Engine" / "Build" / "BatchFiles" / "RunUAT.bat"
        log = WORK / f"plugin-{version}.log"
        print(f"building BlueprintTransfer for {version} (log in {log})")
        with open(log, "w", encoding="utf-8", errors="replace") as handle:
            result = subprocess.run([str(uat), "BuildPlugin", f"-Plugin={PLUGIN_DIR / 'BlueprintTransfer.uplugin'}",
                                     f"-Package={out}", "-TargetPlatforms=Win64", "-Rocket"],
                                    stdout=handle, stderr=subprocess.STDOUT)
        if result.returncode != 0:
            sys.exit(f"the plugin did not build for {version}; see {log}")
    return built


def run_script(version: str, project: Path, script: str, exchange: Path, plugin: Path) -> int:
    """Runs one of this folder's editor scripts in the given engine, with the plugin, writing into `exchange`."""
    editor = ENGINES[version] / "Engine" / "Binaries" / "Win64" / "UnrealEditor-Cmd.exe"
    env = dict(os.environ, BLUEPRINT_TRANSFER_DIR=str(exchange))
    # One command line, quoted the way the engine reads its switches, so that paths may have spaces.
    command = (f'"{editor}" "{project}" -run=pythonscript -script="{Path(__file__).with_name(script)}" '
               f'-PLUGIN="{plugin}" -unattended -nullrhi -nosplash -nop4 -stdout -FullStdOutLogOutput')
    print(f"{version}: {script} on {project}")
    log = WORK / f"{Path(script).stem}-{version}.log"
    with open(log, "w", encoding="utf-8", errors="replace") as handle:
        result = subprocess.run(command, env=env, stdout=handle, stderr=subprocess.STDOUT, timeout=EDITOR_TIMEOUT)
    return result.returncode


def different_sources(source: Path) -> list[str]:
    """The files of Blueprints/doom that differ between the source checkout and this one, line endings aside."""
    ours, theirs = REPO / "Blueprints" / "doom", source / "Blueprints" / "doom"
    names = {p.relative_to(ours) for p in ours.rglob("*.py")} | {p.relative_to(theirs) for p in theirs.rglob("*.py")}

    def text(path: Path) -> bytes | None:
        return path.read_bytes().replace(b"\r\n", b"\n") if path.exists() else None

    return sorted(str(n) for n in names if text(ours / n) is None or text(ours / n) != text(theirs / n))


def source_commit(source: Path) -> str:
    def git(*args: str) -> str:
        return subprocess.run(["git", "-C", str(source), *args], capture_output=True, text=True).stdout.strip()

    return git("rev-parse", "--short", "HEAD") + (" with local changes" if git("status", "--porcelain") else "")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--source", type=Path, required=True, help="a checkout of experiment/wasm (UE 5.9)")
    parser.add_argument("--rebuild-plugin", action="store_true", help="build the plugin again for both engines")
    parser.add_argument("--allow-different-sources", action="store_true",
                        help="convert even when the two checkouts' Blueprints/doom differ")
    args = parser.parse_args()
    source = args.source.resolve()

    differing = different_sources(source)
    if differing and not args.allow_different_sources:
        sys.exit("Blueprints/doom differs between the checkouts (" + ", ".join(differing) + "): bring the sources "
                 "in step first, or pass --allow-different-sources")
    WORK.mkdir(parents=True, exist_ok=True)
    plugins = {version: build_plugin(version, args.rebuild_plugin) for version in ENGINES}

    source_project = next(source.glob("*.uproject"))
    target_project = next(REPO.glob("*.uproject"))
    exchange, roundtrip = WORK / "export", WORK / "roundtrip"
    for folder in (exchange, roundtrip):
        shutil.rmtree(folder, ignore_errors=True)
        folder.mkdir(parents=True)

    commit = source_commit(source)
    if run_script("5.9", source_project, "export_assets.py", exchange, plugins["5.9"]) != 0:
        sys.exit(f"the export failed; see {WORK / 'export_assets-5.9.log'}")
    manifest = json.loads((exchange / "manifest.json").read_text(encoding="utf-8"))
    print(f"exported {len(manifest['assets'])} assets from {manifest['engine']}, source {commit}")
    (WORK / "source.txt").write_text(f"{source}\n{commit}\n{manifest['engine']}\n", encoding="utf-8")
    if manifest["unsupported"]:
        sys.exit("not supported: " + ", ".join(manifest["unsupported"]))

    root = manifest["root"]
    if not root.startswith("/Game/") or not root.removeprefix("/Game/").strip("/") or ".." in root:
        sys.exit(f"refusing to replace {root}: not a folder under /Game")
    target = REPO / "Content" / root.removeprefix("/Game/")
    if target.exists():
        shutil.rmtree(target)
    code = run_script("5.8", target_project, "import_assets.py", exchange, plugins["5.8"])
    report_file = exchange / "import-report.json"
    if not report_file.exists():
        sys.exit(f"the import failed ({code}); see {WORK / 'import_assets-5.8.log'}")
    report = json.loads(report_file.read_text(encoding="utf-8"))
    for path, text in report["warnings"].items():
        print(f"warning {path}:\n  " + text.replace("\n", "\n  "))
    count = 0
    for stage, problems in list(report["problems"].items()) + [("compile", report["compile"])]:
        for path, text in problems.items():
            count += 1
            print(f"{stage} {path}:\n  " + text.replace("\n", "\n  "))
    if count:
        print(f"{count} assets with problems")
        return 1
    # The commandlet fails when anything logged an error; with nothing in the report, the log says what.
    if code != 0:
        sys.exit(f"the import editor logged errors ({code}); see {WORK / 'import_assets-5.8.log'}")
    print("all assets rebuilt and compiled")

    # The saved assets, loaded by a new editor and exported again, must say what the source said.
    if run_script("5.8", target_project, "export_assets.py", roundtrip, plugins["5.8"]) != 0:
        sys.exit(f"the export of the result failed; see {WORK / 'export_assets-5.8.log'}")
    differences, kinds = compare(exchange, roundtrip)
    (WORK / "compare.txt").write_text("\n".join(differences), encoding="utf-8")
    if differences:
        print(f"the result differs from the source ({WORK / 'compare.txt'}):")
        for kind, number in kinds.most_common():
            print(f"  {number:6d}  {kind}")
        return 1
    print("the result, loaded again, matches the source")
    return 0


if __name__ == "__main__":
    sys.exit(main())
