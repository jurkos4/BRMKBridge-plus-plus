#include "BRMKBlueprintTools.h"

#include "K2Node_FunctionEntry.h"
#include "K2Node_FunctionResult.h"
#include "K2Node_EditablePinBase.h"
#include "EdGraphSchema_K2.h"

#include "EdGraph/EdGraph.h"
#include "EdGraph/EdGraphNode.h"
#include "EdGraph/EdGraphPin.h"
#include "EdGraphUtilities.h"
#include "EdGraphSchema_K2.h"
#include "Engine/Blueprint.h"
#include "Kismet2/BlueprintEditorUtils.h"
#include "Kismet2/KismetEditorUtilities.h"
#include "K2Node.h"
#include "UObject/UnrealType.h"
#include "Components/ActorComponent.h"
#include "Engine/SCS_Node.h"
#include "Engine/SimpleConstructionScript.h"

DEFINE_LOG_CATEGORY_STATIC(LogBRMKBridge, Log, All);

UEdGraph* UBRMKBlueprintTools::FindGraph(UBlueprint* Blueprint, const FString& GraphName)
{
	if (Blueprint == nullptr)
	{
		return nullptr;
	}

	TArray<UEdGraph*> AllGraphs;
	Blueprint->GetAllGraphs(AllGraphs);
	for (UEdGraph* Graph : AllGraphs)
	{
		if (Graph != nullptr && Graph->GetName() == GraphName)
		{
			return Graph;
		}
	}

	// An empty name means "the first ubergraph", which is what callers almost
	// always want when they say EventGraph.
	if (GraphName.IsEmpty() && Blueprint->UbergraphPages.Num() > 0)
	{
		return Blueprint->UbergraphPages[0];
	}
	return nullptr;
}

TArray<FString> UBRMKBlueprintTools::ListGraphs(UBlueprint* Blueprint)
{
	TArray<FString> Result;
	if (Blueprint == nullptr)
	{
		return Result;
	}

	TArray<UEdGraph*> AllGraphs;
	Blueprint->GetAllGraphs(AllGraphs);
	for (UEdGraph* Graph : AllGraphs)
	{
		if (Graph != nullptr)
		{
			Result.Add(Graph->GetName());
		}
	}
	return Result;
}

int32 UBRMKBlueprintTools::PasteNodes(UBlueprint* Blueprint, const FString& GraphName,
	const FString& NodeText, bool bMarkModified)
{
	UEdGraph* Graph = FindGraph(Blueprint, GraphName);
	if (Graph == nullptr)
	{
		UE_LOG(LogBRMKBridge, Warning, TEXT("PasteNodes: graph '%s' not found"), *GraphName);
		return -1;
	}

	if (!FEdGraphUtilities::CanImportNodesFromText(Graph, NodeText))
	{
		UE_LOG(LogBRMKBridge, Warning, TEXT("PasteNodes: text rejected by schema"));
		return -2;
	}

	TSet<UEdGraphNode*> PastedNodes;
	FEdGraphUtilities::ImportNodesFromText(Graph, NodeText, PastedNodes);

	// Fresh GUIDs, otherwise a second paste of the same text collides with the
	// first and the editor silently drops links.
	for (UEdGraphNode* Node : PastedNodes)
	{
		if (Node != nullptr)
		{
			Node->CreateNewGuid();
		}
	}

	if (bMarkModified && PastedNodes.Num() > 0)
	{
		FBlueprintEditorUtils::MarkBlueprintAsStructurallyModified(Blueprint);
	}
	return PastedNodes.Num();
}

FString UBRMKBlueprintTools::CopyNodes(UBlueprint* Blueprint, const FString& GraphName)
{
	UEdGraph* Graph = FindGraph(Blueprint, GraphName);
	if (Graph == nullptr)
	{
		return FString();
	}

	// ExportNodesToText wants exactly a TSet<UObject*>, not an array of nodes.
	TSet<UObject*> NodesToExport;
	for (UEdGraphNode* Node : Graph->Nodes)
	{
		if (Node != nullptr)
		{
			Node->PrepareForCopying();
			NodesToExport.Add(Node);
		}
	}

	FString Exported;
	FEdGraphUtilities::ExportNodesToText(NodesToExport, Exported);
	return Exported;
}

