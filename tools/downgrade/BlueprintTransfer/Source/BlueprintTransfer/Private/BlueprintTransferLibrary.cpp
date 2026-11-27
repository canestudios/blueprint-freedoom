#include "BlueprintTransferLibrary.h"

#include "AssetRegistry/AssetRegistryModule.h"
#include "Components/ActorComponent.h"
#include "Dom/JsonObject.h"
#include "EdGraph/EdGraph.h"
#include "EdGraph/EdGraphNode.h"
#include "EdGraph/EdGraphPin.h"
#include "EdGraphSchema_K2.h"
#include "EdGraphUtilities.h"
#include "Engine/Blueprint.h"
#include "Engine/BlueprintGeneratedClass.h"
#include "Engine/InheritableComponentHandler.h"
#include "Engine/SCS_Node.h"
#include "Engine/SimpleConstructionScript.h"
#include "StructUtils/UserDefinedStruct.h"
#include "Factories.h"
#include "K2Node_CallFunction.h"
#include "K2Node_Event.h"
#include "K2Node_FunctionEntry.h"
#include "K2Node_FunctionTerminator.h"
#include "Kismet2/BlueprintEditorUtils.h"
#include "Kismet2/CompilerResultsLog.h"
#include "Kismet2/KismetEditorUtilities.h"
#include "Kismet2/StructureEditorUtils.h"
#include "Misc/PackageName.h"
#include "Policies/CondensedJsonPrintPolicy.h"
#include "Serialization/JsonReader.h"
#include "Serialization/JsonSerializer.h"
#include "Serialization/JsonWriter.h"
#include "UObject/Package.h"
#include "UserDefinedStructure/UserDefinedStructEditorData.h"

#include UE_INLINE_GENERATED_CPP_BY_NAME(BlueprintTransferLibrary)

namespace BlueprintTransfer
{
	/** Collects what ImportText reports, so that a value one engine cannot read is named instead of skipped. */
	class FCollectingOutputDevice : public FOutputDevice
	{
	public:
		FString Text;

		virtual void Serialize(const TCHAR* Message, ELogVerbosity::Type Verbosity, const FName& Category) override
		{
			Text += Message;
			Text += TEXT("\n");
		}
	};

	FString ToJson(const TSharedRef<FJsonObject>& Object)
	{
		FString Out;
		const TSharedRef<TJsonWriter<TCHAR, TCondensedJsonPrintPolicy<TCHAR>>> Writer =
			TJsonWriterFactory<TCHAR, TCondensedJsonPrintPolicy<TCHAR>>::Create(&Out);
		FJsonSerializer::Serialize(Object, Writer);
		return Out;
	}

	TSharedPtr<FJsonObject> FromJson(const FString& Json)
	{
		TSharedPtr<FJsonObject> Object;
		FJsonSerializer::Deserialize(TJsonReaderFactory<>::Create(Json), Object);
		return Object;
	}

	FString PropertyText(UObject* Object, const FName Name, const int32 PortFlags = PPF_None)
	{
		const FProperty* Property = Object->GetClass()->FindPropertyByName(Name);
		if (Property == nullptr)
		{
			return FString();
		}
		FString Out;
		Property->ExportText_InContainer(0, Out, Object, nullptr, nullptr, PortFlags);
		return Out;
	}

	void SetPropertyText(UObject* Object, const FString& Name, const FString& Text, TArray<FString>& Problems,
		const int32 PortFlags = PPF_None)
	{
		FProperty* Property = Object->GetClass()->FindPropertyByName(FName(*Name));
		if (Property == nullptr)
		{
			Problems.Add(FString::Printf(TEXT("%s: no property %s"), *Object->GetPathName(), *Name));
			return;
		}
		if (Property->IsA<FStructProperty>())
		{
			// A struct's text holds the fields that differ from the struct's defaults (DiffProperties).
			Property->ClearValue_InContainer(Object);
		}
		FCollectingOutputDevice Errors;
		if (Property->ImportText_InContainer(*Text, Object, Object, PortFlags, &Errors) == nullptr || !Errors.Text.IsEmpty())
		{
			Problems.Add(FString::Printf(TEXT("%s.%s = %s: %s"), *Object->GetPathName(), *Name, *Text.Left(300), *Errors.Text));
		}
	}

	/** Whether Text names Object, or another subobject of what Object belongs to (a class default object, a class). */
	bool NamesSubobjectOf(const FString& Text, const UObject* Object)
	{
		return Object != nullptr && (Text.Contains(Object->GetPathName())
			|| Text.Contains(Object->GetOutermostObject()->GetPathName() + TEXT(":")));
	}

