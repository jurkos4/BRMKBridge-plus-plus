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
 * < 180), pulled down by Gravity uu/s^2, spinning at up to RotationRate rad/s,
 * fading out over the last FadeFraction of life. Scale growth GrowPerSecond
 * multiplies size linearly over life (Blast rings and smoke grow, glass does not).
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
};
