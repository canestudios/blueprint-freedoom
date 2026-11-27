# Runs inside an editor (convert.py starts it): writes every asset under the root as JSON, with a manifest. The 5.9
# editor exports the source; the 5.8 editor exports the rebuilt assets again, for the comparison.
import json
import os

import unreal

OUT = os.environ["BLUEPRINT_TRANSFER_DIR"]
ROOT = os.environ.get("BLUEPRINT_TRANSFER_ROOT", "/Game/DoomBP")
lib = unreal.BlueprintTransferLibrary

manifest = {"root": ROOT, "engine": unreal.SystemLibrary.get_engine_version(), "assets": [], "unsupported": []}
for asset in sorted(unreal.EditorAssetLibrary.list_assets(ROOT, recursive=True, include_folder=False)):
    package = asset.split(".")[0]
    obj = unreal.load_asset(package)
    if isinstance(obj, unreal.UserDefinedStruct):
        kind, text = "struct", lib.export_struct(obj)
    elif isinstance(obj, unreal.Blueprint):
        kind, text = "blueprint", lib.export_blueprint(obj)
        unsupported = json.loads(text)["unsupported"]
        if unsupported:
            manifest["unsupported"].append(package + " (" + ", ".join(unsupported) + ")")
            continue
    else:
        manifest["unsupported"].append(package + " (" + obj.get_class().get_name() + ")")
        continue
    file = package[len(ROOT):].lstrip("/") + ".json"
    path = os.path.join(OUT, file)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)
    manifest["assets"].append({"path": package, "kind": kind, "file": file})

with open(os.path.join(OUT, "manifest.json"), "w", encoding="utf-8") as handle:
    json.dump(manifest, handle, indent=1)
unreal.log("BlueprintTransfer: exported %d assets" % len(manifest["assets"]))