bool UBRMKBlueprintTools::AddVariable(UBlueprint* Blueprint, FName VariableName,
	const FString& PinCategory, UObject* SubCategoryObject,
	const FString& DefaultValue, bool bIsArray)
{
	if (Blueprint == nullptr || VariableName.IsNone() || PinCategory.IsEmpty())
	{
		return false;
	}

	FEdGraphPinType PinType;
	PinType.PinCategory = FName(*PinCategory);
	if (SubCategoryObject != nullptr)
	{
		PinType.PinSubCategoryObject = SubCategoryObject;
	}
	PinType.ContainerType = bIsArray ? EPinContainerType::Array : EPinContainerType::None;

	const bool bAdded = FBlueprintEditorUtils::AddMemberVariable(
		Blueprint, VariableName, PinType, DefaultValue);
	if (!bAdded)
	{
		UE_LOG(LogBRMKBridge, Warning, TEXT("AddVariable: '%s' rejected"),
			*VariableName.ToString());
		return false;
	}

	// AddMemberVariable sets CPF_DisableEditOnInstance, i.e. the variable is
	// editable only in the class defaults. Useless for scripts: the value has
	// to be written ON THE INSTANCE (set_editor_property on the actor), and
	// that answered "cannot be edited on instances". Clear the flag right away.
	FBlueprintEditorUtils::SetBlueprintOnlyEditableFlag(Blueprint, VariableName, false);
	return true;
}

int32 UBRMKBlueprintTools::ClearGraph(UBlueprint* Blueprint, const FString& GraphName)
{
	UEdGraph* Graph = FindGraph(Blueprint, GraphName);
	if (Graph == nullptr)
	{
		return -1;
	}
	// Copy: RemoveNode edits Graph->Nodes while we walk it.
	TArray<UEdGraphNode*> Nodes = Graph->Nodes;
	int32 Removed = 0;
	for (UEdGraphNode* Node : Nodes)
	{
		if (Node == nullptr)
		{
			continue;
		}
		Node->BreakAllNodeLinks();
		Graph->RemoveNode(Node);
		++Removed;
	}
	FBlueprintEditorUtils::MarkBlueprintAsStructurallyModified(Blueprint);
	return Removed;
}

bool UBRMKBlueprintTools::RemoveVariable(UBlueprint* Blueprint, FName VariableName)
{
	if (Blueprint == nullptr || VariableName.IsNone())
	{
		return false;
	}
	const int32 Before = Blueprint->NewVariables.Num();
	FBlueprintEditorUtils::RemoveMemberVariable(Blueprint, VariableName);
	return Blueprint->NewVariables.Num() < Before;
}

TArray<FString> UBRMKBlueprintTools::ListVariables(UBlueprint* Blueprint)
{
	TArray<FString> Result;
	if (Blueprint == nullptr)
	{
		return Result;
	}
	for (const FBPVariableDescription& Var : Blueprint->NewVariables)
	{
		Result.Add(FString::Printf(TEXT("%s:%s"),
			*Var.VarName.ToString(), *Var.VarType.PinCategory.ToString()));
	}
	return Result;
}