	/**
	 * The properties of Object whose values differ from Base's (Base may be null: then every property is taken).
	 * A property Base's class does not have is taken when its value is not its type's default, or when it differs
	 * from Parent's (the object Object inherits its values from, if it is not Base). References to subobjects of
	 * either object are left out: the importing editor makes its own.
	 */
	TSharedRef<FJsonObject> DiffProperties(UObject* Object, UObject* Base, UObject* Parent = nullptr)
	{
		TSharedRef<FJsonObject> Out = MakeShared<FJsonObject>();
		for (TFieldIterator<FProperty> It(Object->GetClass()); It; ++It)
		{
			const FProperty* Property = *It;
			if (Property->HasAnyPropertyFlags(CPF_Transient | CPF_DuplicateTransient | CPF_Deprecated))
			{
				continue;
			}
			const bool bInBase = Base != nullptr && Base->GetClass()->IsChildOf(Property->GetOwnerClass());
			if (bInBase && Property->Identical_InContainer(Object, Base, 0, PPF_None))
			{
				continue;
			}
			const bool bDiffersFromParent = !bInBase && Parent != nullptr
				&& Parent->GetClass()->IsChildOf(Property->GetOwnerClass())
				&& !Property->Identical_InContainer(Object, Parent, 0, PPF_None);
			FString Text;
			if (Property->IsA<FStructProperty>())
			{
				// Against the struct's own defaults, which the importer resets the value to first: a field left at its
				// default is left out, one set to zero is kept.
				void* Defaults = Property->AllocateAndInitializeValue();
				const void* Value = Property->ContainerPtrToValuePtr<void>(Object);
				const bool bDefault = Property->Identical(Value, Defaults, PPF_None);
				if (!bDefault)
				{
					Property->ExportText_Direct(Text, Value, Defaults, nullptr, PPF_Delimited);
				}
				Property->DestroyAndFreeValue(Defaults);
				if (bDefault)
				{
					if (!bInBase && !bDiffersFromParent)
					{
						continue;
					}
					Text = TEXT("()");
				}
			}
			else
			{
				// The engine writes nothing for a value that is its type's zero. A new object has that zero too, unless
				// it inherits another value: the value is then written against the inherited one.
				Property->ExportText_InContainer(0, Text, Object, nullptr, nullptr, PPF_Delimited);
				UObject* Inherited = bInBase ? Base : (bDiffersFromParent ? Parent : nullptr);
				if (Text.IsEmpty() && Inherited != nullptr)
				{
					Property->ExportText_InContainer(0, Text, Object, Inherited, nullptr, PPF_Delimited);
				}
				if (Text.IsEmpty())
				{
					continue;
				}
			}
			if (NamesSubobjectOf(Text, Object) || NamesSubobjectOf(Text, Base))
			{
				continue;
			}
			Out->SetStringField(Property->GetName(), Text);
		}
		return Out;
	}

	void SetProperties(UObject* Object, const TSharedPtr<FJsonObject>& Values, TArray<FString>& Problems)
	{
		if (!Values.IsValid())
		{
			return;
		}
		Object->Modify();
		for (const TPair<FString, TSharedPtr<FJsonValue>>& Pair : Values->Values)
		{
			SetPropertyText(Object, Pair.Key, Pair.Value->AsString(), Problems, PPF_Delimited);
		}
	}

	bool IsDeclaration(const UEdGraphNode* Node)
	{
		return Node->IsA<UK2Node_FunctionTerminator>() || Node->IsA<UK2Node_Event>();
	}

	FString ExportNodes(const UEdGraph* Graph, const bool bDeclarationsOnly)
	{
		TSet<UObject*> Nodes;
		for (UEdGraphNode* Node : Graph->Nodes)
		{
			if (Node != nullptr && (!bDeclarationsOnly || IsDeclaration(Node)))
			{
				Node->PrepareForCopying();
				Nodes.Add(Node);
			}
		}
		FString Text;
		if (Nodes.Num() > 0)
		{
			FEdGraphUtilities::ExportNodesToText(Nodes, Text);
		}
		return Text;
	}

	/** Pastes nodes the way the editor does, but takes every node class: entries, results and events included. */
	struct FNodeFactory : public FCustomizableTextObjectFactory
	{
		UEdGraph* Graph;
		TSet<UEdGraphNode*> Spawned;

		explicit FNodeFactory(UEdGraph* InGraph)
			: FCustomizableTextObjectFactory(GWarn)
			, Graph(InGraph)
		{
		}

		virtual bool CanCreateClass(UClass* ObjectClass, bool& bOmitSubObjs) const override
		{
			bOmitSubObjs = true;
			return ObjectClass->IsChildOf(UEdGraphNode::StaticClass());
		}

		virtual void ProcessConstructedObject(UObject* Object) override
		{
			if (UEdGraphNode* Node = Cast<UEdGraphNode>(Object))
			{
				Spawned.Add(Node);
				Graph->Nodes.Add(Node);
			}
		}
	};

