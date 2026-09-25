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
	 * Ctrl+V.
	 *
	 * Returns how many nodes landed, -1 if the graph was not found, or -2 if
	 * the schema refused the text outright (CanImportNodesFromText). The -2
	 * case was undocumented, and a refusal is easy to misread as "zero nodes
	 * pasted" - which is exactly the failure T3D is prone to anyway.
	 *
	 * A count is NOT proof the graph works: pin parsing drops the rest of a
	 * line on an unknown token, taking DefaultValue and LinkedTo with it, so
	 * every node can land with zero links and a clean compile. Check
	 * CountGraphLinks.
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

	/**
	 * Creates an empty function graph and returns its name, or empty on failure.
	 *
	 * IDEMPOTENT: if a function of that name already exists it is returned
	 * unchanged and nothing is created. Without that guard the engine renames
	 * the existing graph away and hands back an empty one, losing the old
	 * function's nodes with no error anywhere (BlueprintEditorUtils.cpp:2318).
	 * To regenerate contents, ClearGraph first.
	 *
	 * The graph arrives with an entry node and NO pins. Parameters are added
	 * with AddFunctionInput / AddFunctionOutput.
	 */
	UFUNCTION(BlueprintCallable, Category = "BRMK|Blueprint")
	static FString AddFunctionGraph(UBlueprint* Blueprint, FName FunctionName);

	/**
	 * Compiles the blueprint.
	 *
	 * Returns 0 when it compiled without errors, 1 when it failed, -1 when the
	 * argument was null. This is NOT an error count, despite what this comment
	 * used to claim: the engine's CompileBlueprint returns nothing countable,
	 * and the value here is a test on Blueprint->Status.
	 *
	 * Zero proves less than it looks like. A graph whose pins failed to parse
	 * compiles perfectly and does nothing; warnings do not show up here at all.
	 */
	UFUNCTION(BlueprintCallable, Category = "BRMK|Blueprint")
	static int32 CompileBlueprint(UBlueprint* Blueprint);

	/**
	 * Blueprint status as a string: UpToDate, UpToDateWithWarnings, Error,
	 * Dirty, BeingCreated, Unknown.
	 *
	 * Exists because CompileBlueprint collapses to 0/1 and WARNINGS are
	 * invisible in it - a blueprint carrying a meaningful warning counts as a
	 * clean success.
	 */
	UFUNCTION(BlueprintCallable, Category = "BRMK|Blueprint")
	static FString GetBlueprintStatus(UBlueprint* Blueprint);

	/**
	 * The blueprint's current parent class.
	 *
	 * Python cannot read this on its own: UBlueprint::ParentClass is declared
	 * UPROPERTY(AssetRegistrySearchable) with no CPF_Edit, and
	 * PropertyAccessUtil - which is what get_editor_property goes through -
	 * refuses anything that is not editable. The stub file proves it: the
	 * "Editor Properties" list of unreal.Blueprint has no parent_class entry.
	 */
	UFUNCTION(BlueprintCallable, Category = "BRMK|Blueprint")
	static UClass* GetParentClass(UBlueprint* Blueprint);

	/**
	 * Changes the blueprint's parent class - the Class Settings "Parent Class"
	 * picker, done from a script.
	 *
	 * Follows FBlueprintEditor::ReparentBlueprint_NewParentChosen
	 * (BlueprintEditor.cpp:3019) step for step, including the compile flag it
	 * sets: UseDeltaSerializationDuringReinstancing. That flag is the whole
	 * point of reparenting to a subclass - with it, only the values the child
	 * actually overrode are carried across, and everything it left alone falls
	 * through to the NEW parent's defaults. Without it the child keeps the old
	 * parent's values verbatim and inherits nothing.
	 *
	 * Returns 0 when the blueprint compiled clean, 1 when it ended in
	 * BS_Error (same measure CompileBlueprint above uses), or:
	 *   -1  null blueprint or null class
	 *   -2  the new parent descends from this blueprint (would be a cycle)
	 *   -3  blueprint type cannot be reparented (interface / function library)
	 *   -4  the generated class kept its old super even after a forced recompile
	 */
	UFUNCTION(BlueprintCallable, Category = "BRMK|Blueprint")
	static int32 ReparentBlueprint(UBlueprint* Blueprint, UClass* NewParentClass);

	/**
	 * The super of the GENERATED class, which is the only proof the reparent
	 * actually landed. ParentClass is just a field on the asset; if the
	 * compilation manager downgraded the job to skeleton-only it never runs
	 * CompileClassLayout, and the two disagree while every log stays clean.
	 */
	UFUNCTION(BlueprintCallable, Category = "BRMK|Blueprint")
	static UClass* GetGeneratedSuperClass(UBlueprint* Blueprint);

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

	// -------------------------------------------------- functions with parameters
	//
	// WHY THIS IS HERE. `AddFunctionGraph` makes a graph with just the entry
	// node and NO PINS AT ALL: `CreateFunctionGraphTerminators` with a `nullptr`
	// class creates `UK2Node_FunctionEntry` and stops there
	// (`EdGraphSchema_K2.cpp:3080-3168`). In 4.27 parameters are added only by
	// `UK2Node_EditablePinBase::CreateUserDefinedPin`, which the editor calls
	// from the Details panel - and a script had no way to reach it at all.
	//
	// The consequence was structural, not stylistic: being unable to make a
	// function with arguments means ALL the logic stays in the Event Graph as
	// one canvas. That is exactly where graphs with wires running right to
	// left across half the screen come from.
	//
	// THE PIN DIRECTION IS INVERTED HERE, and that is easy to trip over: a
	// function input is an `EGPD_Output` pin on the ENTRY node (data flows from
	// it into the graph), an output is an `EGPD_Input` pin on the RESULT node.
	// Same as the editor: `BlueprintDetailsCustomization.cpp:5118` and `:5211`.

	/**
	 * Adds an INPUT parameter to the function.
	 *
	 * PinCategory is the K2 category string: "bool", "int", "float", "name",
	 * "string", "object", "struct", "class", "byte". For "object"/"class"
	 * SubCategoryObject is the class OBJECT (`unreal.Actor.static_class()`),
	 * for "struct" it is `unreal.Vector.static_struct()`.
	 *
	 * Returns false if the graph does not exist, has no entry node, or the
	 * schema refused that type.
	 */
	UFUNCTION(BlueprintCallable, Category = "BRMK|Blueprint")
	static bool AddFunctionInput(UBlueprint* Blueprint, const FString& GraphName,
		FName PinName, const FString& PinCategory, UObject* SubCategoryObject = nullptr,
		const FString& DefaultValue = TEXT(""), bool bIsArray = false);

	/**
	 * Adds an OUTPUT parameter, creating the result node if needed.
	 *
	 * An empty graph has no result node at all - it is created by
	 * `FindOrCreateFunctionResultNode`, as the editor does on the first output.
	 */
	UFUNCTION(BlueprintCallable, Category = "BRMK|Blueprint")
	static bool AddFunctionOutput(UBlueprint* Blueprint, const FString& GraphName,
		FName PinName, const FString& PinCategory, UObject* SubCategoryObject = nullptr,
		bool bIsArray = false);

	/**
	 * Adds a LOCAL variable to the function.
	 *
	 * There were none until now, and the project made do with member variables
	 * as locals: `SwapLinVel`/`SwapAngVel` exist only to carry a velocity
	 * across four nodes. Every such variable stays in the Blueprint's public
	 * interface forever and clutters the Details panel.
	 */
	UFUNCTION(BlueprintCallable, Category = "BRMK|Blueprint")
	static bool AddFunctionLocal(UBlueprint* Blueprint, const FString& GraphName,
		FName VariableName, const FString& PinCategory,
		UObject* SubCategoryObject = nullptr, const FString& DefaultValue = TEXT(""),
		bool bIsArray = false);

	/**
	 * Sets the function flags: `bPure` - pure (no execution pins),
	 * `bConst` - const.
	 *
	 * WARNING: making a function pure only makes sense when it has no execution
	 * links. The flag by itself does not remove them.
	 */
	UFUNCTION(BlueprintCallable, Category = "BRMK|Blueprint")
	static bool SetFunctionFlags(UBlueprint* Blueprint, const FString& GraphName,
		bool bPure, bool bConst);

	/**
	 * The function's parameters as strings "in|Name|category",
	 * "out|Name|category", "local|Name|category".
	 *
	 * The ONLY independent check that a parameter actually landed: a clean
	 * compile proves nothing here, exactly as with pins in T3D.
	 */
	UFUNCTION(BlueprintCallable, Category = "BRMK|Blueprint")
	static TArray<FString> ListFunctionParameters(UBlueprint* Blueprint,
		const FString& GraphName);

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
	static void EnsureUpToDate(UBlueprint* Blueprint);
};
