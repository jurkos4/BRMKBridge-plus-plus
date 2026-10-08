// BRMK Bridge - Cascade particle authoring exposed to Python.
//
// Why: UParticleSystem::Emitters is a protected UPROPERTY, so from Python a
// particle system is a black box - it can be spawned but not built. The port
// needs FlatOut 2 effects rebuilt from the game's own numbers (Glass.h,
// Debris.h, Blast.h, Spark.h) on the game's own atlas, so the emitters have to
// be constructed in C++. Everything here is a static UFUNCTION, the shape
// Python can call.

#pragma once

#include "CoreMinimal.h"
#include "Kismet/BlueprintFunctionLibrary.h"
#include "BRMKParticleTools.generated.h"

class UParticleSystem;
class UMaterialInterface;

/**
 * One sprite burst emitter: N particles spawned at once, each living
 * Life[min..max] seconds, sized Size[min..max] uu, thrown with a speed of
 * Speed[min..max] uu/s in a random direction (cone around +Z when ConeHalfAngle
 * < 180, in DEGREES since 1.2.3 - before that the value went raw into
 * VelocityCone::Angle, whose unit is ~182 degrees, so every cone was a full
 * sphere), pulled down by Gravity uu/s^2, spinning at up to RotationRate rad/s,
 * fading out over the last FadeFraction of life. Scale growth GrowPerSecond
 * multiplies size linearly over life (Blast rings and smoke grow, glass does not).
 * SpawnRate > 0 turns the emitter into a continuous, endlessly looping stream of
 * SpawnRate particles per second (Count is then ignored) - ambient effects such
 * as FlatOut's StreetSteam and FireSpray. AccelMin/AccelMax add a random
 * constant acceleration in the emitter's local space (wind drift of steam).
 * LocationMin/LocationMax (both non-zero box) spawn each particle at a uniform
 * point of that box in the emitter's local space - FlatOut's burning objects
 * spawn fire anywhere inside the object's box, so the emitter sits on the
 * object with the object's own transform. MaxDrawCount > 0 caps how many
 * particles of the emitter are drawn (FlatOut caps its single particle batch).
 */
USTRUCT(BlueprintType)
struct FBRMKBurstEmitterSpec
{
	GENERATED_BODY()

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "BRMK") FString Name = TEXT("Burst");
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "BRMK") UMaterialInterface* Material = nullptr;
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "BRMK") int32 Count = 50;
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "BRMK") float LifeMin = 0.5f;
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "BRMK") float LifeMax = 1.0f;
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "BRMK") float SizeMin = 10.f;
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "BRMK") float SizeMax = 20.f;
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "BRMK") float SpeedMin = 100.f;
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "BRMK") float SpeedMax = 300.f;
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "BRMK") float ConeHalfAngle = 180.f;
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "BRMK") float Gravity = 981.f;
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "BRMK") float RotationRate = 3.f;
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "BRMK") float GrowPerSecond = 0.f;
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "BRMK") float FadeFraction = 0.4f;
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "BRMK") float Drag = 0.f;
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "BRMK") FLinearColor Color = FLinearColor::White;
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "BRMK") float Delay = 0.f;
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "BRMK") bool bVelocityAligned = false;
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "BRMK") float SpawnRate = 0.f;
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "BRMK") FVector AccelMin = FVector::ZeroVector;
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "BRMK") FVector AccelMax = FVector::ZeroVector;
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "BRMK") FVector LocationMin = FVector::ZeroVector;
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "BRMK") FVector LocationMax = FVector::ZeroVector;
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "BRMK") int32 MaxDrawCount = 0;
	/**
	 * Ring spawn (Cylinder location, height axis = local Y, so the circle lies in
	 * the emitter's local XZ plane): radius uniform in [RingRadiusMin, RingRadiusMax]
	 * uu, ring thickness RingThickness uu along local Y. Off while RingRadiusMax <= 0.
	 * The radius follows the component's rotation but not its scale.
	 */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "BRMK") float RingRadiusMin = 0.f;
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "BRMK") float RingRadiusMax = 0.f;
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "BRMK") float RingThickness = 0.f;
	/** Only the half of the ring with local +Z (arches whose bottom is underground). */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "BRMK") bool bRingUpperHalf = false;
	/** The cone direction (+Z) in world space instead of the component's space. */
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "BRMK") bool bVelocityWorldSpace = false;
};

UCLASS()
class BRMKBRIDGE_API UBRMKParticleTools : public UBlueprintFunctionLibrary
{
	GENERATED_BODY()

public:
	/**
	 * Creates (or replaces) a particle system asset at PackagePath/AssetName
	 * made of the given burst emitters. Returns the asset or nullptr.
	 */
	UFUNCTION(BlueprintCallable, Category = "BRMK|Particles")
	static UParticleSystem* BuildBurstSystem(const FString& PackagePath,
		const FString& AssetName, const TArray<FBRMKBurstEmitterSpec>& Emitters);

	/** Emitter count of a system - the only way to verify from Python. */
	UFUNCTION(BlueprintCallable, Category = "BRMK|Particles")
	static int32 CountEmitters(UParticleSystem* System);

	/** Emitter names and burst counts, one "Name:Count" per entry. */
	UFUNCTION(BlueprintCallable, Category = "BRMK|Particles")
	static TArray<FString> DescribeEmitters(UParticleSystem* System);

	/**
	 * Distance LOD, the way the Cascade editor's "Add LOD" does it: every
	 * emitter gets Distances.Num() LOD levels, LOD i starting at Distances[i]
	 * (cm from the camera; Distances[0] is forced to 0) and spawning
	 * SpawnScales[i] of LOD 0's rate and burst counts (0 = nothing new). All
	 * other modules stay shared with LOD 0, so the effect looks the same, only
	 * thinner. LODMethod becomes Automatic. Rebuilding from LOD 0 each call, so
	 * running it twice does not stack. Returns the LOD count or -1.
	 */
	UFUNCTION(BlueprintCallable, Category = "BRMK|Particles")
	static int32 SetDistanceLODs(UParticleSystem* System, const TArray<float>& Distances,
		const TArray<float>& SpawnScales);

	/** Readback: "LODs:N method:M dist:a,b,c" then "Emitter:rate0,rate1,..." per emitter. */
	UFUNCTION(BlueprintCallable, Category = "BRMK|Particles")
	static TArray<FString> DescribeLODs(UParticleSystem* System);
};