	/** Makes the pasted nodes' links reciprocal and drops links to nodes that were not pasted. */
	void FixPinLinks(const TSet<UEdGraphNode*>& Nodes)
	{
		for (UEdGraphNode* Node : Nodes)
		{
			for (int32 PinIndex = 0; PinIndex < Node->Pins.Num(); ++PinIndex)
			{
				UEdGraphPin* Pin = Node->Pins[PinIndex];
				if (Pin == nullptr)
				{
					Node->Pins.RemoveAt(PinIndex--);
					continue;
				}
				for (int32 LinkIndex = 0; LinkIndex < Pin->LinkedTo.Num();)
				{
					UEdGraphPin* Other = Pin->LinkedTo[LinkIndex];
					if (Other == nullptr)
					{
						Pin->LinkedTo.RemoveAtSwap(LinkIndex);
					}
					else if (!Nodes.Contains(Other->GetOwningNode()))
					{
						Other->LinkedTo.RemoveSwap(Pin);
						Pin->LinkedTo.RemoveAtSwap(LinkIndex);
					}
					else
					{
						Other->LinkedTo.AddUnique(Pin);
						++LinkIndex;
					}
				}
			}
		}
	}

	void ClearGraph(UEdGraph* Graph)
	{
		const TArray<TObjectPtr<UEdGraphNode>> Nodes = Graph->Nodes;
		for (UEdGraphNode* Node : Nodes)
		{
			if (Node == nullptr)
			{
				continue;
			}
			Node->BreakAllNodeLinks();
			Graph->RemoveNode(Node);
			// Out of the graph's name space, so that the pasted nodes keep their own names.
			Node->Rename(nullptr, GetTransientPackage(), REN_DontCreateRedirectors | REN_NonTransactional | REN_DoNotDirty);
			Node->MarkAsGarbage();
		}
		Graph->Nodes.Reset();
	}

	int32 PasteNodes(UEdGraph* Graph, const FString& Text, TArray<FString>& Problems)
	{
		if (Text.IsEmpty())
		{
			return 0;
		}
		FNodeFactory Factory(Graph);
		Factory.ProcessBuffer(Graph, RF_Transactional, Text);
		FixPinLinks(Factory.Spawned);
		for (UEdGraphNode* Node : Factory.Spawned)
		{
			if (UK2Node_CallFunction* Call = Cast<UK2Node_CallFunction>(Node))
			{
				// Pasting makes a call to an inherited function a call on self: the same function, written otherwise.
				const FMemberReference Reference = Call->FunctionReference;
				Node->PostPasteNode();
				Call->FunctionReference = Reference;
			}
			else if (!Node->IsA<UK2Node_FunctionTerminator>())
			{
				// A function entry or result pasted the editor's way is made to declare a function of the graph's own
				// Blueprint, and an override would clash with the parent's function: its text already has everything.
				Node->PostPasteNode();
			}
			Node->ReconstructNode();
			Node->SetFlags(RF_Transactional);
		}
		UEdGraphPin::ResolveAllPinReferences();
		for (UEdGraphNode* Node : Factory.Spawned)
		{
			for (const UEdGraphPin* Pin : Node->Pins)
			{
				if (Pin != nullptr && Pin->bOrphanedPin)
				{
					Problems.Add(FString::Printf(TEXT("%s: %s has an orphaned pin %s"), *Graph->GetPathName(),
						*Node->GetName(), *Pin->PinName.ToString()));
				}
			}
		}
		return Factory.Spawned.Num();
	}

	TArray<TObjectPtr<UEdGraph>>* GraphList(UBlueprint* Blueprint, const FString& Kind)
	{
		if (Kind == TEXT("ubergraph"))
		{
			return &Blueprint->UbergraphPages;
		}
		if (Kind == TEXT("function"))
		{
			return &Blueprint->FunctionGraphs;
		}
		if (Kind == TEXT("macro"))
		{
			return &Blueprint->MacroGraphs;
		}
		if (Kind == TEXT("delegate"))
		{
			return &Blueprint->DelegateSignatureGraphs;
		}
		return nullptr;
	}

	UEdGraph* FindGraph(UBlueprint* Blueprint, const FString& Kind, const FString& Name)
	{
		if (TArray<TObjectPtr<UEdGraph>>* List = GraphList(Blueprint, Kind))
		{
			for (UEdGraph* Graph : *List)
			{
				if (Graph != nullptr && Graph->GetName() == Name)
				{
					return Graph;
				}
			}
		}
		return nullptr;
	}

	const TCHAR* GraphKinds[] = {TEXT("ubergraph"), TEXT("function"), TEXT("macro"), TEXT("delegate")};

	FString Problems(const TArray<FString>& Lines)
	{
		return FString::Join(Lines, TEXT("\n"));
	}

	UPackage* NewPackage(const FString& PackagePath, FString& OutName)
	{
		OutName = FPackageName::GetShortName(PackagePath);
		UPackage* Package = CreatePackage(*PackagePath);
		Package->FullyLoad();
		return Package;
	}
}

using namespace BlueprintTransfer;

