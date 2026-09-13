// BRMK Bridge - reading a material graph from Python without walking every UObject.
//
// Why this exists, measured on the FlatOut port:
//
// 1. UMaterial::Expressions is not reachable through reflection - Python gets
//    "Material: Failed to find property 'expressions'". The only workaround is
//    unreal.ObjectIterator(), which walks EVERY UObject in the project and
//    compares each one's outer path to the material's. That is O(all objects)
//    for a question that should be a pointer dereference, and it was written
//    out by hand five separate times in one session because nothing could be
//    reused.
//
// 2. Blend mode is worse than slow, it is wrong. A MaterialInstanceConstant has
//    no 'blend_mode' property at all: the value lives on the master, and the
//    instance may carry an override in BasePropertyOverrides. Reading it
//    straight off the instance throws, and in a verifier with one outer
//    try/except that exception killed every later check too - each track then
//    reported "not built" with an EMPTY error list. UMaterialInterface already
//    has the virtual that resolves this correctly; it just is not exposed.
//
// Everything here is a static UFUNCTION on a UBlueprintFunctionLibrary, which
// the README establishes as the only shape that is safe against the modkit's
// shifted vtables.

#pragma once

#include "CoreMinimal.h"
#include "Kismet/BlueprintFunctionLibrary.h"
#include "BRMKMaterialTools.generated.h"

class UMaterial;
class UMaterialInterface;
class UMaterialExpression;

UCLASS()
class BRMKBRIDGE_API UBRMKMaterialTools : public UBlueprintFunctionLibrary
{
	GENERATED_BODY()

public:
	/**
	 * Blend mode as a plain string ("BLEND_Translucent", ...), resolved the way
	 * the renderer resolves it: through the instance chain and any base
	 * property override. Works on a master, an instance, or an instance of an
	 * instance. Empty string if Material is null.
	 */
	UFUNCTION(BlueprintCallable, Category = "BRMK|Material")
	static FString GetBlendMode(UMaterialInterface* Material);

	/** Shading models as strings, e.g. ["MSM_TwoSidedFoliage"]. */
	UFUNCTION(BlueprintCallable, Category = "BRMK|Material")
	static TArray<FString> GetShadingModels(UMaterialInterface* Material);

	/** True if the material is two-sided, resolved through the instance chain. */
	UFUNCTION(BlueprintCallable, Category = "BRMK|Material")
	static bool IsTwoSided(UMaterialInterface* Material);

	/**
	 * The master behind any interface: follows Parent until a UMaterial is
	 * reached. Returns the argument itself when it already is one.
	 */
	UFUNCTION(BlueprintCallable, Category = "BRMK|Material")
	static UMaterial* GetBaseMaterial(UMaterialInterface* Material);

	/** Every expression node of the graph, directly - no object iteration. */
	UFUNCTION(BlueprintCallable, Category = "BRMK|Material")
	static TArray<UMaterialExpression*> ListExpressions(UMaterialInterface* Material);

	/**
	 * The parameter node with this name, or null. Matches scalar, vector,
	 * texture and static-switch parameters alike.
	 */
	UFUNCTION(BlueprintCallable, Category = "BRMK|Material")
	static UMaterialExpression* FindParameter(UMaterialInterface* Material, FName ParameterName);

	/**
	 * Expressions feeding this node's inputs, in pin order, with the pin names
	 * in OutInputNames. An unconnected pin yields a null entry and keeps its
	 * slot, so index i of both arrays always describes the same pin.
	 */
	UFUNCTION(BlueprintCallable, Category = "BRMK|Material")
	static TArray<UMaterialExpression*> GetExpressionInputs(UMaterialExpression* Expression,
		TArray<FString>& OutInputNames);

	/**
	 * The node feeding one of the material's own outputs. Property is the
	 * EMaterialProperty value as an int (MP_BaseColor = 0, MP_EmissiveColor = 5,
	 * ...). Null when nothing is connected, which is also the normal answer for
	 * every slot when the material uses material attributes.
	 */
	UFUNCTION(BlueprintCallable, Category = "BRMK|Material")
	static UMaterialExpression* GetPropertyInput(UMaterialInterface* Material, int32 Property);

	/**
	 * One-line description: class name, parameter name or constant value, and
	 * the texture it samples when it has one. Enough to read a graph dump
	 * without a second round trip per node.
	 */
	UFUNCTION(BlueprintCallable, Category = "BRMK|Material")
	static FString DescribeExpression(UMaterialExpression* Expression);

	/**
	 * Names of every parameter in the graph, grouped by kind, as
	 * "Kind|Name" strings - a single call that answers "what can I set on an
	 * instance of this master".
	 */
	UFUNCTION(BlueprintCallable, Category = "BRMK|Material")
	static TArray<FString> ListParameters(UMaterialInterface* Material);
};
