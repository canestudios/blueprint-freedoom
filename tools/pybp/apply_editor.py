# Runs inside the editor (the MCP's execute_python): applies one phase of the build plan.
# build.py prepends `PLAN`, `PHASE` and `ARGS`; `unreal`, `asyncio` and `call_tool` are provided by the tool.
import json
import re

BEL = unreal.BlueprintEditorLibrary
EAL = unreal.EditorAssetLibrary
STRUCTS = "EditorToolset.UserDefinedStructToolset."
DSL = "BlueprintToolsets.BlueprintDslToolset."
BASIC = {"int": "int", "float": "double", "bool": "bool", "str": "string", "name": "name", "byte": "byte",
         "text": "text"}
BASIC_STRUCTS = ("Vector", "Rotator", "Transform", "Vector2D", "LinearColor")

with open(PLAN, encoding="utf-8") as handle:
    plan = json.load(handle)
report = {"errors": [], "done": []}


def asset_ref(path):
    return path + "." + path.rsplit("/", 1)[-1]


def engine_class(name):
    found = getattr(unreal, name, None)
    if found is None:
        raise RuntimeError("no engine class " + name)
    return found.static_class()


def class_of(name):
    """The UClass a source name stands for: a Blueprint of the plan, else an engine class."""
    if name in plan["class_paths"]:
        path = plan["class_paths"][name]
        return unreal.load_object(None, asset_ref(path) + "_C")
    return engine_class(name)


def blueprint(path):
    return unreal.load_asset(path)


async def ensure_blueprints():
    for item in plan["blueprints"]:
        if not EAL.does_asset_exist(item["path"]):
            created = BEL.create_blueprint_asset_with_parent(item["path"], class_of(item["parent"]))
            if created is None:
                report["errors"].append("could not create " + item["path"])
                continue
            BEL.compile_blueprint(created)
            report["done"].append("created " + item["path"])
        await asyncio.sleep(0)


async def ensure_structs():
    for item in plan["structs"]:
        folder, name = item["path"].rsplit("/", 1)
        if not EAL.does_asset_exist(item["path"]):
            await call_tool(STRUCTS + "Create", folderPath=folder, assetName=name)
            report["done"].append("created " + item["path"])
        ref = {"refPath": asset_ref(item["path"])}
        existing = await call_tool(STRUCTS + "ListVariables", struct=ref)
        have = {v["name"]: v for v in existing}
        wanted = [f["name"] for f in item["fields"]]
        for field in item["fields"]:
            current = have.get(field["name"])
            if current is not None and (
                current["elementType"].replace(" ", "") != field["element"].replace(" ", "")
                or current["containerType"] != field["container"]
            ):
                # A struct keeps at least one member: the old one goes only after the new one is there.
                report["done"].append("retype " + item["path"] + "." + field["name"] + ": " + current["elementType"] + " -> " + field["element"])
                await call_tool(STRUCTS + "RenameVariable", struct=ref, oldName=field["name"],
                                newName=field["name"] + "_old")
                have[field["name"] + "_old"] = current
                current = None
            if current is None:
                spec = {"name": field["name"], "containerType": field["container"]}
                if field["kind"] == "basic":
                    await call_tool(STRUCTS + "AddVariable", struct=ref, typeName=field["type"], spec=spec)
                elif field["kind"] == "struct":
                    target = {"refPath": field["type"]}
                    await call_tool(STRUCTS + "AddStructVariable", struct=ref, structType=target, spec=spec)
                else:
                    target = {"refPath": class_of(field["type"]).get_path_name()}
                    await call_tool(STRUCTS + "AddObjectVariable", struct=ref, objectClass=target, spec=spec)
        for name in list(have):
            if name not in wanted:
                await call_tool(STRUCTS + "RemoveVariable", struct=ref, variableName=name)
        # Break and make nodes list the members in the struct's order: keep it the declared one.
        order = [v["name"] for v in await call_tool(STRUCTS + "ListVariables", struct=ref)]
        if order != wanted:
            # From the last member up, each one goes just above the one after it; the tool refuses a move that
            # changes nothing, so a member already in place stays.
            for index in range(len(wanted) - 2, -1, -1):
                if order.index(wanted[index]) + 1 == order.index(wanted[index + 1]):
                    continue
                await call_tool(STRUCTS + "MoveVariable", struct=ref, variableName=wanted[index],
                                relativeToName=wanted[index + 1], bAbove=True)
                order = [v["name"] for v in await call_tool(STRUCTS + "ListVariables", struct=ref)]
            if order != wanted:
                report["errors"].append(item["path"] + ": members in the order " + ", ".join(order))
        for field in item["fields"]:
            if field.get("default") is not None:
                await call_tool(STRUCTS + "SetVariableDefaultValue", struct=ref, variableName=field["name"],
                                defaultValue=field["default"])
        await asyncio.sleep(0)


