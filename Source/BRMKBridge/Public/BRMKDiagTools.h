// BRMK Bridge - runtime layout probes.
//
// Why this exists: the modkit is a licensee build of 4.27 whose Engine module
// differs from the stock one in ~100 exported symbols, and the differences
// include NEW VIRTUAL functions (AActor::CanBeDamaged, UPrimitiveComponent::
// WeldTo, UInstancedStaticMeshComponent::AddInstance...). A virtual added in
// the middle of a class shifts every later vtable slot, and a member added
// anywhere shifts every later member offset. Code compiled against the stock
// headers then reads the wrong field or jumps into the wrong function, and
// the failure is an access violation with no useful message - or, worse,
// silently wrong data.
//
// Nothing here can prove a vtable is intact, but the class SIZE is cheap to
// compare: sizeof(T) baked into this DLL versus the size the running editor
// reports for the same UClass. Equal sizes make it very likely that no member
// was added; a mismatch is proof that member access on that class is unsafe
// from this plugin. Run CheckClassLayouts() once after every rebuild and read
// the answer before trusting any inline accessor.

#pragma once

#include "CoreMinimal.h"
#include "Kismet/BlueprintFunctionLibrary.h"
#include "BRMKDiagTools.generated.h"

UCLASS()
class BRMKBRIDGE_API UBRMKDiagTools : public UBlueprintFunctionLibrary
{
	GENERATED_BODY()

public:
	/**
	 * One line per probed class: "Class|compiled|runtime|OK" or "...|MISMATCH".
	 * "compiled" is sizeof() from the stock 4.27 headers this DLL was built
	 * with, "runtime" is UStruct::GetStructureSize() of the editor's class.
	 */
	UFUNCTION(BlueprintCallable, Category = "BRMK|Diag")
	static TArray<FString> CheckClassLayouts();

	/** How many probed classes mismatch. 0 means every member offset used by this plugin is trustworthy. */
	UFUNCTION(BlueprintCallable, Category = "BRMK|Diag")
	static int32 CountLayoutMismatches();

	/** Byte offset of a reflected property inside the running editor's class, or -1. */
	UFUNCTION(BlueprintCallable, Category = "BRMK|Diag")
	static int32 GetPropertyOffset(UClass* Class, FName PropertyName);

	/**
	 * Any reflected property of any object as text (FProperty::ExportTextItem),
	 * including properties Python cannot see: classes that are not BlueprintType
	 * come to Python as a bare Object without their properties, and properties
	 * that are only EditAnywhere/config are not scriptable at all. Example:
	 * UserInterfaceSettings.ApplicationScale, the value behind Brick Rigs' UI
	 * scale slider. Returns false when the property does not exist.
	 */
	UFUNCTION(BlueprintCallable, Category = "BRMK|Diag")
	static bool GetPropertyText(UObject* Object, FName PropertyName, FString& OutText);

	/**
	 * The writing half: FProperty::ImportText through reflection, wrapped in
	 * PreEditChange/PostEditChangeProperty like a Details panel edit. Never by
	 * member offset, which the Mod Kit's changed engine classes make unsafe.
	 * In memory only: nothing is saved to config or to a package. Returns false
	 * when the property does not exist or the text does not parse.
	 */
	UFUNCTION(BlueprintCallable, Category = "BRMK|Diag")
	static bool SetPropertyText(UObject* Object, FName PropertyName, const FString& Text);

	/** Plugin version and build stamp, so a stale DLL can be told from a fresh one. */
	UFUNCTION(BlueprintCallable, Category = "BRMK|Diag")
	static FString GetBridgeVersion();

	/** Every BRMK* function library class the editor currently knows, with its function count. */
	UFUNCTION(BlueprintCallable, Category = "BRMK|Diag")
	static TArray<FString> ListBridgeLibraries();
};
