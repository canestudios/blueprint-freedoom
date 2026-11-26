"""Rebuild this project's Blueprint assets for UE 5.8 from a UE 5.9 checkout of experiment/wasm.

    python tools/downgrade/convert.py --source C:/path/to/blueprint-freedoom-on-experiment-wasm

An engine opens assets saved by its own version or an older one, never a newer one, so the 5.9 assets cannot be
loaded here. The Blueprints are authored on experiment/wasm (tools/build.py needs 5.9's Blueprint toolsets); this
script carries them over as text:

1. builds the BlueprintTransfer editor plugin for both engines (once, into Saved/downgrade);
2. the 5.9 editor, on the source checkout, exports every struct and Blueprint under /Game/DoomBP as JSON
   (export_assets.py): struct members, Blueprint variables, components, class defaults, and each graph's nodes in the
   format the editor copies them in;
3. Content/DoomBP here is deleted, and the 5.8 editor rebuilds it from the JSON (import_assets.py) and saves it;
4. a new 5.8 editor loads the saved assets and exports them again, and the two exports must match (compare.py).

The plugin is loaded with -PLUGIN for the two runs only: the project stays a Blueprint project.
The exit code is 1 if an asset could not be rebuilt, does not compile, or differs from its source.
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
PLUGIN = REPO / "tools" / "downgrade" / "BlueprintTransfer" / "BlueprintTransfer.uplugin"
WORK = REPO / "Saved" / "downgrade"
ENGINES = {
    "5.8": Path(os.environ.get("UE58_ROOT", r"C:\Program Files\Epic Games\UE_5.8")),
    "5.9": Path(os.environ.get("UE59_ROOT", r"C:\Program Files\Epic Games\UE_5.9")),
}


BUILT: set[str] = set()  # the engines the plugin was built for in this run


def built_plugin(version: str, rebuild: bool) -> Path:
    out = WORK / f"plugin-{version}"
    if (rebuild and version not in BUILT) or not (out / "BlueprintTransfer.uplugin").exists():
        BUILT.add(version)
        uat = ENGINES[version] / "Engine" / "Build" / "BatchFiles" / "RunUAT.bat"
        print(f"building BlueprintTransfer for {version}")
        subprocess.run([str(uat), "BuildPlugin", f"-Plugin={PLUGIN}", f"-Package={out}", "-TargetPlatforms=Win64",
                        "-Rocket"], check=True, stdout=subprocess.DEVNULL)
    return out / "BlueprintTransfer.uplugin"


def run_script(version: str, project: Path, script: str, exchange: Path, rebuild: bool, report: str = "") -> None:
    """Runs one of this folder's editor scripts in the given engine, with the plugin, writing into `exchange`."""
    editor = ENGINES[version] / "Engine" / "Binaries" / "Win64" / "UnrealEditor-Cmd.exe"
    env = dict(os.environ, BLUEPRINT_TRANSFER_DIR=str(exchange))
    command = [str(editor), str(project), "-run=pythonscript", f"-script={Path(__file__).with_name(script)}",
               f"-PLUGIN={built_plugin(version, rebuild)}", "-unattended", "-nullrhi", "-nosplash", "-nop4", "-stdout",
               "-FullStdOutLogOutput"]
    print(f"{version}: {script} on {project}")
    log = WORK / f"{exchange.name}-{version}.log"
    with open(log, "w", encoding="utf-8", errors="replace") as handle:
        result = subprocess.run(command, env=env, stdout=handle, stderr=subprocess.STDOUT)
    # The commandlet fails when anything logged an error, compile errors included: a report, if any, says what.
    if result.returncode != 0 and not (report and (exchange / report).exists()):
        sys.exit(f"{script} failed ({result.returncode}); see {log}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--source", type=Path, required=True, help="a checkout of experiment/wasm (UE 5.9)")
    parser.add_argument("--rebuild-plugin", action="store_true", help="build the plugin again for both engines")
    args = parser.parse_args()

    source_project = next(args.source.resolve().glob("*.uproject"))
    target_project = next(REPO.glob("*.uproject"))
    exchange, roundtrip = WORK / "export", WORK / "roundtrip"
    for folder in (exchange, roundtrip):
        shutil.rmtree(folder, ignore_errors=True)
        folder.mkdir(parents=True)

    run_script("5.9", source_project, "export_assets.py", exchange, args.rebuild_plugin)
    manifest = json.loads((exchange / "manifest.json").read_text(encoding="utf-8"))
    print(f"exported {len(manifest['assets'])} assets from {manifest['engine']}")
    if manifest["unsupported"]:
        sys.exit("not supported: " + ", ".join(manifest["unsupported"]))

    shutil.rmtree(REPO / "Content" / manifest["root"].removeprefix("/Game/"), ignore_errors=True)
    run_script("5.8", target_project, "import_assets.py", exchange, args.rebuild_plugin, report="import-report.json")
    report = json.loads((exchange / "import-report.json").read_text(encoding="utf-8"))
    count = 0
    for stage, problems in list(report["problems"].items()) + [("compile", report["compile"])]:
        for path, text in problems.items():
            count += 1
            print(f"{stage} {path}:\n  " + text.replace("\n", "\n  "))
    if count:
        print(f"{count} assets with problems")
        return 1
    print("all assets rebuilt and compiled")

    # The saved assets, loaded by a new editor and exported again, must say what the source said.
    run_script("5.8", target_project, "export_assets.py", roundtrip, args.rebuild_plugin)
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