async def ensure_members():
    replication = {"": unreal.BlueprintVariableReplication.NONE,
                   "replicated": unreal.BlueprintVariableReplication.REPLICATED,
                   "notify": unreal.BlueprintVariableReplication.REP_NOTIFY}
    # A variable that moved up to a parent class of the sources goes from the child first: a Blueprint refuses
    # a variable that a parent also has.
    by_name = {item["path"].rsplit("/", 1)[-1]: item for item in plan["blueprints"]}
    for item in plan["blueprints"]:
        inherited, inherited_functions = set(), set()
        parent = by_name.get(item["parent"])
        while parent is not None:
            inherited |= {var["name"] for var in parent["variables"]}
            inherited_functions |= set(parent["functions"])
            parent = by_name.get(parent["parent"])
        bp = blueprint(item["path"])
        for name in [str(n) for n in BEL.list_member_variable_names(bp)]:
            if name in inherited:
                await call_tool("BlueprintToolsets.BlueprintToolset.RemoveVariable",
                                blueprint={"refPath": asset_ref(item["path"])}, name=name)
                report["done"].append("moved up: " + item["path"] + "." + name)
        for name in inherited_functions - set(item["functions"]) - set(item.get("overrides", [])):
            graph = BEL.find_graph(bp, name)
            if graph is not None:
                BEL.remove_function_graph(bp, name)
                report["done"].append("moved up: " + item["path"] + "." + name + "()")
    for item in plan["blueprints"]:
        bp = blueprint(item["path"])
        have = {str(n) for n in BEL.list_member_variable_names(bp)}
        for var in item["variables"]:
            pin = BEL.pin_type_from_text(var["type"])
            if pin is None:
                report["errors"].append(item["path"] + "." + var["name"] + ": no pin type " + var["type"])
                continue
            if var["name"] not in have:
                if not BEL.add_member_variable(bp, var["name"], pin):
                    report["errors"].append(item["path"] + ": could not add variable " + var["name"])
                    continue
            elif BEL.pin_type_to_text(BEL.get_member_variable_type(bp, var["name"])) != var["type"]:
                BEL.change_member_variable_type(bp, var["name"], pin)
            # A Python attribute can be set from outside, as the tests do through editor Python.
            BEL.set_blueprint_variable_instance_editable(bp, var["name"], True)
            if var.get("rep") is not None and BEL.get_blueprint_variable_replication(bp, var["name"]) != replication[
                var["rep"]
            ]:
                BEL.set_blueprint_variable_replication(bp, var["name"], replication[var["rep"]])
        for name in item["functions"]:
            if BEL.find_graph(bp, name) is None:
                BEL.add_function_graph(bp, name)
        # Methods that are no longer functions: written into the event graph, or `post_init`, which is the
        # construction script itself. The graphs that called them are emptied first (the build writes them again;
        # the remote calls' events are pasted again by their phase): a write refuses a node calling a function
        # that is gone.
        if any(BEL.find_graph(bp, name) is not None for name in item.get("remove", [])):
            for graph in (BEL.find_event_graph(bp), BEL.find_graph(bp, "UserConstructionScript")):
                if graph is None:
                    continue
                editor = unreal.BlueprintGraphEditor.get_graph_editor(graph)
                nodes = [n for n in editor.list_all_nodes() if n.get_class().get_name() != "K2Node_FunctionEntry"]
                if nodes:
                    editor.remove_nodes(nodes)
        for name in item.get("remove", []):
            if name not in item["functions"] and BEL.find_graph(bp, name) is not None:
                BEL.remove_function_graph(bp, name)
                report["done"].append("removed " + item["path"] + "." + name + "()")
        BEL.compile_blueprint(bp)
        await asyncio.sleep(0)


