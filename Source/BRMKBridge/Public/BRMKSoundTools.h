// BRMK Bridge - Sound cue authoring exposed to Python.
//
// Why: USoundCue's node graph is editor-only C++ (ConstructSoundNode is a
// template behind WITH_EDITOR) and none of it is reflected, so from Python a
// cue can be created but not filled in. FlatOut picks impact sounds at random
// from a small set and jitters pitch and gain per hit (collision_sounds.bed:
// SampleCount, Wave1..N, PitchRandom, GainRandom), which is exactly a
// Random -> Modulator cue. Building it here keeps the blueprint unchanged:
// the prop still holds one USoundBase.

#pragma once

#include "CoreMinimal.h"
#include "Kismet/BlueprintFunctionLibrary.h"
#include "BRMKSoundTools.generated.h"

class USoundCue;
class USoundWave;

UCLASS()
class BRMKBRIDGE_API UBRMKSoundTools : public UBlueprintFunctionLibrary
{
	GENERATED_BODY()

public:
	/**
	 * Creates (or replaces) a cue that plays one of Waves at random, with
	 * pitch and volume drawn from the given ranges. One wave is fine - the
	 * cue then only jitters. Returns the asset or nullptr.
	 */
	UFUNCTION(BlueprintCallable, Category = "BRMK|Sound")
	static USoundCue* BuildRandomCue(const FString& PackagePath, const FString& AssetName,
		const TArray<USoundWave*>& Waves, float PitchMin, float PitchMax,
		float VolumeMin, float VolumeMax);

	/** How many wave players the cue ended up with - the check from Python. */
	UFUNCTION(BlueprintCallable, Category = "BRMK|Sound")
	static int32 CountCueWaves(USoundCue* Cue);

	/** "wave|pitchMin..pitchMax|volMin..volMax" - readback for the report. */
	UFUNCTION(BlueprintCallable, Category = "BRMK|Sound")
	static TArray<FString> DescribeCue(USoundCue* Cue);
};