FString UBlueprintTransferLibrary::ExportStruct(UUserDefinedStruct* Struct)
{
	UUserDefinedStructEditorData* EditorData = CastChecked<UUserDefinedStructEditorData>(Struct->EditorData);
	TSharedRef<FJsonObject> Root = MakeShared<FJsonObject>();
	Root->SetStringField(TEXT("kind"), TEXT("struct"));
	Root->SetStringField(TEXT("members"), PropertyText(EditorData, TEXT("VariablesDescriptions")));
	Root->SetStringField(TEXT("tooltip"), EditorData->ToolTip);
	Root->SetStringField(TEXT("guid"), Struct->Guid.ToString());
	return ToJson(Root);
}

FString UBlueprintTransferLibrary::ExportBlueprint(UBlueprint* Blueprint)
{
	TSharedRef<FJsonObject> Root = MakeShared<FJsonObject>();
	Root->SetStringField(TEXT("kind"), TEXT("blueprint"));
	Root->SetStringField(TEXT("parent"), Blueprint->ParentClass->GetPathName());
	Root->SetNumberField(TEXT("type"), static_cast<int32>(Blueprint->BlueprintType));
	Root->SetStringField(TEXT("variables"), PropertyText(Blueprint, TEXT("NewVariables")));

	// What the import could not rebuild: the export stops on it rather than lose it unseen.
	TArray<TSharedPtr<FJsonValue>> Unsupported;
	if (Blueprint->GetClass() != UBlueprint::StaticClass())
	{
		Unsupported.Add(MakeShared<FJsonValueString>(Blueprint->GetClass()->GetName()));
	}
	if (Blueprint->Timelines.Num() > 0)
	{
		Unsupported.Add(MakeShared<FJsonValueString>(TEXT("timelines")));
	}
	if (Blueprint->ComponentTemplates.Num() > 0)
	{
		Unsupported.Add(MakeShared<FJsonValueString>(TEXT("Add Component nodes")));
	}
	Root->SetArrayField(TEXT("unsupported"), Unsupported);

	TArray<TSharedPtr<FJsonValue>> Interfaces;
	for (const FBPInterfaceDescription& Interface : Blueprint->ImplementedInterfaces)
	{
		Interfaces.Add(MakeShared<FJsonValueString>(Interface.Interface->GetPathName()));
	}
	Root->SetArrayField(TEXT("interfaces"), Interfaces);

	// Settings from the class settings panel, only those that differ from a new Blueprint's.
	static const TCHAR* Settings[] = {
		TEXT("BlueprintDisplayName"), TEXT("BlueprintDescription"), TEXT("BlueprintCategory"), TEXT("HideCategories"),
		TEXT("bGenerateConstClass"), TEXT("bGenerateAbstractClass"), TEXT("bDeprecate"), TEXT("BlueprintNamespace"),
		TEXT("bRunConstructionScriptOnDrag"),
	};
	TSharedRef<FJsonObject> SettingValues = MakeShared<FJsonObject>();
	UObject* Fresh = UBlueprint::StaticClass()->GetDefaultObject();
	for (const TCHAR* Name : Settings)
	{
		const FProperty* Property = UBlueprint::StaticClass()->FindPropertyByName(Name);
		if (Property != nullptr && !Property->Identical_InContainer(Blueprint, Fresh, 0, PPF_None))
		{
			SettingValues->SetStringField(Name, PropertyText(Blueprint, Name, PPF_Delimited));
		}
	}
	Root->SetObjectField(TEXT("settings"), SettingValues);

	TArray<TSharedPtr<FJsonValue>> Graphs;
	for (const TCHAR* Kind : GraphKinds)
	{
		for (UEdGraph* Graph : *GraphList(Blueprint, Kind))
		{
			if (Graph == nullptr)
			{
				continue;
			}
			TSharedRef<FJsonObject> Entry = MakeShared<FJsonObject>();
			Entry->SetStringField(TEXT("kind"), Kind);
			Entry->SetStringField(TEXT("name"), Graph->GetName());
			Entry->SetStringField(TEXT("guid"), Graph->GraphGuid.ToString());
			Entry->SetBoolField(TEXT("allow_deletion"), Graph->bAllowDeletion);
			Entry->SetBoolField(TEXT("allow_renaming"), Graph->bAllowRenaming);
			Entry->SetBoolField(TEXT("editable"), Graph->bEditable);
			Entry->SetStringField(TEXT("declarations"), ExportNodes(Graph, true));
			Entry->SetStringField(TEXT("nodes"), ExportNodes(Graph, false));
			Entry->SetNumberField(TEXT("node_count"), Graph->Nodes.Num());
			TArray<UK2Node_FunctionEntry*> Entries;
			Graph->GetNodesOfClass(Entries);
			if (Entries.Num() == 1)
			{
				Entry->SetStringField(TEXT("entry_metadata"), PropertyText(Entries[0], TEXT("MetaData")));
			}
			Graphs.Add(MakeShared<FJsonValueObject>(Entry));
		}
	}
	for (const FBPInterfaceDescription& Interface : Blueprint->ImplementedInterfaces)
	{
		for (UEdGraph* Graph : Interface.Graphs)
		{
			TSharedRef<FJsonObject> Entry = MakeShared<FJsonObject>();
			Entry->SetStringField(TEXT("kind"), TEXT("interface"));
			Entry->SetStringField(TEXT("name"), Graph->GetName());
			Entry->SetStringField(TEXT("declarations"), ExportNodes(Graph, true));
			Entry->SetStringField(TEXT("nodes"), ExportNodes(Graph, false));
			Entry->SetNumberField(TEXT("node_count"), Graph->Nodes.Num());
			Graphs.Add(MakeShared<FJsonValueObject>(Entry));
		}
	}
	Root->SetArrayField(TEXT("graphs"), Graphs);

	TArray<TSharedPtr<FJsonValue>> Components;
	if (USimpleConstructionScript* Construction = Blueprint->SimpleConstructionScript)
	{
		for (USCS_Node* Node : Construction->GetAllNodes())
		{
			TSharedRef<FJsonObject> Entry = MakeShared<FJsonObject>();
			USCS_Node* Parent = Construction->FindParentNode(Node);
			Entry->SetStringField(TEXT("name"), Node->GetVariableName().ToString());
			Entry->SetStringField(TEXT("class"), Node->ComponentClass->GetPathName());
			Entry->SetStringField(TEXT("parent"), Parent != nullptr ? Parent->GetVariableName().ToString() : FString());
			Entry->SetStringField(TEXT("outer_parent"), Node->ParentComponentOrVariableName.ToString());
			Entry->SetStringField(TEXT("outer_parent_owner"), Node->ParentComponentOwnerClassName.ToString());
			Entry->SetBoolField(TEXT("outer_parent_native"), Node->bIsParentComponentNative);
			Entry->SetStringField(TEXT("attach_to"), Node->AttachToName.ToString());
			Entry->SetStringField(TEXT("guid"), Node->VariableGuid.ToString());
			Entry->SetStringField(TEXT("category"), PropertyText(Node, TEXT("CategoryName"), PPF_Delimited));
			Entry->SetStringField(TEXT("metadata"), PropertyText(Node, TEXT("MetaDataArray"), PPF_Delimited));
			Entry->SetObjectField(TEXT("values"), DiffProperties(Node->ComponentTemplate, Node->ComponentClass->GetDefaultObject()));
			Components.Add(MakeShared<FJsonValueObject>(Entry));
		}
	}
	Root->SetArrayField(TEXT("components"), Components);

	TArray<TSharedPtr<FJsonValue>> Inherited;
	if (UInheritableComponentHandler* Handler = Blueprint->GetInheritableComponentHandler(false))
	{
		TArray<UActorComponent*> Templates;
		Handler->GetAllTemplates(Templates);
		for (UActorComponent* Template : Templates)
		{
			const FComponentKey Key = Handler->FindKey(Template);
			UActorComponent* Original = Key.GetOriginalTemplate();
			TSharedRef<FJsonObject> Entry = MakeShared<FJsonObject>();
			Entry->SetStringField(TEXT("name"), Key.GetSCSVariableName().ToString());
			Entry->SetStringField(TEXT("owner"), Key.GetComponentOwner() ? Key.GetComponentOwner()->GetPathName() : FString());
			Entry->SetObjectField(TEXT("values"), DiffProperties(Template, Original));
			Inherited.Add(MakeShared<FJsonValueObject>(Entry));
		}
	}
	Root->SetArrayField(TEXT("inherited_components"), Inherited);

	UClass* Generated = Blueprint->GeneratedClass;
	UObject* Defaults = Generated->GetDefaultObject();
	UObject* ParentDefaults = Generated->GetSuperClass()->GetDefaultObject();
	// Against the nearest native class, not the parent: a Blueprint's defaults are made from its parent's when it
	// is created, before the importing editor gives the parent its own, so each one sets what it inherits as well.
	UClass* Native = Generated->GetSuperClass();
	while (!Native->HasAnyClassFlags(CLASS_Native))
	{
		Native = Native->GetSuperClass();
	}
	UObject* NativeDefaults = Native->GetDefaultObject();
	Root->SetObjectField(TEXT("defaults"), DiffProperties(Defaults, NativeDefaults, ParentDefaults));

	TArray<TSharedPtr<FJsonValue>> Subobjects;
	TArray<UObject*> DefaultSubobjects;
	Defaults->GetDefaultSubobjects(DefaultSubobjects);
	for (UObject* Subobject : DefaultSubobjects)
	{
		UObject* Base = NativeDefaults->GetDefaultSubobjectByName(Subobject->GetFName());
		const TSharedRef<FJsonObject> Values = DiffProperties(Subobject, Base != nullptr ? Base : Subobject->GetClass()->GetDefaultObject());
		if (Values->Values.Num() > 0)
		{
			TSharedRef<FJsonObject> Entry = MakeShared<FJsonObject>();
			Entry->SetStringField(TEXT("name"), Subobject->GetName());
			Entry->SetObjectField(TEXT("values"), Values);
			Subobjects.Add(MakeShared<FJsonValueObject>(Entry));
		}
	}
	Root->SetArrayField(TEXT("subobject_defaults"), Subobjects);
	return ToJson(Root);
}