async def ensure_components():
    sub = unreal.get_engine_subsystem(unreal.SubobjectDataSubsystem)
    lib = unreal.SubobjectDataBlueprintFunctionLibrary
    for item in plan["blueprints"]:
        if not item.get("components"):
            continue
        bp = blueprint(item["path"])
        handles = sub.k2_gather_subobject_data_for_blueprint(bp)
        names = {}
        for handle in handles:
            data = lib.get_data(handle)
            names[str(lib.get_variable_name(data))] = handle
        lower = {key.lower(): key for key in names}
        for comp in item["components"]:
            if comp["name"].lower() in lower:
                continue
            if comp["name"].lower() + "_0" in lower:
                # A name the engine suffixed (it compares names without case): give it its own.
                sub.rename_subobject(names[lower[comp["name"].lower() + "_0"]], unreal.Text(comp["name"] + "_part"))
                sub.rename_subobject(names[lower[comp["name"].lower() + "_0"]], unreal.Text(comp["name"]))
                continue
            parent = names.get(comp["parent"]) if comp["parent"] else handles[0]
            if parent is None:
                report["errors"].append(item["path"] + ": no component " + comp["parent"] + " among "
                                        + ", ".join(sorted(names)))
                continue
            params = unreal.AddNewSubobjectParams(parent_handle=parent, new_class=class_of(comp["class"]),
                                                  blueprint_context=bp)
            handle, reason = sub.add_new_subobject(params)
            if not lib.is_handle_valid(handle):
                report["errors"].append(item["path"] + ": component " + comp["name"] + ": " + str(reason))
                continue
            given = str(lib.get_variable_name(lib.get_data(handle)))
            if given.lower() != comp["name"].lower():
                sub.rename_subobject(handle, unreal.Text(comp["name"]))
            names[comp["name"]] = handle
            lower[comp["name"].lower()] = comp["name"]
            report["done"].append("component " + item["path"] + "." + comp["name"])
        for comp in item["components"]:
            handle = names.get(comp["name"]) or names.get(lower.get(comp["name"].lower(), ""))
            if handle is None:
                continue
            template = lib.get_object_for_blueprint(lib.get_data(handle), bp)
            for key, value in comp.get("values", {}).items():
                if template.get_editor_property(key) != value:
                    template.set_editor_property(key, value)
        BEL.compile_blueprint(bp)
        await asyncio.sleep(0)


async def apply_defaults():
    for item in plan["blueprints"]:
        if not item.get("defaults"):
            continue
        bp = blueprint(item["path"])
        cdo = unreal.get_default_object(bp.generated_class())
        for key, value in item["defaults"].items():
            try:
                wanted = class_of(value["class"]) if "class" in value else (
                    {k: v for k, v in value["pairs"]} if "pairs" in value else value["value"])
                current = cdo.get_editor_property(key)
                # A map or set is compared in order too: its order is the order a loop over it takes.
                ordered = isinstance(current, (unreal.Map, unreal.Set))
                if current != wanted or (ordered and [str(k) for k in current] != [str(k) for k in wanted]):
                    cdo.set_editor_property(key, wanted)
                    report["done"].append("default " + item["path"] + "." + key)
            except Exception as exc:
                report["errors"].append(item["path"] + "." + key + ": " + str(exc))
        await asyncio.sleep(0)