FString UBRMKBlueprintTools::AddFunctionGraph(UBlueprint* Blueprint, FName FunctionName)
{
	if (Blueprint == nullptr || FunctionName.IsNone())
	{
		return FString();
	}

	// SILENT DATA LOSS unless the name is checked first.
	//
	// CreateNewGraph does not refuse a name collision. BlueprintEditorUtils.cpp:2318
	// finds the existing graph, fires an ensureMsgf (absent entirely in Shipping)
	// and then RENAMES the old one away: ExistingGraph->Rename(nullptr, ...). The
	// graph stays in FunctionGraphs under an autogenerated name, so FindGraph now
	// returns the NEW, empty one. Every node of the old function is gone and
	// nothing reports an error.
	//
	// The editor avoids this by calling FindUniqueKismetName first
	// (BlueprintEditor.cpp:8246). Here uniquifying is the wrong cure: the pipeline
	// re-runs the same chain, and returning the existing graph is what a re-run
	// expects. Regenerating the contents is ClearGraph + PasteNodes.
	for (UEdGraph* Existing : Blueprint->FunctionGraphs)
	{
		if (Existing != nullptr && Existing->GetFName() == FunctionName)
		{
			UE_LOG(LogBRMKBridge, Warning,
				TEXT("AddFunctionGraph: '%s' already exists - returning it, "
					 "creating nothing (to regenerate: ClearGraph first)"),
				*FunctionName.ToString());
			return Existing->GetName();
		}
	}

	UEdGraph* NewGraph = FBlueprintEditorUtils::CreateNewGraph(
		Blueprint, FunctionName, UEdGraph::StaticClass(),
		UEdGraphSchema_K2::StaticClass());
	if (NewGraph == nullptr)
	{
		return FString();
	}

	// The template argument picks the signature source type; a null UClass
	// means "no signature to copy", which is what a fresh function needs.
	FBlueprintEditorUtils::AddFunctionGraph<UClass>(Blueprint, NewGraph,
		/*bIsUserCreated=*/true, static_cast<UClass*>(nullptr));
	return NewGraph->GetName();
}

int32 UBRMKBlueprintTools::CompileBlueprint(UBlueprint* Blueprint)
{
	if (Blueprint == nullptr)
	{
		return -1;
	}
	FKismetEditorUtilities::CompileBlueprint(Blueprint);
	return Blueprint->Status == EBlueprintStatus::BS_Error ? 1 : 0;
}

FString UBRMKBlueprintTools::GetBlueprintStatus(UBlueprint* Blueprint)
{
	if (Blueprint == nullptr)
	{
		return FString();
	}
	// CompileBlueprint collapses to 0/1, which makes WARNINGS invisible: a
	// blueprint that compiled with a meaningful warning - an unlinked pin, an
	// unreachable node - counts as a clean success.
	switch (Blueprint->Status)
	{
	case EBlueprintStatus::BS_Unknown:               return TEXT("Unknown");
	case EBlueprintStatus::BS_Dirty:                 return TEXT("Dirty");
	case EBlueprintStatus::BS_BeingCreated:          return TEXT("BeingCreated");
	case EBlueprintStatus::BS_UpToDate:              return TEXT("UpToDate");
	case EBlueprintStatus::BS_Error:                 return TEXT("Error");
	case EBlueprintStatus::BS_UpToDateWithWarnings:  return TEXT("UpToDateWithWarnings");
	default:                                         return TEXT("?");
	}
}

UClass* UBRMKBlueprintTools::GetParentClass(UBlueprint* Blueprint)
{
	return Blueprint != nullptr ? Blueprint->ParentClass : nullptr;
}