UUserDefinedStruct* UBlueprintTransferLibrary::CreateStruct(const FString& PackagePath)
{
	FString Name;
	UPackage* Package = NewPackage(PackagePath, Name);
	UUserDefinedStruct* Struct = FStructureEditorUtils::CreateUserDefinedStruct(Package, FName(*Name), RF_Public | RF_Standalone | RF_Transactional);
	if (Struct != nullptr)
	{
		FAssetRegistryModule::AssetCreated(Struct);
		Package->MarkPackageDirty();
	}
	return Struct;
}

FString UBlueprintTransferLibrary::ImportStruct(UUserDefinedStruct* Struct, const FString& Json)
{
	TArray<FString> Lines;
	const TSharedPtr<FJsonObject> Root = FromJson(Json);
	UUserDefinedStructEditorData* EditorData = CastChecked<UUserDefinedStructEditorData>(Struct->EditorData);
	EditorData->Modify();
	SetPropertyText(EditorData, TEXT("VariablesDescriptions"), Root->GetStringField(TEXT("members")), Lines);
	EditorData->ToolTip = Root->GetStringField(TEXT("tooltip"));
	FGuid::Parse(Root->GetStringField(TEXT("guid")), Struct->Guid);
	FStructureEditorUtils::OnStructureChanged(Struct);
	if (Struct->Status != UDSS_UpToDate)
	{
		Lines.Add(FString::Printf(TEXT("%s: %s"), *Struct->GetPathName(), *Struct->ErrorMessage));
	}
	Struct->MarkPackageDirty();
	return Problems(Lines);
}