async def apply_metadata():
    """What a Blueprint's details panels say: each function's category, tooltip, access and Const flag, each
    variable's category and tooltip. Only what differs is written."""
    tool = "BlueprintToolsets.BlueprintToolset."
    for item in plan["blueprints"]:
        bp = blueprint(item["path"])
        ref = {"refPath": asset_ref(item["path"])}
        for name, flags in item.get("function_flags", {}).items():
            if BEL.find_graph(bp, name) is None:
                continue
            graph = {"refPath": asset_ref(item["path"]) + ":" + name}
            have = await call_tool(tool + "GetFunctionFlags", graph=graph)
            have = json.loads(have) if isinstance(have, str) else have
            wanted = {key: value for key, value in flags.items() if (have or {}).get(key) != value}
            if wanted:
                await call_tool(tool + "SetFunctionFlags", graph=graph, flags=wanted)
                report["done"].append("flags " + item["path"] + "." + name)
        have_vars = {str(n) for n in BEL.list_member_variable_names(bp)}
        for name, meta in item.get("variable_meta", {}).items():
            if name not in have_vars:
                continue
            if meta.get("category") and await call_tool(tool + "GetVariableCategory", blueprint=ref,
                                                        variableName=name) != meta["category"]:
                await call_tool(tool + "SetVariableCategory", blueprint=ref, variableName=name,
                                category=meta["category"])
            if meta.get("tooltip") and await call_tool(tool + "GetVariableTooltip", blueprint=ref,
                                                       variableName=name) != meta["tooltip"]:
                await call_tool(tool + "SetVariableTooltip", blueprint=ref, variableName=name,
                                tooltip=meta["tooltip"])
        await asyncio.sleep(0)


async def clear_bodies():
    """Empty the functions whose signature changes (their nodes but the entry, and their locals)."""
    for item in plan["blueprints"]:
        names = item.get("clear") or []
        if not names:
            continue
        bp = blueprint(item["path"])
        for name in names:
            graph = BEL.find_graph(bp, name)
            if graph is None:
                continue
            editor = unreal.BlueprintGraphEditor.get_graph_editor(graph)
            nodes = [n for n in editor.list_all_nodes() if n.get_class().get_name() != "K2Node_FunctionEntry"]
            if nodes:
                editor.remove_nodes(nodes)
            for local in list(editor.list_local_variable_names()):
                editor.remove_local_variable(local)
        BEL.compile_blueprint(bp)
        report["done"].append("cleared " + str(len(names)) + " in " + item["path"])
        await asyncio.sleep(0)


def node_text(node):
    """A graph node as the editor copies it (T3D): the only way to read a custom event's net flags."""
    path = unreal.Paths.convert_relative_path_to_full(unreal.Paths.project_saved_dir()) + "pybp/node.t3d"
    task = unreal.AssetExportTask()
    task.object = node
    task.exporter = unreal.ObjectExporterT3D()
    task.filename = path
    task.automated = True
    task.prompt = False
    task.replace_identical = True
    if not unreal.Exporter.run_asset_export_task(task):
        return ""
    with open(path, encoding="utf-8", errors="replace") as handle:
        return handle.read()


REMOTE_EVENT = '''Begin Object Class=/Script/BlueprintGraph.K2Node_CustomEvent Name="K2Node_CustomEvent_{index}"
   CustomFunctionName="{name}"
   FunctionFlags={flags}
   NodePosY={y}
End Object
'''


async def ensure_remote_events():
    """The remote calls: custom events whose FunctionFlags carry the engine's net flags. Neither the Graph DSL nor
    editor Python can set those flags, so the event is pasted (as the editor pastes copied nodes) with them; the
    events document then fills in its parameters and body."""
    for item in plan["blueprints"]:
        wanted = item.get("remote") or []
        if not wanted:
            continue
        bp = blueprint(item["path"])
        graph = BEL.find_event_graph(bp)
        editor = unreal.BlueprintGraphEditor.get_graph_editor(graph)
        found = {}
        for node in editor.list_all_nodes():
            if node.get_class().get_name() != "K2Node_CustomEvent":
                continue
            text = node_text(node)
            name = re.search(r'CustomFunctionName="([^"]*)"', text)
            flags = re.search(r"FunctionFlags=(\d+)", text)
            if name:
                found[name.group(1)] = (node, int(flags.group(1)) if flags else 0)
        for index, event in enumerate(wanted):
            have = found.get(event["name"])
            if have is not None and have[1] == event["flags"]:
                continue
            if have is not None:
                editor.remove_nodes([have[0]])  # the events document writes its body again
            if BEL.find_graph(bp, event["name"]) is not None:
                BEL.remove_function_graph(bp, event["name"])  # it was a plain function
            text = REMOTE_EVENT.format(index=900 + index, name=event["name"], flags=event["flags"], y=-400 - 200 * index)
            made = EAL.import_nodes_from_text(graph, text)
            if not made:
                report["errors"].append(item["path"] + ": could not paste the remote event " + event["name"])
            else:
                report["done"].append("remote event " + item["path"] + "." + event["name"])
        # The events document now, so that the events have their parameters before any caller is written.
        with open(item["events_file"], encoding="utf-8") as handle:
            if await write(item["path"], handle.read(), "", item["path"] + " events"):
                report["done"].append(item["path"] + " events")
        BEL.compile_blueprint(bp)
        await asyncio.sleep(0)


