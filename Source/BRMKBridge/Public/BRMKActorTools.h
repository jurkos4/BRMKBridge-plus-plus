// BRMK Bridge - actors, instance components and spline helpers exposed to Python.
//
// Why this exists: UE 4.27 Python cannot add a component to an actor that is
// already placed in a level. unreal.Actor has no add_component of any kind
// (SubobjectDataSubsystem is UE5), and a component made with NewObject from
// Python is never registered nor listed in InstanceComponents, so it vanishes
// on save - measured on the grass HISM of Timberlands. USplineComponent and
// USplineMeshComponent themselves are fully scriptable once they exist; the
// missing piece is only "put one on this actor". BRMKBlueprintTools.AddComponent
// covers Blueprint assets; this library covers level actors.
//
// ABI rules that shaped every line (see README, "Plugin boundary"):
//  * the modkit added virtual functions to AActor (CanBeDamaged,
//    PreNetReceiveSubobjects) and to UPrimitiveComponent (SyncComponentToRBPhysics,
//    WeldTo family), so vtable slots of every virtual those classes and their
//    descendants declare are shifted. Such virtuals are called CLASS-QUALIFIED
//    (a direct call of the exported symbol), never through the vtable;
//  * members of AActor / USceneComponent / UActorComponent are read through
//    reflection, never through the FORCEINLINE accessors that bake an offset;
//  * USceneComponent::SetRelativeLocationAndRotation / MoveComponent gained a
//    parameter in the modkit, so the inline wrappers SetRelativeLocation,
//    SetRelativeRotation, AddRelativeLocation are unusable (LNK2019). Only
//    SetRelativeTransform / SetWorldTransform / AttachToComponent are used.

#pragma once

#include "CoreMinimal.h"
#include "Kismet/BlueprintFunctionLibrary.h"
#include "Engine/EngineTypes.h"
#include "Components/SplineMeshComponent.h"
#include "BRMKActorTools.generated.h"

class AActor;
class ULevel;
class UActorComponent;
class USceneComponent;
class UStaticMesh;
class UMaterialInterface;
class USplineComponent;
class USplineMeshComponent;

/** How BuildSplineMeshes dresses a spline. One struct instead of twelve arguments. */
USTRUCT(BlueprintType)
struct FBRMKSplineMeshSpec
{
	GENERATED_BODY()

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "BRMK") UStaticMesh* Mesh = nullptr;
	/** Slot 0 only; null keeps the mesh's own material. */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "BRMK") UMaterialInterface* MaterialOverride = nullptr;
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "BRMK") TEnumAsByte<ESplineMeshAxis::Type> ForwardAxis = ESplineMeshAxis::X;
	/** Start = end scale of the cross-section. */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "BRMK") FVector2D Scale = FVector2D(1.f, 1.f);
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "BRMK") float RollDegrees = 0.f;
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "BRMK") FVector UpDir = FVector(0.f, 0.f, 1.f);
	/** NAME_None keeps the mesh default. */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "BRMK") FName CollisionProfile = TEXT("BlockAll");
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "BRMK") TEnumAsByte<EComponentMobility::Type> Mobility = EComponentMobility::Static;
	/** <= 0: one mesh per spline segment; > 0: pieces of this length in uu. */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "BRMK") float PieceLength = 0.f;
	/** Written into ComponentTags so ClearSplineMeshes never touches hand-placed components. */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "BRMK") FName Tag = TEXT("BRMK_SplineMesh");
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "BRMK") bool bSmoothInterpRollScale = false;
};

UCLASS()
class BRMKBRIDGE_API UBRMKActorTools : public UBlueprintFunctionLibrary
{
	GENERATED_BODY()

public:
	/**
	 * A plain Actor with a DefaultSceneRoot INSTANCE component at Transform - what
	 * the editor's "Empty Actor" factory makes. Goes through UWorld::SpawnActor,
	 * not the viewport placement stack, so it also works in -run=pythonscript
	 * where EditorLevelLibrary.spawn_actor_from_class crashes. Level null = current.
	 */
	UFUNCTION(BlueprintCallable, Category = "BRMK|Actor")
	static AActor* SpawnEmptyActor(const FTransform& Transform, const FString& Label,
		bool bStaticRoot = true, ULevel* Level = nullptr);

