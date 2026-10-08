#include "BRMKDiagTools.h"

#include "Components/HierarchicalInstancedStaticMeshComponent.h"
#include "Components/InstancedStaticMeshComponent.h"
#include "Components/SplineComponent.h"
#include "Components/SplineMeshComponent.h"
#include "Components/StaticMeshComponent.h"
#include "Engine/Blueprint.h"
#include "Engine/EngineTypes.h"
#include "Engine/Engine.h"
#include "PhysicsEngine/BodyInstance.h"
#include "Engine/Level.h"
#include "Engine/StaticMesh.h"
#include "Engine/StaticMeshActor.h"
#include "Engine/Texture2D.h"
#include "Engine/World.h"
#include "FoliageType.h"
#include "FoliageType_InstancedStaticMesh.h"
#include "GameFramework/Actor.h"
#include "InstancedFoliageActor.h"
#include "Kismet/BlueprintFunctionLibrary.h"
#include "Landscape.h"
#include "LandscapeProxy.h"
#include "LandscapeSplineControlPoint.h"
#include "LandscapeSplineSegment.h"
#include "LandscapeSplinesComponent.h"
#include "Materials/Material.h"
#include "Materials/MaterialInstanceConstant.h"
#include "Particles/ParticleSystem.h"
#include "ProceduralFoliageComponent.h"
#include "Sound/SoundCue.h"
#include "UObject/UObjectIterator.h"
#include "UObject/UnrealType.h"

#define BRMK_BRIDGE_VERSION TEXT("1.2.5")

namespace
{
	FString ProbeStruct(const TCHAR* Name, UScriptStruct* Struct, size_t Compiled, int32& OutMismatches)
	{
		const int32 Runtime = Struct ? Struct->GetStructureSize() : -1;
		const bool bSame = Runtime == static_cast<int32>(Compiled);
		if (!bSame)
		{
			++OutMismatches;
		}
		return FString::Printf(TEXT("%s|%d|%d|%s"), Name, static_cast<int32>(Compiled), Runtime,
			bSame ? TEXT("OK") : TEXT("MISMATCH"));
	}

	template <typename T>
	FString Probe(const TCHAR* Name, int32& OutMismatches)
	{
		const int32 Compiled = static_cast<int32>(sizeof(T));
		// GetStructureSize is inline over UStruct members. UStruct lives in
		// CoreUObject, whose only differences from stock are in
		// FPropertyLocalizationDataGatherer - so this read is safe.
		const int32 Runtime = T::StaticClass()->GetStructureSize();
		const bool bSame = Compiled == Runtime;
		if (!bSame)
		{
			++OutMismatches;
		}
		return FString::Printf(TEXT("%s|%d|%d|%s"), Name, Compiled, Runtime,
			bSame ? TEXT("OK") : TEXT("MISMATCH"));
	}
}

TArray<FString> UBRMKDiagTools::CheckClassLayouts()
{
	TArray<FString> Out;
	int32 Mismatches = 0;
	// Core object model first, then the classes the other libraries touch.
	Out.Add(Probe<UObject>(TEXT("UObject"), Mismatches));
	Out.Add(Probe<AActor>(TEXT("AActor"), Mismatches));
	Out.Add(Probe<AStaticMeshActor>(TEXT("AStaticMeshActor"), Mismatches));
	Out.Add(Probe<UActorComponent>(TEXT("UActorComponent"), Mismatches));
	Out.Add(Probe<USceneComponent>(TEXT("USceneComponent"), Mismatches));
	Out.Add(Probe<UPrimitiveComponent>(TEXT("UPrimitiveComponent"), Mismatches));
	Out.Add(Probe<UMeshComponent>(TEXT("UMeshComponent"), Mismatches));
	Out.Add(Probe<UStaticMeshComponent>(TEXT("UStaticMeshComponent"), Mismatches));
	Out.Add(Probe<UInstancedStaticMeshComponent>(TEXT("UInstancedStaticMeshComponent"), Mismatches));
	Out.Add(Probe<UHierarchicalInstancedStaticMeshComponent>(TEXT("UHierarchicalInstancedStaticMeshComponent"), Mismatches));
	Out.Add(Probe<USplineComponent>(TEXT("USplineComponent"), Mismatches));
	Out.Add(Probe<USplineMeshComponent>(TEXT("USplineMeshComponent"), Mismatches));
	Out.Add(Probe<AInstancedFoliageActor>(TEXT("AInstancedFoliageActor"), Mismatches));
	Out.Add(Probe<UFoliageType>(TEXT("UFoliageType"), Mismatches));
	Out.Add(Probe<UFoliageType_InstancedStaticMesh>(TEXT("UFoliageType_InstancedStaticMesh"), Mismatches));
	Out.Add(Probe<UProceduralFoliageComponent>(TEXT("UProceduralFoliageComponent"), Mismatches));
	Out.Add(Probe<ULandscapeSplinesComponent>(TEXT("ULandscapeSplinesComponent"), Mismatches));
	Out.Add(Probe<ULandscapeSplineControlPoint>(TEXT("ULandscapeSplineControlPoint"), Mismatches));
	Out.Add(Probe<ULandscapeSplineSegment>(TEXT("ULandscapeSplineSegment"), Mismatches));
	Out.Add(Probe<ALandscapeProxy>(TEXT("ALandscapeProxy"), Mismatches));
	Out.Add(Probe<ALandscape>(TEXT("ALandscape"), Mismatches));
	Out.Add(Probe<UStaticMesh>(TEXT("UStaticMesh"), Mismatches));
	Out.Add(Probe<UMaterial>(TEXT("UMaterial"), Mismatches));
	Out.Add(Probe<UMaterialInstanceConstant>(TEXT("UMaterialInstanceConstant"), Mismatches));
	Out.Add(Probe<UBlueprint>(TEXT("UBlueprint"), Mismatches));
	Out.Add(Probe<UWorld>(TEXT("UWorld"), Mismatches));
	Out.Add(Probe<ULevel>(TEXT("ULevel"), Mismatches));
	Out.Add(Probe<UParticleSystem>(TEXT("UParticleSystem"), Mismatches));
	Out.Add(Probe<USoundCue>(TEXT("USoundCue"), Mismatches));
	Out.Add(Probe<UTexture2D>(TEXT("UTexture2D"), Mismatches));
	// Structs read by offset from the plugin: FHitResult (foliage tracing reads
	// ImpactPoint / ImpactNormal / Component), FBodyInstance (sits inside
	// UFoliageType and every primitive component).
	Out.Add(ProbeStruct(TEXT("FHitResult"), FHitResult::StaticStruct(), sizeof(FHitResult), Mismatches));
	Out.Add(ProbeStruct(TEXT("FBodyInstance"), FBodyInstance::StaticStruct(), sizeof(FBodyInstance), Mismatches));
	Out.Add(ProbeStruct(TEXT("FTransform"), TBaseStructure<FTransform>::Get(), sizeof(FTransform), Mismatches));
	Out.Add(ProbeStruct(TEXT("FWorldContext"), FWorldContext::StaticStruct(), sizeof(FWorldContext), Mismatches));
	Out.Add(FString::Printf(TEXT("MISMATCHES|%d"), Mismatches));
	return Out;
}