UBlueprint* UBlueprintTransferLibrary::CreateBlueprint(const FString& PackagePath, UClass* ParentClass, const int32 BlueprintType)
{
	FString Name;
	UPackage* Package = NewPackage(PackagePath, Name);
	UBlueprint* Blueprint = FKismetEditorUtilities::CreateBlueprint(ParentClass, Package, FName(*Name),
		static_cast<EBlueprintType>(BlueprintType), UBlueprint::StaticClass(), UBlueprintGeneratedClass::StaticClass());
	if (Blueprint != nullptr)
	{
		FAssetRegistryModule::AssetCreated(Blueprint);
		Package->MarkPackageDirty();
	}
	return Blueprint;
}

FString UBlueprintTransferLibrary::ImportDeclarations(UBlueprint* Blueprint, const FString& Json)
{
	TArray<FString> Lines;
	const TSharedPtr<FJsonObject> Root = FromJson(Json);
	Blueprint->Modify();

	SetPropertyText(Blueprint, TEXT("NewVariables"), Root->GetStringField(TEXT("variables")), Lines);
	SetProperties(Blueprint, Root->GetObjectField(TEXT("settings")), Lines);

	for (const TSharedPtr<FJsonValue>& Value : Root->GetArrayField(TEXT("interfaces")))
	{
		const FString Path = Value->AsString();
		if (!FBlueprintEditorUtils::ImplementNewInterface(Blueprint, FTopLevelAssetPath(Path)))
		{
			Lines.Add(FString::Printf(TEXT("%s: could not implement %s"), *Blueprint->GetPathName(), *Path));
		}
	}

	USimpleConstructionScript* Construction = Blueprint->SimpleConstructionScript;
	for (const TSharedPtr<FJsonValue>& Value : Root->GetArrayField(TEXT("components")))
	{
		const TSharedPtr<FJsonObject> Entry = Value->AsObject();
		const FName Name(*Entry->GetStringField(TEXT("name")));
		if (Construction == nullptr)
		{
			Lines.Add(FString::Printf(TEXT("%s: no construction script for component %s"), *Blueprint->GetPathName(), *Name.ToString()));
			continue;
		}
		// A new Blueprint may have the component already (its default scene root).
		USCS_Node* Node = Construction->FindSCSNode(Name);
		if (Node == nullptr)
		{
			UClass* Class = LoadObject<UClass>(nullptr, *Entry->GetStringField(TEXT("class")));
			if (Class == nullptr)
			{
				Lines.Add(FString::Printf(TEXT("%s: no component class %s"), *Blueprint->GetPathName(), *Entry->GetStringField(TEXT("class"))));
				continue;
			}
			Node = Construction->CreateNode(Class, Name);
			const FString Parent = Entry->GetStringField(TEXT("parent"));
			USCS_Node* ParentNode = Parent.IsEmpty() ? nullptr : Construction->FindSCSNode(FName(*Parent));
			if (!Parent.IsEmpty() && ParentNode == nullptr)
			{
				Lines.Add(FString::Printf(TEXT("%s: component %s comes before its parent %s"), *Blueprint->GetPathName(), *Name.ToString(), *Parent));
				continue;
			}
			if (ParentNode != nullptr)
			{
				ParentNode->AddChildNode(Node);
			}
			else
			{
				Construction->AddNode(Node);
				Node->ParentComponentOrVariableName = FName(*Entry->GetStringField(TEXT("outer_parent")));
				Node->ParentComponentOwnerClassName = FName(*Entry->GetStringField(TEXT("outer_parent_owner")));
				Node->bIsParentComponentNative = Entry->GetBoolField(TEXT("outer_parent_native"));
			}
			Node->AttachToName = FName(*Entry->GetStringField(TEXT("attach_to")));
		}
		FGuid::Parse(Entry->GetStringField(TEXT("guid")), Node->VariableGuid);
		FString Text;
		if (Entry->TryGetStringField(TEXT("category"), Text) && !Text.IsEmpty())
		{
			SetPropertyText(Node, TEXT("CategoryName"), Text, Lines, PPF_Delimited);
		}
		if (Entry->TryGetStringField(TEXT("metadata"), Text) && !Text.IsEmpty())
		{
			SetPropertyText(Node, TEXT("MetaDataArray"), Text, Lines, PPF_Delimited);
		}
	}

	int32 Pasted = 0;
	for (const TSharedPtr<FJsonValue>& Value : Root->GetArrayField(TEXT("graphs")))
	{
		const TSharedPtr<FJsonObject> Entry = Value->AsObject();
		const FString Kind = Entry->GetStringField(TEXT("kind"));
		const FString Name = Entry->GetStringField(TEXT("name"));
		if (Kind == TEXT("interface"))
		{
			continue; // ImplementNewInterface made these graphs
		}
		if (GraphList(Blueprint, Kind) == nullptr)
		{
			Lines.Add(FString::Printf(TEXT("%s: graph %s of an unknown kind %s"), *Blueprint->GetPathName(), *Name, *Kind));
			continue;
		}
		UEdGraph* Graph = FindGraph(Blueprint, Kind, Name);
		if (Graph == nullptr)
		{
			Graph = FBlueprintEditorUtils::CreateNewGraph(Blueprint, FName(*Name), UEdGraph::StaticClass(), UEdGraphSchema_K2::StaticClass());
			if (Graph->GetName() != Name)
			{
				Lines.Add(FString::Printf(TEXT("%s: graph %s was named %s"), *Blueprint->GetPathName(), *Name, *Graph->GetName()));
			}
			GraphList(Blueprint, Kind)->Add(Graph);
		}
		FGuid::Parse(Entry->GetStringField(TEXT("guid")), Graph->GraphGuid);
		Graph->bAllowDeletion = Entry->GetBoolField(TEXT("allow_deletion"));
		Graph->bAllowRenaming = Entry->GetBoolField(TEXT("allow_renaming"));
		Graph->bEditable = Entry->GetBoolField(TEXT("editable"));
		ClearGraph(Graph);
		Pasted += PasteNodes(Graph, Entry->GetStringField(TEXT("declarations")), Lines);
	}
	FBlueprintEditorUtils::MarkBlueprintAsStructurallyModified(Blueprint);
	UE_LOG(LogTemp, Display, TEXT("BlueprintTransfer: %s declarations, %d nodes"), *Blueprint->GetPathName(), Pasted);
	return Problems(Lines);
}

