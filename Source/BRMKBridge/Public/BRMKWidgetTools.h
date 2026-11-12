// BRMK Bridge - UMG widget tree authoring exposed to Python.
//
// Why: UWidgetBlueprint::WidgetTree is not reflected to Python in 4.27, so a
// widget blueprint can be created from Python but stays empty - nothing can be
// put on the canvas. A HUD element of a mod (FlatOut's nitro bar) needs exactly
// that: a canvas root with an image anchored to a screen corner whose brush is
// a material the game drives through a dynamic instance. Everything here is a
// static UFUNCTION, the shape Python can call.

#pragma once

#include "CoreMinimal.h"
#include "Kismet/BlueprintFunctionLibrary.h"
#include "BRMKWidgetTools.generated.h"

class UWidgetBlueprint;
class UWidget;

UCLASS()
class BRMKBRIDGE_API UBRMKWidgetTools : public UBlueprintFunctionLibrary
{
	GENERATED_BODY()

public:
	/**
	 * Makes sure the widget blueprint's root is a CanvasPanel (creates one when
	 * the tree is empty). Returns the root's name, or an empty string when the
	 * tree already has a root of another class (left untouched).
	 */
	UFUNCTION(BlueprintCallable, Category = "BRMK|Widget")
	static FString EnsureCanvasRoot(UWidgetBlueprint* WidgetBlueprint);

	/**
	 * Adds an Image named Name to the root canvas, replacing a widget of the
	 * same name. BrushResource is a material or a texture. The canvas slot gets
	 * the anchors (AnchorMin..AnchorMax), alignment (pivot, 0..1), position and
	 * size in slate units, and the z order. bIsVariable exposes the image to the
	 * graph (and to GetWidgetFromName at runtime it is reachable either way).
	 * The blueprint is marked structurally modified and compiled. Returns true
	 * on success.
	 */
	UFUNCTION(BlueprintCallable, Category = "BRMK|Widget")
	static bool AddImage(UWidgetBlueprint* WidgetBlueprint, FName Name, UObject* BrushResource,
		FVector2D AnchorMin, FVector2D AnchorMax, FVector2D Alignment,
		FVector2D Position, FVector2D Size, int32 ZOrder, bool bIsVariable);

	/**
	 * Adds a widget of any UMG class (TextBlock, Border, Button, Slider, VerticalBox...) named Name,
	 * replacing a widget of the same name. With ParentName None it goes on the root canvas and the
	 * canvas slot gets anchors, alignment, position, size, z order and auto size; otherwise it is
	 * added to that panel (VerticalBox, Border, Overlay...) and the canvas fields are ignored.
	 * Returns the widget template so Python can set its properties (text, font, colours) - call
	 * RecompileWidgetBlueprint afterwards. Returns None on failure.
	 */
	UFUNCTION(BlueprintCallable, Category = "BRMK|Widget")
	static UWidget* AddWidget(UWidgetBlueprint* WidgetBlueprint, UClass* WidgetClass, FName Name, FName ParentName,
		FVector2D AnchorMin, FVector2D AnchorMax, FVector2D Alignment,
		FVector2D Position, FVector2D Size, int32 ZOrder, bool bAutoSize, bool bIsVariable);

	/** The named widget template of the tree (None when absent), for edits from Python. */
	UFUNCTION(BlueprintCallable, Category = "BRMK|Widget")
	static UWidget* FindWidget(UWidgetBlueprint* WidgetBlueprint, FName Name);

	/** Re-sets the canvas slot of a widget that sits on a canvas panel. Returns false otherwise. */
	UFUNCTION(BlueprintCallable, Category = "BRMK|Widget")
	static bool SetCanvasSlot(UWidgetBlueprint* WidgetBlueprint, FName Name, FVector2D AnchorMin, FVector2D AnchorMax,
		FVector2D Alignment, FVector2D Position, FVector2D Size, int32 ZOrder, bool bAutoSize);

	/** Marks the widget blueprint structurally modified and compiles it (after template edits). */
	UFUNCTION(BlueprintCallable, Category = "BRMK|Widget")
	static void RecompileWidgetBlueprint(UWidgetBlueprint* WidgetBlueprint);

	/** Removes the named widget from the tree. Returns true if it was there. */
	UFUNCTION(BlueprintCallable, Category = "BRMK|Widget")
	static bool RemoveWidget(UWidgetBlueprint* WidgetBlueprint, FName Name);

	/**
	 * Readback: one line per widget, "Name|Class|Parent|anchors|alignment|
	 * position|size|z|brush resource". The only way to verify from Python.
	 */
	UFUNCTION(BlueprintCallable, Category = "BRMK|Widget")
	static TArray<FString> DescribeWidgetTree(UWidgetBlueprint* WidgetBlueprint);
};