int32 UBRMKDiagTools::CountLayoutMismatches()
{
	int32 Mismatches = 0;
	for (const FString& Line : CheckClassLayouts())
	{
		if (Line.EndsWith(TEXT("|MISMATCH")))
		{
			++Mismatches;
		}
	}
	return Mismatches;
}

int32 UBRMKDiagTools::GetPropertyOffset(UClass* Class, FName PropertyName)
{
	if (Class == nullptr || PropertyName.IsNone())
	{
		return -1;
	}
	FProperty* Property = Class->FindPropertyByName(PropertyName);
	return Property != nullptr ? Property->GetOffset_ForInternal() : -1;
}

FString UBRMKDiagTools::GetBridgeVersion()
{
	return FString::Printf(TEXT("BRMKBridge %s built %s %s"),
		BRMK_BRIDGE_VERSION, TEXT(__DATE__), TEXT(__TIME__));
}

TArray<FString> UBRMKDiagTools::ListBridgeLibraries()
{
	TArray<FString> Out;
	for (TObjectIterator<UClass> It; It; ++It)
	{
		UClass* Class = *It;
		if (Class == nullptr || !Class->IsChildOf(UBlueprintFunctionLibrary::StaticClass()))
		{
			continue;
		}
		if (!Class->GetName().StartsWith(TEXT("BRMK")))
		{
			continue;
		}
		int32 Functions = 0;
		for (TFieldIterator<UFunction> FuncIt(Class, EFieldIteratorFlags::ExcludeSuper); FuncIt; ++FuncIt)
		{
			++Functions;
		}
		Out.Add(FString::Printf(TEXT("%s|%d"), *Class->GetName(), Functions));
	}
	Out.Sort();
	return Out;
}

bool UBRMKDiagTools::GetPropertyText(UObject* Object, FName PropertyName, FString& OutText)
{
	OutText.Reset();
	if (Object == nullptr)
	{
		return false;
	}
	FProperty* Prop = FindFProperty<FProperty>(Object->GetClass(), PropertyName);
	if (Prop == nullptr)
	{
		return false;
	}
	Prop->ExportTextItem(OutText, Prop->ContainerPtrToValuePtr<void>(Object), nullptr, Object, PPF_None);
	return true;
}

bool UBRMKDiagTools::SetPropertyText(UObject* Object, FName PropertyName, const FString& Text)
{
	if (Object == nullptr)
	{
		return false;
	}
	FProperty* Prop = FindFProperty<FProperty>(Object->GetClass(), PropertyName);
	if (Prop == nullptr)
	{
		return false;
	}
	Object->PreEditChange(Prop);
	const TCHAR* Result = Prop->ImportText(*Text, Prop->ContainerPtrToValuePtr<void>(Object), PPF_None, Object);
	FPropertyChangedEvent Event(Prop, EPropertyChangeType::ValueSet);
	Object->PostEditChangeProperty(Event);
	return Result != nullptr;
}

