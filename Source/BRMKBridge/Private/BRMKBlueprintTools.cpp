#include "BRMKBlueprintTools.h"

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

	// ExportNodesToText хоче саме TSet<UObject*>, а не масив вузлів.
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

	// AddMemberVariable ставить CPF_DisableEditOnInstance, тобто змінна
	// редагується лише в дефолтах класу. Для скриптів це марно: значення
	// треба писати НА ЕКЗЕМПЛЯР (set_editor_property на акторі), а воно
	// відповідало "cannot be edited on instances". Знімаємо прапорець одразу.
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
	//    layouts make unsafe (see README, "Межа плагіна"). A non-actor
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