FString UBlueprintTransferLibrary::ImportBodies(UBlueprint* Blueprint, const FString& Json)
{
	TArray<FString> Lines;
	const TSharedPtr<FJsonObject> Root = FromJson(Json);
	Blueprint->Modify();
	for (const TSharedPtr<FJsonValue>& Value : Root->GetArrayField(TEXT("graphs")))
	{
		const TSharedPtr<FJsonObject> Entry = Value->AsObject();
		const FString Kind = Entry->GetStringField(TEXT("kind"));
		const FString Name = Entry->GetStringField(TEXT("name"));
		UEdGraph* Graph = nullptr;
		if (Kind == TEXT("interface"))
		{
			for (FBPInterfaceDescription& Interface : Blueprint->ImplementedInterfaces)
			{
				for (UEdGraph* Candidate : Interface.Graphs)
				{
					Graph = Candidate->GetName() == Name ? Candidate : Graph;
				}
			}
		}
		else
		{
			Graph = FindGraph(Blueprint, Kind, Name);
		}
		if (Graph == nullptr)
		{
			Lines.Add(FString::Printf(TEXT("%s: no graph %s"), *Blueprint->GetPathName(), *Name));
			continue;
		}
		ClearGraph(Graph);
		const int32 Pasted = PasteNodes(Graph, Entry->GetStringField(TEXT("nodes")), Lines);
		const int32 Expected = static_cast<int32>(Entry->GetNumberField(TEXT("node_count")));
		if (Pasted != Expected)
		{
			Lines.Add(FString::Printf(TEXT("%s: %d of %d nodes pasted"), *Graph->GetPathName(), Pasted, Expected));
		}
		// Pasting drops a function's details (tooltip, category, ...) when the older engine cannot read them inside
		// the node text, without a word: they are set on their own, where a failure is reported.
		FString Metadata;
		TArray<UK2Node_FunctionEntry*> Entries;
		Graph->GetNodesOfClass(Entries);
		if (Entries.Num() == 1 && Entry->TryGetStringField(TEXT("entry_metadata"), Metadata)
			&& PropertyText(Entries[0], TEXT("MetaData")) != Metadata)
		{
			SetPropertyText(Entries[0], TEXT("MetaData"), Metadata, Lines);
		}
	}
	FBlueprintEditorUtils::MarkBlueprintAsStructurallyModified(Blueprint);
	return Problems(Lines);
}