int32 UBRMKBlueprintTools::ReparentBlueprint(UBlueprint* Blueprint, UClass* NewParentClass)
{
	if (Blueprint == nullptr || NewParentClass == nullptr)
	{
		return -1;
	}

	// The editor hides the reparent entry for these two, and for good reason:
	// an interface has no parent to speak of and a function library is pinned
	// to UBlueprintFunctionLibrary. See FBlueprintEditor::ReparentBlueprint_IsVisible.
	if (FBlueprintEditorUtils::IsInterfaceBlueprint(Blueprint)
		|| Blueprint->BlueprintType == BPTYPE_FunctionLibrary)
	{
		return -3;
	}

	// A blueprint cannot descend from itself. Both generated classes have to be
	// checked: the skeleton one is what other blueprints were compiled against.
	if ((Blueprint->GeneratedClass != nullptr && NewParentClass->IsChildOf(Blueprint->GeneratedClass))
		|| (Blueprint->SkeletonGeneratedClass != nullptr && NewParentClass->IsChildOf(Blueprint->SkeletonGeneratedClass)))
	{
		return -2;
	}

	if (Blueprint->ParentClass == NewParentClass)
	{
		return 0;
	}

	Blueprint->Modify();
	if (USimpleConstructionScript* SCS = Blueprint->SimpleConstructionScript)
	{
		SCS->Modify();
		for (USCS_Node* Node : SCS->GetAllNodes())
		{
			if (Node != nullptr)
			{
				Node->Modify();
			}
		}
	}

	Blueprint->ParentClass = NewParentClass;

	EnsureUpToDate(Blueprint);
	FBlueprintEditorUtils::RefreshAllNodes(Blueprint);
	FBlueprintEditorUtils::MarkBlueprintAsModified(Blueprint);

	// Status, not FCompilerResultsLog: reading NumErrors would be one more
	// member-offset read into an engine class this build may have relaid out,
	// and Blueprint->Status is the one CompileBlueprint above already proves.
	FKismetEditorUtilities::CompileBlueprint(Blueprint,
		EBlueprintCompileOptions::UseDeltaSerializationDuringReinstancing, nullptr);

	EnsureUpToDate(Blueprint);

	// The one thing that has to be MEASURED rather than assumed. A data-only
	// blueprint whose parent is native and that has never been regenerated gets
	// bSkipCompile in BlueprintCompilationManager.cpp:655, is downgraded to a
	// skeleton-only job, and then skips both reinstancing and CompileClassLayout
	// - so ParentClass says the new parent while GeneratedClass still carries
	// the old super. Zero errors and a happy log, and nothing actually moved.
	if (Blueprint->GeneratedClass != nullptr
		&& Blueprint->GeneratedClass->GetSuperClass() != NewParentClass)
	{
		UE_LOG(LogBRMKBridge, Warning,
			TEXT("ReparentBlueprint: %s kept super %s after the first compile, forcing a full one"),
			*Blueprint->GetName(),
			Blueprint->GeneratedClass->GetSuperClass() ? *Blueprint->GeneratedClass->GetSuperClass()->GetName() : TEXT("[None]"));

		FBlueprintEditorUtils::MarkBlueprintAsStructurallyModified(Blueprint);
		FKismetEditorUtilities::CompileBlueprint(Blueprint,
			EBlueprintCompileOptions::UseDeltaSerializationDuringReinstancing, nullptr);

		if (Blueprint->GeneratedClass == nullptr
			|| Blueprint->GeneratedClass->GetSuperClass() != NewParentClass)
		{
			return -4;
		}
	}

	const int32 Errors = Blueprint->Status == EBlueprintStatus::BS_Error ? 1 : 0;
	UE_LOG(LogBRMKBridge, Log, TEXT("ReparentBlueprint: %s -> %s, status %d"),
		*Blueprint->GetName(), *NewParentClass->GetName(), (int32)Blueprint->Status.GetValue());

	return Errors;
}

UClass* UBRMKBlueprintTools::GetGeneratedSuperClass(UBlueprint* Blueprint)
{
	if (Blueprint == nullptr || Blueprint->GeneratedClass == nullptr)
	{
		return nullptr;
	}
	return Blueprint->GeneratedClass->GetSuperClass();
}