async def write(asset, dsl, scope, label):
    try:
        result = await call_tool(DSL + "Write", assetPath=asset_ref(asset), dsl=dsl, scope=scope)
        for warning in result.get("warnings", []):
            if "is not in the written text" not in warning:
                report["errors"].append(label + ": warning: " + warning)
        return True
    except Exception as exc:
        report["errors"].append(label + ": " + str(exc))
        return False


async def write_documents(key):
    """Write the DSL documents plan[key] names: [{asset, scope, file, label}]."""
    for item in plan[key]:
        if ARGS and item["asset"] not in ARGS:
            continue
        with open(item["file"], encoding="utf-8") as handle:
            dsl = handle.read()
        if await write(item["asset"], dsl, item.get("scope", ""), item["label"]):
            report["done"].append(item["label"])
        await asyncio.sleep(0)


def compile_errors(bp):
    found = []
    if not BEL.compile_blueprint(bp):
        found.append("does not compile (the editor log names the nodes)")
    for graph in BEL.list_graphs(bp):
        editor = unreal.BlueprintGraphEditor.get_graph_editor(graph)
        for node in editor.list_nodes_with_errors():
            message = " ".join(str(node.get_editor_property("ErrorMsg")).split())
            found.append("[" + str(graph.get_name()) + '] "' + str(BEL.get_node_title(node)) + '": ' + message)
    return found


async def compile_all():
    for _ in range(2):  # twice: a Blueprint compiled before the ones it calls picks their changes up
        for item in plan["blueprints"]:
            BEL.compile_blueprint(blueprint(item["path"]))
            await asyncio.sleep(0)
    for item in plan["blueprints"]:
        bp = blueprint(item["path"])
        errors = compile_errors(bp)
        if errors:
            try:
                await call_tool("BlueprintToolsets.BlueprintToolset.CompileBlueprint",
                                blueprint={"refPath": asset_ref(item["path"])})
            except Exception as exc:
                errors = [str(exc)]
        for error in errors:
            report["errors"].append(item["path"] + ": " + error)
        if not errors and bp.status != unreal.BlueprintStatus.BS_UP_TO_DATE:
            report["errors"].append(item["path"] + ": compile status " + str(bp.status))
        await asyncio.sleep(0)


if PHASE == "assets":
    await ensure_blueprints()
    await ensure_components()
    await ensure_structs()
    await ensure_members()
elif PHASE == "signatures":
    await write_documents("signatures")
    for item in plan["blueprints"]:
        BEL.compile_blueprint(blueprint(item["path"]))
elif PHASE == "overrides":
    for item in plan["blueprints"]:
        bp = blueprint(item["path"])
        for name in item.get("overrides", []):
            if BEL.find_graph(bp, name) is None:
                await call_tool("BlueprintToolsets.BlueprintToolset.AddFunctionGraph",
                                blueprint={"refPath": asset_ref(item["path"])}, graphName=name)
        if item.get("overrides"):
            BEL.compile_blueprint(bp)
elif PHASE == "clear":
    await clear_bodies()
elif PHASE == "remote":
    await ensure_remote_events()
elif PHASE == "bodies":
    await write_documents("bodies")
elif PHASE == "compile":
    await compile_all()
elif PHASE == "defaults":
    await apply_defaults()
elif PHASE == "metadata":
    await apply_metadata()
elif PHASE == "save":
    EAL.save_directory("/Game/DoomBP", only_if_is_dirty=True, recursive=True)
json.dumps(report)
