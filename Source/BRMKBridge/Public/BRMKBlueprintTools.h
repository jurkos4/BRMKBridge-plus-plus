// BRMK Bridge - Blueprint graph authoring exposed to Python.
//
// Why this exists: UE 4.27 Python exposes neither BlueprintEditorLibrary nor
// KismetEditorUtilities, and on a UBlueprint object not a single authoring
// property is readable (NewVariables, UbergraphPages, FunctionGraphs,
// SimpleConstructionScript, GeneratedClass). Reflection is no substitute
// either: since UE 4.16 UEdGraphPin stopped being a UObject, so pins cannot be
// wired from any script layer. C++ is the only route.
//
// Everything here is a static UFUNCTION on a UBlueprintFunctionLibrary, which
// is exactly the shape Python can call - the same shape EditorAssetLibrary and
// friends use.

#pragma once

#include "CoreMinimal.h"
#include "Kismet/BlueprintFunctionLibrary.h"
#include "BRMKBlueprintTools.generated.h"

class UBlueprint;
class UEdGraph;

UCLASS()
class BRMKBRIDGE_API UBRMKBlueprintTools : public UBlueprintFunctionLibrary
{
	GENERATED_BODY()

public:
	/** Names of every graph in the blueprint: ubergraphs, functions, macros. */
	UFUNCTION(BlueprintCallable, Category = "BRMK|Blueprint")
	static TArray<FString> ListGraphs(UBlueprint* Blueprint);

	/**
	 * Pastes T3D node text into a graph, the same path the editor uses for
	 * Ctrl+V. Returns how many nodes landed, or -1 if the graph was not found.
	 */
	UFUNCTION(BlueprintCallable, Category = "BRMK|Blueprint")
	static int32 PasteNodes(UBlueprint* Blueprint, const FString& GraphName,
		const FString& NodeText, bool bMarkModified = true);

	/** Exports every node of a graph as T3D text - the Ctrl+C counterpart. */
	UFUNCTION(BlueprintCallable, Category = "BRMK|Blueprint")
	static FString CopyNodes(UBlueprint* Blueprint, const FString& GraphName);

	/**
	 * Adds a member variable. PinCategory is the usual Kismet category string:
	 * "bool", "int", "float", "name", "string", "object", "struct".
	 * SubCategoryObject is required for "object" and "struct".
	 */
	UFUNCTION(BlueprintCallable, Category = "BRMK|Blueprint")
	static bool AddVariable(UBlueprint* Blueprint, FName VariableName,
		const FString& PinCategory, UObject* SubCategoryObject = nullptr,
		const FString& DefaultValue = TEXT(""), bool bIsArray = false);

	/**
	 * Removes every node of a graph (Ctrl+A, Delete). Lets a blueprint that
	 * already has level instances be regenerated in place: PasteNodes only
	 * links what it pastes, so a graph must be emptied before a re-paste.
	 * Returns the number of nodes removed, or -1 if the graph was not found.
	 */
	UFUNCTION(BlueprintCallable, Category = "BRMK|Blueprint")
	static int32 ClearGraph(UBlueprint* Blueprint, const FString& GraphName);
	/** Removes a member variable by name. */
	UFUNCTION(BlueprintCallable, Category = "BRMK|Blueprint")
	static bool RemoveVariable(UBlueprint* Blueprint, FName VariableName);

	/** Names of the blueprint's member variables. */
	UFUNCTION(BlueprintCallable, Category = "BRMK|Blueprint")
	static TArray<FString> ListVariables(UBlueprint* Blueprint);

	/** Creates an empty function graph and returns its name, or empty on failure. */
	UFUNCTION(BlueprintCallable, Category = "BRMK|Blueprint")
	static FString AddFunctionGraph(UBlueprint* Blueprint, FName FunctionName);

	/** Compiles the blueprint. Returns the number of errors reported. */
	UFUNCTION(BlueprintCallable, Category = "BRMK|Blueprint")
	static int32 CompileBlueprint(UBlueprint* Blueprint);

	/** Marks the blueprint structurally modified, so the editor refreshes it. */
	UFUNCTION(BlueprintCallable, Category = "BRMK|Blueprint")
	static void MarkModified(UBlueprint* Blueprint);

	/**
	 * How many pin connections the graph holds, counted once per connection.
	 *
	 * The one check that catches a silently disconnected paste. T3D pins are
	 * parsed token by token, and an unknown token makes the parser drop the
	 * REST of the line - where DefaultValue and LinkedTo live. The nodes still
	 * land, CompileBlueprint still returns zero errors, and the graph does
	 * nothing at all. Measured on the water splash: 0 links against 132 in a
	 * graph written with the correct pin format.
	 *
	 * Returns -1 if the graph was not found.
	 */
	UFUNCTION(BlueprintCallable, Category = "BRMK|Blueprint")
	static int32 CountGraphLinks(UBlueprint* Blueprint, const FString& GraphName);

	/**
	 * Adds a component to the blueprint's construction script.
	 *
	 * UE 4.27 Python cannot do this at all: SubobjectDataSubsystem is UE 5, and
	 * SimpleConstructionScript is not readable through reflection. Without it
	 * the only way to get a blueprint with a mesh component is to duplicate one
	 * that already has it - which drags in that blueprint's parent class too,
	 * and AStaticMeshActor carries meta=(ChildCannotTick), so the copy can
	 * never tick.
	 *
	 * ParentVariableName attaches the new component under an existing one;
	 * empty makes it a root-level node.
	 */
	UFUNCTION(BlueprintCallable, Category = "BRMK|Blueprint")
	static bool AddComponent(UBlueprint* Blueprint, UClass* ComponentClass,
		FName VariableName, FName ParentVariableName = NAME_None);

private:
	static UEdGraph* FindGraph(UBlueprint* Blueprint, const FString& GraphName);
};