	/**
	 * New INSTANCE component on a placed actor, the way the Details panel's
	 * "Add Component" does it: Modify, NewObject(RF_Transactional), mobility fix,
	 * attach, AddInstanceComponent, OnComponentCreated, RegisterComponent. It is
	 * saved with the level, shown in Details, undoable, and survives
	 * RerunConstructionScripts. AttachTo null = the root (or becomes the root when
	 * the actor has none). RelativeTransform is relative to AttachTo.
	 */
	UFUNCTION(BlueprintCallable, Category = "BRMK|Actor")
	static UActorComponent* AddInstanceComponent(AActor* Actor, UClass* ComponentClass, FName Name,
		USceneComponent* AttachTo, const FTransform& RelativeTransform, bool bInheritMobility = true,
		TEnumAsByte<EComponentMobility::Type> Mobility = EComponentMobility::Static,
		bool bRerunConstructionScripts = true);

	/** Removes an INSTANCE component by object name. Refuses SCS/native ones and DefaultSceneRoot, like the editor. */
	UFUNCTION(BlueprintCallable, Category = "BRMK|Actor")
	static bool RemoveComponentByName(AActor* Actor, FName Name);

	UFUNCTION(BlueprintCallable, Category = "BRMK|Actor")
	static UActorComponent* FindComponentByName(AActor* Actor, FName Name);

	/**
	 * Every component of the actor. OutInfo[i] = "Name|Class|CreationMethod|AttachParent",
	 * OutWorld[i] = world transform (identity for non-scene components). Python has no
	 * way to read CreationMethod at all; this is the only place it shows.
	 */
	UFUNCTION(BlueprintCallable, Category = "BRMK|Actor")
	static int32 ListComponents(AActor* Actor, TArray<UActorComponent*>& OutComponents,
		TArray<FString>& OutInfo, TArray<FTransform>& OutWorld);

	/** Destroys level actors the editor way (EditorDestroyActor). Full editor only; returns how many went. */
	UFUNCTION(BlueprintCallable, Category = "BRMK|Actor")
	static int32 DestroyActors(const TArray<AActor*>& Actors);

	// ------------------------------------------------------------- splines

	/**
	 * Replaces the points (auto tangents), sets the loop flag, and marks
	 * bSplineHasBeenEdited so a Blueprint construction script cannot reset them.
	 */
	UFUNCTION(BlueprintCallable, Category = "BRMK|Spline")
	static bool SetSplinePoints(USplineComponent* Spline, const TArray<FVector>& Points,
		bool bWorldSpace = true, bool bClosedLoop = false, bool bMarkEdited = true);

	/**
	 * One USplineMeshComponent per spline segment (or per Spec.PieceLength), attached
	 * to the spline with identity relative transform so spline-local == mesh-local.
	 * Returns the count and the components.
	 */
	UFUNCTION(BlueprintCallable, Category = "BRMK|Spline")
	static int32 BuildSplineMeshes(USplineComponent* Spline, const FBRMKSplineMeshSpec& Spec,
		TArray<USplineMeshComponent*>& OutMeshes);

	/** Destroys the instance spline meshes carrying Tag (NAME_None = the default tag) under this spline. */
	UFUNCTION(BlueprintCallable, Category = "BRMK|Spline")
	static int32 ClearSplineMeshes(USplineComponent* Spline, FName Tag = NAME_None,
		bool bOnlyAttachedToSpline = true);

	/**
	 * Transforms every Step uu along the spline: lateral offset along the right
	 * vector, jitter along/lateral/yaw, uniform scale in [ScaleMin, ScaleMax],
	 * deterministic by Seed. World space unless bLocal. Feed the result to
	 * BRMKFoliageTools.AddInstancesFromTransforms or to hism.add_instances.
	 */
	UFUNCTION(BlueprintCallable, Category = "BRMK|Spline")
	static TArray<FTransform> SampleSpline(USplineComponent* Spline, float Step, float StartDistance = 0.f,
		float LateralOffset = 0.f, float JitterAlong = 0.f, float JitterLateral = 0.f,
		float JitterYawDegrees = 0.f, float ScaleMin = 1.f, float ScaleMax = 1.f, int32 Seed = 0,
		bool bLocal = false);

	/** Number of points, length, closed flag: "points|length|closed". */
	UFUNCTION(BlueprintCallable, Category = "BRMK|Spline")
	static FString DescribeSpline(USplineComponent* Spline);
};