void UBRMKBlueprintTools::EnsureUpToDate(UBlueprint* Blueprint)
{
	// FBlueprintEditor::EnsureBlueprintIsUpToDate (BlueprintEditor.cpp:1595),
	// minus the halves a plugin cannot reach or must not touch:
	//  - the SCS/UCS branches, both of them. The first is gated on
	//    IsActorBased(), which a StaticInfo blueprint is not; the second only
	//    fires on a non-actor blueprint that somehow HAS an SCS, and tearing
	//    that down needs USCS_Node::GetVariableName - an inline accessor that
	//    reads a member by offset, exactly the thing the modkit's shifted
	//    layouts make unsafe (see README, "Plugin boundary"). A non-actor
	//    blueprint carrying an SCS therefore keeps it here; that combination
	//    does not occur in the StaticInfo assets this was written for.
	//  - CreateSCSEditors / SCSEditor->UpdateTree, which are editor widgets.
	// The conform passes are NOT optional - they are what re-points calls,
	// events and interfaces at the new parent.
	FBlueprintEditorUtils::PurgeNullGraphs(Blueprint);
	FKismetEditorUtilities::UpgradeCosmeticallyStaleBlueprint(Blueprint);

	FBlueprintEditorUtils::ConformCallsToParentFunctions(Blueprint);
	FBlueprintEditorUtils::ConformImplementedEvents(Blueprint);
	FBlueprintEditorUtils::ConformImplementedInterfaces(Blueprint);
	FBlueprintEditorUtils::UpdateOutOfDateCompositeNodes(Blueprint);
	FBlueprintEditorUtils::UpdateTransactionalFlags(Blueprint);
}

void UBRMKBlueprintTools::MarkModified(UBlueprint* Blueprint)
{
	if (Blueprint != nullptr)
	{
		FBlueprintEditorUtils::MarkBlueprintAsStructurallyModified(Blueprint);
	}
}

int32 UBRMKBlueprintTools::CountGraphLinks(UBlueprint* Blueprint, const FString& GraphName)
{
	UEdGraph* Graph = FindGraph(Blueprint, GraphName);
	if (Graph == nullptr)
	{
		return -1;
	}

	// Each connection shows up on both pins, so halving the tally gives the
	// number of wires a person would count looking at the graph.
	int32 Ends = 0;
	for (UEdGraphNode* Node : Graph->Nodes)
	{
		if (Node == nullptr)
		{
			continue;
		}
		for (UEdGraphPin* Pin : Node->Pins)
		{
			if (Pin != nullptr)
			{
				Ends += Pin->LinkedTo.Num();
			}
		}
	}
	return Ends / 2;
}

bool UBRMKBlueprintTools::AddComponent(UBlueprint* Blueprint, UClass* ComponentClass,
	FName VariableName, FName ParentVariableName)
{
	if (Blueprint == nullptr || ComponentClass == nullptr
		|| !ComponentClass->IsChildOf(UActorComponent::StaticClass()))
	{
		return false;
	}

	USimpleConstructionScript* SCS = Blueprint->SimpleConstructionScript;
	if (SCS == nullptr)
	{
		return false;
	}

	USCS_Node* Node = SCS->CreateNode(ComponentClass, VariableName);
	if (Node == nullptr)
	{
		return false;
	}

	USCS_Node* Parent = ParentVariableName.IsNone()
		? nullptr : SCS->FindSCSNode(ParentVariableName);
	if (Parent != nullptr)
	{
		Parent->AddChildNode(Node);
	}
	else
	{
		SCS->AddNode(Node);
	}

	FBlueprintEditorUtils::MarkBlueprintAsStructurallyModified(Blueprint);
	return true;
}


// ============================================================ functions with parameters

// Pin type from a category string - the same approach AddVariable already uses.
static FEdGraphPinType MakePinType(const FString& PinCategory,
	UObject* SubCategoryObject, bool bIsArray)
{
	FEdGraphPinType PinType;
	PinType.PinCategory = FName(*PinCategory);
	if (SubCategoryObject != nullptr)
	{
		PinType.PinSubCategoryObject = SubCategoryObject;
	}
	PinType.ContainerType = bIsArray ? EPinContainerType::Array : EPinContainerType::None;
	return PinType;
}

