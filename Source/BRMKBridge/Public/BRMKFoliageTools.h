// BRMK Bridge - the editor's foliage system exposed to Python.
//
// Why this exists: unreal.InstancedFoliageActor has no functions at all in
// 4.27, so nothing can add, read or remove foliage instances from a script.
// The alternative - HISM components on a Blueprint actor - has no per-instance
// culling per type, no painting rules, and is wiped by consolidate_assets.
// Real foliage is what the editor's Foliage mode produces: an
// AInstancedFoliageActor per level holding one HISM per UFoliageType, saved
// with the map and rendered by the shipped game (the class names are present
// in BrickRigsSteam-Win64-Shipping.exe).
//
// Every mutation goes through FFoliageInfo (Foliage.dll), never through the
// HISM directly: the modkit changed UInstancedStaticMeshComponent::AddInstance
// to take an extra BodyIndex, and UPrimitiveComponent's vtable is shifted.
// Foliage.dll's own export set is identical to stock, which is why calling into
// it is safe.

#pragma once

#include "CoreMinimal.h"
#include "Kismet/BlueprintFunctionLibrary.h"
#include "BRMKFoliageTools.generated.h"

class AActor;
class AInstancedFoliageActor;
class UFoliageType;
class UFoliageType_InstancedStaticMesh;
class UProceduralFoliageComponent;
class UStaticMesh;
class UWorld;

UCLASS()
class BRMKBRIDGE_API UBRMKFoliageTools : public UBlueprintFunctionLibrary
{
	GENERATED_BODY()

public:
	/** The foliage actor of the world's current level; created when bCreate. World null = editor world. */
	UFUNCTION(BlueprintCallable, Category = "BRMK|Foliage")
	static AInstancedFoliageActor* GetFoliageActor(UWorld* World, bool bCreate = true);

	/** "TypePath|SourceMeshPath|InstanceCount|Initialized" per foliage type on the actor. */
	UFUNCTION(BlueprintCallable, Category = "BRMK|Foliage")
	static TArray<FString> ListFoliageTypes(AInstancedFoliageActor* FoliageActor);

	UFUNCTION(BlueprintCallable, Category = "BRMK|Foliage")
	static TArray<UFoliageType*> GetFoliageTypes(AInstancedFoliageActor* FoliageActor);

	/** -1 when the type is not on the actor. */
	UFUNCTION(BlueprintCallable, Category = "BRMK|Foliage")
	static int32 GetInstanceCount(AInstancedFoliageActor* FoliageActor, UFoliageType* Type);

	/**
	 * Find-or-create a SAVED FoliageType_InstancedStaticMesh asset and assign its
	 * mesh through the editor's property-change path (bounds, update guid, notify
	 * loaded foliage actors). Never rename-and-recreate: an actor keying the old
	 * object would drop every instance on load.
	 */
	UFUNCTION(BlueprintCallable, Category = "BRMK|Foliage")
	static UFoliageType_InstancedStaticMesh* CreateFoliageTypeAsset(const FString& PackagePath,
		const FString& AssetName, UStaticMesh* Mesh);

	/** Registers the type on the actor; returns the object actually used as key (the same one for assets). */
	UFUNCTION(BlueprintCallable, Category = "BRMK|Foliage")
	static UFoliageType* AddFoliageType(AInstancedFoliageActor* FoliageActor, UFoliageType* Type);

	/** Explicit world transforms, no trace, no base component. Returns how many were added, -1 on error. */
	UFUNCTION(BlueprintCallable, Category = "BRMK|Foliage")
	static int32 AddInstancesFromTransforms(AInstancedFoliageActor* FoliageActor, UFoliageType* Type,
		const TArray<FTransform>& Transforms, bool bRefresh = true);

	/**
	 * Paint: trace down from each point (X, Y, Z+TraceUp -> Z-TraceDown) with the
	 * Foliage mode's own trace and placement (align to normal, random yaw and
	 * scale, Z offset, height/slope/radius rules of the type, collision check).
	 * Instances land in the foliage actor of the level owning the hit surface.
	 * Seed != 0 makes the scatter reproducible. Returns the placed count.
	 */
	UFUNCTION(BlueprintCallable, Category = "BRMK|Foliage")
	static int32 AddInstancesByTrace(UWorld* World, UFoliageType* Type, const TArray<FVector>& Points,
		float TraceUp = 10000.f, float TraceDown = 200000.f, bool bAllowLandscape = true,
		bool bAllowStaticMesh = true, bool bAllowBSP = false, bool bAllowFoliage = false,
		bool bCheckRadius = true, int32 Seed = 0, bool bRefresh = true);

	/**
	 * Turn placed actors into foliage instances of Type. The transform comes from
	 * the first StaticMeshComponent (bUseMeshComponent) - BP_BreakableProp's mesh
	 * sits 90 degrees off its root - or from the actor. bDestroyActors removes the
	 * originals afterwards (full editor only). Returns how many instances were added.
	 */
	UFUNCTION(BlueprintCallable, Category = "BRMK|Foliage")
	static int32 AddInstancesFromActors(AInstancedFoliageActor* FoliageActor, UFoliageType* Type,
		const TArray<AActor*>& Actors, bool bUseMeshComponent = true, bool bDestroyActors = false,
		bool bRefresh = true);

	/** World transforms of the instances, all or only inside Box (bUseBox). */
	UFUNCTION(BlueprintCallable, Category = "BRMK|Foliage")
	static TArray<FTransform> GetInstanceTransforms(AInstancedFoliageActor* FoliageActor, UFoliageType* Type,
		const FBox& Box, bool bUseBox = false);

	UFUNCTION(BlueprintCallable, Category = "BRMK|Foliage")
	static int32 RemoveInstancesInBox(AInstancedFoliageActor* FoliageActor, UFoliageType* Type, const FBox& Box);

	/** All instances of the type; bRemoveType also drops the type (and its component) from the actor. */
	UFUNCTION(BlueprintCallable, Category = "BRMK|Foliage")
	static int32 RemoveAllInstances(AInstancedFoliageActor* FoliageActor, UFoliageType* Type, bool bRemoveType = false);

	/**
	 * The "Resimulate" button of a ProceduralFoliageVolume: run the spawner,
	 * (optionally) drop the previous procedural instances, trace and place the
	 * desired ones. Returns the placed count, -1 when the simulation failed.
	 * Python: F.run_procedural_foliage(volume.get_editor_property("procedural_component"), True)
	 */
	UFUNCTION(BlueprintCallable, Category = "BRMK|Foliage")
	static int32 RunProceduralFoliage(UProceduralFoliageComponent* Component, bool bRemoveExisting = true);

	/** Synchronous HISM tree rebuild for one type (null = every type); returns how many were refreshed. */
	UFUNCTION(BlueprintCallable, Category = "BRMK|Foliage")
	static int32 RefreshFoliage(AInstancedFoliageActor* FoliageActor, UFoliageType* Type);
};
