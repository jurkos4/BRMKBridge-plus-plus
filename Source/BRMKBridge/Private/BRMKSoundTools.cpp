// BRMK Bridge - Sound cue authoring exposed to Python.

#include "BRMKSoundTools.h"

#include "AssetRegistryModule.h"
#include "Sound/SoundCue.h"
#include "Sound/SoundNode.h"
#include "Sound/SoundNodeModulator.h"
#include "Sound/SoundNodeRandom.h"
#include "Sound/SoundNodeWavePlayer.h"
#include "Sound/SoundWave.h"
#include "UObject/Package.h"

DEFINE_LOG_CATEGORY_STATIC(LogBRMKSound, Log, All);

USoundCue* UBRMKSoundTools::BuildRandomCue(const FString& PackagePath, const FString& AssetName,
	const TArray<USoundWave*>& Waves, float PitchMin, float PitchMax,
	float VolumeMin, float VolumeMax)
{
	if (AssetName.IsEmpty() || Waves.Num() == 0)
	{
		return nullptr;
	}
	const FString PackageName = PackagePath / AssetName;
	UPackage* Package = CreatePackage(*PackageName);
	if (Package == nullptr)
	{
		return nullptr;
	}
	Package->FullyLoad();

	// Rebuilt from data on every run, like the particle systems.
	if (UObject* Existing = FindObject<UObject>(Package, *AssetName))
	{
		Existing->Rename(nullptr, GetTransientPackage(), REN_DontCreateRedirectors | REN_NonTransactional);
		Existing->MarkPendingKill();
	}

	USoundCue* Cue = NewObject<USoundCue>(Package, *AssetName,
		RF_Public | RF_Standalone | RF_Transactional);

#if WITH_EDITOR
	// Modulator draws pitch and gain per play; Random picks the sample.
	USoundNodeModulator* Mod = Cue->ConstructSoundNode<USoundNodeModulator>();
	Mod->PitchMin = PitchMin;
	Mod->PitchMax = PitchMax;
	Mod->VolumeMin = VolumeMin;
	Mod->VolumeMax = VolumeMax;

	// ChildNodes must NOT be touched directly: every node also has graph input
	// pins, and LinkGraphNodesFromSoundNodes checks that with an assert
	// (SoundCueGraph.cpp: InputPins.Num() == ChildNodes.Num()). Children are
	// added by InsertChildNode, which also creates the pin; the same call keeps
	// USoundNodeRandom's Weights array in sync.
	TArray<USoundWave*> Valid;
	for (USoundWave* W : Waves)
	{
		if (W != nullptr)
		{
			Valid.Add(W);
		}
	}
	if (Valid.Num() == 0)
	{
		return nullptr;
	}

	USoundNode* Source = nullptr;
	if (Valid.Num() == 1)
	{
		USoundNodeWavePlayer* Player = Cue->ConstructSoundNode<USoundNodeWavePlayer>();
		Player->SetSoundWave(Valid[0]);
		Source = Player;
	}
	else
	{
		USoundNodeRandom* Random = Cue->ConstructSoundNode<USoundNodeRandom>();
		while (Random->ChildNodes.Num() < Valid.Num())
		{
			Random->InsertChildNode(Random->ChildNodes.Num());
		}
		while (Random->ChildNodes.Num() > Valid.Num())
		{
			Random->RemoveChildNode(Random->ChildNodes.Num() - 1);
		}
		for (int32 i = 0; i < Valid.Num(); ++i)
		{
			USoundNodeWavePlayer* Player = Cue->ConstructSoundNode<USoundNodeWavePlayer>();
			Player->SetSoundWave(Valid[i]);
			Random->ChildNodes[i] = Player;
		}
		// Equal odds: FlatOut lists samples without weights.
		for (float& Weight : Random->Weights)
		{
			Weight = 1.f;
		}
		// Never repeat the same clip twice in a row - that is what the in-game
		// variations exist for.
		Random->bRandomizeWithoutReplacement = true;
		Source = Random;
	}

	if (Mod->ChildNodes.Num() == 0)
	{
		Mod->InsertChildNode(0);
	}
	Mod->ChildNodes[0] = Source;
	Cue->FirstNode = Mod;
	Cue->LinkGraphNodesFromSoundNodes();
#endif

	Cue->PostEditChange();
	Cue->MarkPackageDirty();
	FAssetRegistryModule::AssetCreated(Cue);

	UE_LOG(LogBRMKSound, Log, TEXT("BuildRandomCue: %s with %d waves"),
		*PackageName, Waves.Num());
	return Cue;
}

namespace
{
	void CollectWavePlayers(USoundNode* Node, TArray<USoundNodeWavePlayer*>& Out)
	{
		if (Node == nullptr)
		{
			return;
		}
		if (USoundNodeWavePlayer* Player = Cast<USoundNodeWavePlayer>(Node))
		{
			Out.Add(Player);
		}
		for (USoundNode* Child : Node->ChildNodes)
		{
			CollectWavePlayers(Child, Out);
		}
	}
}

int32 UBRMKSoundTools::CountCueWaves(USoundCue* Cue)
{
	if (Cue == nullptr)
	{
		return -1;
	}
	TArray<USoundNodeWavePlayer*> Players;
	CollectWavePlayers(Cue->FirstNode, Players);
	return Players.Num();
}

TArray<FString> UBRMKSoundTools::DescribeCue(USoundCue* Cue)
{
	TArray<FString> Out;
	if (Cue == nullptr)
	{
		return Out;
	}
	float PitchMin = 1.f, PitchMax = 1.f, VolMin = 1.f, VolMax = 1.f;
	if (USoundNodeModulator* Mod = Cast<USoundNodeModulator>(Cue->FirstNode))
	{
		PitchMin = Mod->PitchMin;
		PitchMax = Mod->PitchMax;
		VolMin = Mod->VolumeMin;
		VolMax = Mod->VolumeMax;
	}
	TArray<USoundNodeWavePlayer*> Players;
	CollectWavePlayers(Cue->FirstNode, Players);
	for (USoundNodeWavePlayer* P : Players)
	{
		USoundWave* W = P ? P->GetSoundWave() : nullptr;
		Out.Add(FString::Printf(TEXT("%s|%.2f..%.2f|%.2f..%.2f"),
			W ? *W->GetName() : TEXT("none"), PitchMin, PitchMax, VolMin, VolMax));
	}
	return Out;
}