// The function entry node. The Event Graph has none - only function graphs do,
// so its absence here means the wrong graph was passed in.
static UK2Node_FunctionEntry* FindEntry(UEdGraph* Graph)
{
	if (Graph == nullptr)
	{
		return nullptr;
	}
	for (UEdGraphNode* Node : Graph->Nodes)
	{
		if (UK2Node_FunctionEntry* Entry = Cast<UK2Node_FunctionEntry>(Node))
		{
			return Entry;
		}
	}
	return nullptr;
}

bool UBRMKBlueprintTools::AddFunctionInput(UBlueprint* Blueprint, const FString& GraphName,
	FName PinName, const FString& PinCategory, UObject* SubCategoryObject,
	const FString& DefaultValue, bool bIsArray)
{
	if (Blueprint == nullptr || PinName.IsNone() || PinCategory.IsEmpty())
	{
		return false;
	}
	UEdGraph* Graph = FindGraph(Blueprint, GraphName);
	UK2Node_FunctionEntry* Entry = FindEntry(Graph);
	if (Entry == nullptr)
	{
		UE_LOG(LogBRMKBridge, Warning,
			TEXT("AddFunctionInput: graph '%s' has no function entry node"),
			*GraphName);
		return false;
	}

	const FEdGraphPinType PinType = MakePinType(PinCategory, SubCategoryObject, bIsArray);
	FText Error;
	if (!Entry->CanCreateUserDefinedPin(PinType, EGPD_Output, Error))
	{
		UE_LOG(LogBRMKBridge, Warning, TEXT("AddFunctionInput: schema refused: %s"),
			*Error.ToString());
		return false;
	}

	Entry->Modify();
	// EGPD_Output is not a mistake: a function input hands data INTO the graph.
	UEdGraphPin* Pin = Entry->CreateUserDefinedPin(PinName, PinType, EGPD_Output, true);
	if (Pin == nullptr)
	{
		return false;
	}
	if (!DefaultValue.IsEmpty())
	{
		for (TSharedPtr<FUserPinInfo>& Info : Entry->UserDefinedPins)
		{
			if (Info.IsValid() && Info->PinName == Pin->PinName)
			{
				Entry->ModifyUserDefinedPinDefaultValue(Info, DefaultValue);
				break;
			}
		}
	}
	FBlueprintEditorUtils::MarkBlueprintAsStructurallyModified(Blueprint);
	return true;
}

bool UBRMKBlueprintTools::AddFunctionOutput(UBlueprint* Blueprint, const FString& GraphName,
	FName PinName, const FString& PinCategory, UObject* SubCategoryObject, bool bIsArray)
{
	if (Blueprint == nullptr || PinName.IsNone() || PinCategory.IsEmpty())
	{
		return false;
	}
	UEdGraph* Graph = FindGraph(Blueprint, GraphName);
	UK2Node_FunctionEntry* Entry = FindEntry(Graph);
	if (Entry == nullptr)
	{
		UE_LOG(LogBRMKBridge, Warning,
			TEXT("AddFunctionOutput: graph '%s' has no function entry node"),
			*GraphName);
		return false;
	}

	// An empty graph has no result node - it has to be created, the way the
	// editor does when the first output is added (AttemptToCreateResultNode).
	UK2Node_FunctionResult* Result =
		FBlueprintEditorUtils::FindOrCreateFunctionResultNode(Entry);
	if (Result == nullptr)
	{
		UE_LOG(LogBRMKBridge, Warning, TEXT("AddFunctionOutput: no result node"));
		return false;
	}

	const FEdGraphPinType PinType = MakePinType(PinCategory, SubCategoryObject, bIsArray);
	FText Error;
	if (!Result->CanCreateUserDefinedPin(PinType, EGPD_Input, Error))
	{
		UE_LOG(LogBRMKBridge, Warning, TEXT("AddFunctionOutput: schema refused: %s"),
			*Error.ToString());
		return false;
	}

	Result->Modify();
	// EGPD_Input - a function output RECEIVES data from the graph.
	UEdGraphPin* Pin = Result->CreateUserDefinedPin(PinName, PinType, EGPD_Input, true);
	if (Pin == nullptr)
	{
		return false;
	}
	FBlueprintEditorUtils::MarkBlueprintAsStructurallyModified(Blueprint);
	return true;
}

