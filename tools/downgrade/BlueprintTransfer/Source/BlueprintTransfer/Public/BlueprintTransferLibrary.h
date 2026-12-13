#pragma once

#include "Kismet/BlueprintFunctionLibrary.h"
#include "BlueprintTransferLibrary.generated.h"

class UBlueprint;
class UUserDefinedStruct;

/**
 * Moves Blueprints and user-defined structs from one engine version to another as text.
 *
 * The newer editor exports each asset as JSON: a struct's member descriptions, and a Blueprint's parent, variables,
 * components, class defaults and graphs, the graphs in the format the editor copies nodes in. The older editor,
 * which cannot load the newer assets, creates empty ones and fills them from that JSON. tools/downgrade/convert.py
 * drives both sides.
 */
UCLASS()
class UBlueprintTransferLibrary : public UBlueprintFunctionLibrary
{
	GENERATED_BODY()

public:
	/** A struct's members (their descriptions as the struct editor keeps them) and tooltip, as JSON. */
	UFUNCTION(BlueprintCallable, Category = "Blueprint Transfer")
	static FString ExportStruct(UUserDefinedStruct* Struct);

	/** A Blueprint as JSON: parent, type, variables, interfaces, graphs, components and class defaults. */
	UFUNCTION(BlueprintCallable, Category = "Blueprint Transfer")
	static FString ExportBlueprint(UBlueprint* Blueprint);

	/** An empty struct at a package path such as /Game/DoomBP/structs/ActionFrame. */
	UFUNCTION(BlueprintCallable, Category = "Blueprint Transfer")
	static UUserDefinedStruct* CreateStruct(const FString& PackagePath);

	/** Gives a struct the members of an ExportStruct JSON and compiles it. Returns the problems found. */
	UFUNCTION(BlueprintCallable, Category = "Blueprint Transfer")
	static FString ImportStruct(UUserDefinedStruct* Struct, const FString& Json);

	/** An empty Blueprint of the given parent and EBlueprintType at a package path. */
	UFUNCTION(BlueprintCallable, Category = "Blueprint Transfer")
	static UBlueprint* CreateBlueprint(const FString& PackagePath, UClass* ParentClass, int32 BlueprintType);

	/**
	 * The first pass over a Blueprint: its variables, interfaces and components, every graph, and in each graph only
	 * the nodes that declare something (function entries and results, events). Afterwards the class can be compiled
	 * into one with every function and variable, so that the bodies of any Blueprint can refer to them.
	 */
	UFUNCTION(BlueprintCallable, Category = "Blueprint Transfer")
	static FString ImportDeclarations(UBlueprint* Blueprint, const FString& Json);

	/** The second pass: every graph emptied and filled with all of its nodes. */
	UFUNCTION(BlueprintCallable, Category = "Blueprint Transfer")
	static FString ImportBodies(UBlueprint* Blueprint, const FString& Json);

	/** The class defaults and the component templates' values; run once the classes compile. */
	UFUNCTION(BlueprintCallable, Category = "Blueprint Transfer")
	static FString ImportDefaults(UBlueprint* Blueprint, const FString& Json);

	/** Compiles a Blueprint; returns its errors and warnings, one per line, each starting "error: " or "warning: ". */
	UFUNCTION(BlueprintCallable, Category = "Blueprint Transfer")
	static FString Compile(UBlueprint* Blueprint);
};
