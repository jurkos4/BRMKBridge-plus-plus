#pragma once
#include "CoreMinimal.h"
#include "Kismet/BlueprintFunctionLibrary.h"
#include "BRMKDev.generated.h"

class UBlueprint;
class UTextureRenderTarget2D;

// Called from the editor's Python (brmk-dev MCP). Everything returns JSON text so one call can carry a whole answer.
UCLASS()
class UBRMKDev : public UBlueprintFunctionLibrary
{
	GENERATED_BODY()
public:
	/** Nodes of a graph: guid, class, title, position, pins with defaults and links. Filter = text in title/class; Near = guid, with Depth links around it. */
	UFUNCTION(BlueprintCallable, Category = "BRMK|Dev")
	static FString ReadGraph(UBlueprint* Blueprint, const FString& GraphName, const FString& Filter, const FString& Near, int32 Depth);

	/** Applies a list of edits as one undo step; the first failure takes all of them back. See brmk-dev bp_edit for the operations. */
	UFUNCTION(BlueprintCallable, Category = "BRMK|Dev")
	static FString EditGraph(UBlueprint* Blueprint, const FString& GraphName, const FString& OpsJson);

	/** Compiles and returns every message with the node it belongs to. */
	UFUNCTION(BlueprintCallable, Category = "BRMK|Dev")
	static FString Compile(UBlueprint* Blueprint);

	/** Counts every node of Blueprint that runs from now on; for the nodes in Watch (guids) also keeps the last Samples pin values. */
	UFUNCTION(BlueprintCallable, Category = "BRMK|Dev")
	static bool TraceStart(UBlueprint* Blueprint, const TArray<FString>& Watch, int32 Samples);
	UFUNCTION(BlueprintCallable, Category = "BRMK|Dev")
	static FString TraceRead(bool bStop);

	/** Mode 0 standalone, 1 listen server, 2 clients of a dedicated server. The user's own play settings are not touched. */
	UFUNCTION(BlueprintCallable, Category = "BRMK|Dev")
	static bool PlayStart(int32 Players, int32 Mode, int32 Width, int32 Height);
	UFUNCTION(BlueprintCallable, Category = "BRMK|Dev")
	static void PlayLateJoin();
	/** Key to the player of one play world, as if typed in its window; needs no focus. Event: 0 pressed, 1 released, 2 repeat, 3 double click. */
	UFUNCTION(BlueprintCallable, Category = "BRMK|Dev")
	static bool Key(UWorld* World, FName KeyName, int32 Event, float Amount);
	/** Mouse or stick axis (MouseX, MouseY, Gamepad_LeftX ...). */
	UFUNCTION(BlueprintCallable, Category = "BRMK|Dev")
	static bool Axis(UWorld* World, FName KeyName, float Delta, float DeltaTime);

	/** A mouse on what is drawn in a play window, X and Y from 0 to 1. Event: -1 only look, 0 move, 1 press, 2 release, 3 wheel. Answers with what lies there, innermost first (Blueprint widgets with their class path).
	 *  It uses a mouse of its own: the real one is not moved. PointerEnd gives Slate the real mouse back. */
	UFUNCTION(BlueprintCallable, Category = "BRMK|Dev")
	static TArray<FString> Pointer(UWorld* World, float X, float Y, int32 Event, FName Button, float Wheel);
	UFUNCTION(BlueprintCallable, Category = "BRMK|Dev")
	static void PointerEnd();
	/** Key or text to the window that has the focus in a play world (Key goes past the windows, straight to the player). */
	UFUNCTION(BlueprintCallable, Category = "BRMK|Dev")
	static bool UiKey(UWorld* World, FName KeyName, bool bDown, const FString& Text);

	/** Bad connection for this world's outgoing packets: lag and jitter in ms, loss and duplicates in %. */
	UFUNCTION(BlueprintCallable, Category = "BRMK|Dev")
	static bool NetConditions(UWorld* World, int32 LagMs, int32 JitterMs, int32 LossPercent, int32 DupPercent);

	/** What a player sees. With bUI the window with menus and HUD, else the 3D picture only. */
	UFUNCTION(BlueprintCallable, Category = "BRMK|Dev")
	static bool SaveView(UWorld* World, const FString& PngPath, bool bUI);
	UFUNCTION(BlueprintCallable, Category = "BRMK|Dev")
	static bool SaveRenderTarget(UTextureRenderTarget2D* Target, const FString& PngPath);

	/** Any actor into a play world; the Blueprint nodes for this are hidden from Python. */
	UFUNCTION(BlueprintCallable, Category = "BRMK|Dev")
	static AActor* SpawnIn(UWorld* World, TSubclassOf<AActor> Class, const FTransform& Where);

	/** Properties of any object. Path empty: all that differ from the default (bAll: every one), else the value at the path ("Mesh.RelativeLocation.X", "Items[2]"). */
	UFUNCTION(BlueprintCallable, Category = "BRMK|Dev")
	static FString Look(UObject* Object, const FString& Path, const FString& Filter, bool bAll, int32 Longest);
	/** Sets the value at the path from text, one undo step; objects of a play session are changed silently. */
	UFUNCTION(BlueprintCallable, Category = "BRMK|Dev")
	static FString Change(UObject* Object, const FString& Path, const FString& Value);
	/** Calls any function by name; args and results as text by parameter name. */
	UFUNCTION(BlueprintCallable, Category = "BRMK|Dev")
	static FString Invoke(UObject* Object, const FString& FunctionName, const FString& ArgsJson, UObject* WorldObject);
	/** Functions with their parameters, and properties, whose name contains Filter. */
	UFUNCTION(BlueprintCallable, Category = "BRMK|Dev")
	static TArray<FString> ClassInfo(UClass* Class, const FString& Filter, bool bInherited);
	UFUNCTION(BlueprintCallable, Category = "BRMK|Dev")
	static UClass* ClassNamed(const FString& Name);
	/** Makes a menu part (Class given) or moves one (Class none) into Parent at Index (-1 = last). */
	UFUNCTION(BlueprintCallable, Category = "BRMK|Dev")
	static FString WidgetPut(UBlueprint* Blueprint, UClass* Class, const FString& Name, const FString& Parent, int32 Index);
	UFUNCTION(BlueprintCallable, Category = "BRMK|Dev")
	static FString WidgetDrop(UBlueprint* Blueprint, const FString& Name);
	UFUNCTION(BlueprintCallable, Category = "BRMK|Dev")
	static void LockStockLevels(bool bLock);
	UFUNCTION(BlueprintCallable, Category = "BRMK|Dev")
	static bool StockLevelsLocked();
	/** One entry of a String Table asset (Python cannot write them): texts taken from it count as the same text everywhere. */
	UFUNCTION(BlueprintCallable, Category = "BRMK|Dev")
	static bool TableText(class UStringTable* Table, const FString& Key, const FString& Text);
};