bool UBRMKBlueprintTools::AddFunctionLocal(UBlueprint* Blueprint, const FString& GraphName,
	FName VariableName, const FString& PinCategory, UObject* SubCategoryObject,
	const FString& DefaultValue, bool bIsArray)
{
	if (Blueprint == nullptr || VariableName.IsNone() || PinCategory.IsEmpty())
	{
		return false;
	}
	UEdGraph* Graph = FindGraph(Blueprint, GraphName);
	if (Graph == nullptr || FindEntry(Graph) == nullptr)
	{
		UE_LOG(LogBRMKBridge, Warning,
			TEXT("AddFunctionLocal: '%s' is not a function graph"), *GraphName);
		return false;
	}
	const FEdGraphPinType PinType = MakePinType(PinCategory, SubCategoryObject, bIsArray);
	const bool bAdded = FBlueprintEditorUtils::AddLocalVariable(
		Blueprint, Graph, VariableName, PinType, DefaultValue);
	if (bAdded)
	{
		FBlueprintEditorUtils::MarkBlueprintAsStructurallyModified(Blueprint);
	}
	return bAdded;
}

bool UBRMKBlueprintTools::SetFunctionFlags(UBlueprint* Blueprint, const FString& GraphName,
	bool bPure, bool bConst)
{
	if (Blueprint == nullptr)
	{
		return false;
	}
	UK2Node_FunctionEntry* Entry = FindEntry(FindGraph(Blueprint, GraphName));
	if (Entry == nullptr)
	{
		return false;
	}
	Entry->Modify();
	int32 Flags = Entry->GetExtraFlags();
	Flags = bPure ? (Flags | FUNC_BlueprintPure) : (Flags & ~FUNC_BlueprintPure);
	Flags = bConst ? (Flags | FUNC_Const) : (Flags & ~FUNC_Const);
	Entry->SetExtraFlags(Flags);
	FBlueprintEditorUtils::MarkBlueprintAsStructurallyModified(Blueprint);
	return true;
}

TArray<FString> UBRMKBlueprintTools::ListFunctionParameters(UBlueprint* Blueprint,
	const FString& GraphName)
{
	TArray<FString> Out;
	if (Blueprint == nullptr)
	{
		return Out;
	}
	UEdGraph* Graph = FindGraph(Blueprint, GraphName);
	UK2Node_FunctionEntry* Entry = FindEntry(Graph);
	if (Entry == nullptr)
	{
		return Out;
	}
	for (const TSharedPtr<FUserPinInfo>& Info : Entry->UserDefinedPins)
	{
		if (Info.IsValid())
		{
			Out.Add(FString::Printf(TEXT("in|%s|%s"), *Info->PinName.ToString(),
				*Info->PinType.PinCategory.ToString()));
		}
	}
	for (UEdGraphNode* Node : Graph->Nodes)
	{
		UK2Node_FunctionResult* Result = Cast<UK2Node_FunctionResult>(Node);
		if (Result == nullptr)
		{
			continue;
		}
		for (const TSharedPtr<FUserPinInfo>& Info : Result->UserDefinedPins)
		{
			if (Info.IsValid())
			{
				Out.Add(FString::Printf(TEXT("out|%s|%s"), *Info->PinName.ToString(),
					*Info->PinType.PinCategory.ToString()));
			}
		}
	}
	for (const FBPVariableDescription& Var : Entry->LocalVariables)
	{
		Out.Add(FString::Printf(TEXT("local|%s|%s"), *Var.VarName.ToString(),
			*Var.VarType.PinCategory.ToString()));
	}
	return Out;
}
