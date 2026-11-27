# Runs inside the older editor (convert.py starts it): rebuilds the assets export_assets.py wrote, then saves them.
#
# The order matters. Structs are created empty, then Blueprints, parents first, so that every type exists; then the
# structs are filled, the ones they contain first. Each Blueprint first gets its declarations (variables, components,
# function entries and results, events) and is compiled, so that every class has all its functions and variables
# before any body refers to them; then all bodies are pasted and everything compiles again. Class defaults come
# last, onto compiled classes.
import json
import os
import re

import unreal

DIR = os.environ["BLUEPRINT_TRANSFER_DIR"]
lib = unreal.BlueprintTransferLibrary

with open(os.path.join(DIR, "manifest.json"), encoding="utf-8") as handle:
    manifest = json.load(handle)
data = {}
for item in manifest["assets"]:
    with open(os.path.join(DIR, item["file"]), encoding="utf-8") as handle:
        data[item["path"]] = handle.read()

report = {"problems": {}, "compile": {}, "warnings": {}}


def note(stage, path, text):
    if text:
        report["problems"].setdefault(stage, {})[path] = text


def ordered(paths, depends_on):
    """Paths with what each depends on (among the paths) first."""
    done, seen = [], set()

    def visit(path):
        if path in seen:
            return
        seen.add(path)
        for other in depends_on(path):
            if other in paths and other != path:
                visit(other)
        done.append(path)

    for path in paths:
        visit(path)
    return done


def package_of(object_path):
    return object_path.split(".")[0]


structs = [item["path"] for item in manifest["assets"] if item["kind"] == "struct"]
blueprints = [item["path"] for item in manifest["assets"] if item["kind"] == "blueprint"]
parsed = {path: json.loads(data[path]) for path in blueprints}

made = {}
for path in structs:
    made[path] = lib.create_struct(path)
    if made[path] is None:
        note("create", path, "could not create")
structs = [path for path in structs if made[path] is not None]
order = ordered(blueprints, lambda p: [package_of(parsed[p]["parent"])])
for path in order:
    parent = unreal.load_object(None, parsed[path]["parent"])
    if parent is None:
        note("create", path, "no parent class " + parsed[path]["parent"])
        continue
    made[path] = lib.create_blueprint(path, parent, parsed[path]["type"])
    if made[path] is None:
        note("create", path, "could not create")
order = [path for path in order if made.get(path) is not None]

# Struct members can be Blueprint classes: the structs are filled once those exist.
for path in ordered(structs, lambda p: {package_of(m) for m in re.findall(r"/Game/[^'\"\s,)]+", data[p])}):
    note("structs", path, lib.import_struct(made[path], data[path]))

for path in order:
    note("declarations", path, lib.import_declarations(made[path], data[path]))
    lib.compile(made[path])
for path in order:
    note("bodies", path, lib.import_bodies(made[path], data[path]))
for path in order:
    lib.compile(made[path])
for path in order:
    note("defaults", path, lib.import_defaults(made[path], data[path]))
for path in order:
    lines = lib.compile(made[path]).splitlines()
    errors = [line.removeprefix("error: ") for line in lines if line.startswith("error: ")]
    warnings = [line.removeprefix("warning: ") for line in lines if line.startswith("warning: ")]
    if errors:
        report["compile"][path] = "\n".join(errors)
    if warnings:
        report["warnings"][path] = "\n".join(warnings)

if not unreal.EditorAssetLibrary.save_directory(manifest["root"], only_if_is_dirty=False, recursive=True):
    note("save", manifest["root"], "could not save every asset")
with open(os.path.join(DIR, "import-report.json"), "w", encoding="utf-8") as handle:
    json.dump(report, handle, indent=1)
unreal.log("BlueprintTransfer: imported %d structs and %d Blueprints" % (len(structs), len(order)))