FString UBlueprintTransferLibrary::ImportDefaults(UBlueprint* Blueprint, const FString& Json)
{
	TArray<FString> Lines;
	const TSharedPtr<FJsonObject> Root = FromJson(Json);
	UObject* Defaults = Blueprint->GeneratedClass->GetDefaultObject();
	SetProperties(Defaults, Root->GetObjectField(TEXT("defaults")), Lines);
	for (const TSharedPtr<FJsonValue>& Value : Root->GetArrayField(TEXT("subobject_defaults")))
	{
		const TSharedPtr<FJsonObject> Entry = Value->AsObject();
		UObject* Subobject = Defaults->GetDefaultSubobjectByName(FName(*Entry->GetStringField(TEXT("name"))));
		if (Subobject == nullptr)
		{
			Lines.Add(FString::Printf(TEXT("%s: no default subobject %s"), *Defaults->GetPathName(), *Entry->GetStringField(TEXT("name"))));
			continue;
		}
		SetProperties(Subobject, Entry->GetObjectField(TEXT("values")), Lines);
	}
	if (USimpleConstructionScript* Construction = Blueprint->SimpleConstructionScript)
	{
		for (const TSharedPtr<FJsonValue>& Value : Root->GetArrayField(TEXT("components")))
		{
			const TSharedPtr<FJsonObject> Entry = Value->AsObject();
			if (USCS_Node* Node = Construction->FindSCSNode(FName(*Entry->GetStringField(TEXT("name")))))
			{
				SetProperties(Node->ComponentTemplate, Entry->GetObjectField(TEXT("values")), Lines);
			}
		}
	}
	for (const TSharedPtr<FJsonValue>& Value : Root->GetArrayField(TEXT("inherited_components")))
	{
		const TSharedPtr<FJsonObject> Entry = Value->AsObject();
		UClass* Owner = LoadObject<UClass>(nullptr, *Entry->GetStringField(TEXT("owner")));
		UBlueprint* OwnerBlueprint = Owner != nullptr ? Cast<UBlueprint>(Owner->ClassGeneratedBy) : nullptr;
		USCS_Node* Node = OwnerBlueprint != nullptr && OwnerBlueprint->SimpleConstructionScript != nullptr
			? OwnerBlueprint->SimpleConstructionScript->FindSCSNode(FName(*Entry->GetStringField(TEXT("name"))))
			: nullptr;
		if (Node == nullptr)
		{
			Lines.Add(FString::Printf(TEXT("%s: no inherited component %s"), *Blueprint->GetPathName(), *Entry->GetStringField(TEXT("name"))));
			continue;
		}
		UInheritableComponentHandler* Handler = Blueprint->GetInheritableComponentHandler(true);
		const FComponentKey Key(Node);
		UActorComponent* Template = Handler->GetOverridenComponentTemplate(Key);
		if (Template == nullptr)
		{
			Template = Handler->CreateOverridenComponentTemplate(Key);
		}
		SetProperties(Template, Entry->GetObjectField(TEXT("values")), Lines);
	}
	Blueprint->MarkPackageDirty();
	return Problems(Lines);
}

FString UBlueprintTransferLibrary::Compile(UBlueprint* Blueprint)
{
	FCompilerResultsLog Results;
	Results.SetSourcePath(Blueprint->GetPathName());
	FKismetEditorUtilities::CompileBlueprint(Blueprint, EBlueprintCompileOptions::SkipGarbageCollection, &Results);
	TArray<FString> Lines;
	for (const TSharedRef<FTokenizedMessage>& Message : Results.Messages)
	{
		if (Message->GetSeverity() == EMessageSeverity::Error)
		{
			Lines.Add(TEXT("error: ") + Message->ToText().ToString());
		}
		else if (Message->GetSeverity() == EMessageSeverity::Warning)
		{
			Lines.Add(TEXT("warning: ") + Message->ToText().ToString());
		}
	}
	if (Blueprint->Status == BS_Error)
	{
		Lines.Insert(FString::Printf(TEXT("error: %s does not compile"), *Blueprint->GetPathName()), 0);
	}
	return Problems(Lines);
}
