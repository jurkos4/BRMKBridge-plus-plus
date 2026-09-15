#include "BRMKFoliageTools.h"

#include "AssetRegistryModule.h"
#include "Components/BrushComponent.h"
#include "Components/HierarchicalInstancedStaticMeshComponent.h"
#include "Components/ModelComponent.h"
#include "Components/StaticMeshComponent.h"
#include "Editor.h"
#include "Engine/EngineTypes.h"
#include "Engine/Level.h"
#include "Engine/StaticMesh.h"
#include "Engine/World.h"
#include "FoliageInstancedStaticMeshComponent.h"
#include "FoliageType.h"
#include "FoliageType_InstancedStaticMesh.h"
#include "GameFramework/Actor.h"
#include "InstancedFoliage.h"
#include "InstancedFoliageActor.h"
#include "ProceduralFoliageComponent.h"
#include "ScopedTransaction.h"
#include "UObject/Package.h"
#include "UObject/UnrealType.h"

DEFINE_LOG_CATEGORY_STATIC(LogBRMKFoliage, Log, All);

namespace
{
	// UFoliageType carries an FBodyInstance (an Engine struct the modkit touched)
	// in the middle of its layout, so every field after it is offset-suspect.
	// Reflection reads the offsets from the running editor instead.
	FFloatInterval ReadInterval(const UObject* Object, const TCHAR* Name)
	{
		if (FStructProperty* Prop = FindFProperty<FStructProperty>(Object->GetClass(), Name))
		{
			return *Prop->ContainerPtrToValuePtr<FFloatInterval>(Object);
		}
		return FFloatInterval(-FLT_MAX, FLT_MAX);
	}

	bool ReadBool(const UObject* Object, const TCHAR* Name, bool Default)
	{
		if (FBoolProperty* Prop = FindFProperty<FBoolProperty>(Object->GetClass(), Name))
		{
			return Prop->GetPropertyValue_InContainer(Object);
		}
		return Default;
	}

	float ReadFloat(const UObject* Object, const TCHAR* Name, float Default)
	{
		if (FFloatProperty* Prop = FindFProperty<FFloatProperty>(Object->GetClass(), Name))
		{
			return Prop->GetPropertyValue_InContainer(Object);
		}
		return Default;
	}

	UWorld* ResolveWorld(UWorld* World)
	{
		if (World != nullptr)
		{
			return World;
		}
		return GEditor ? GEditor->GetEditorWorldContext().World() : nullptr;
	}

	// FoliageEdMode.cpp: IsWithinSlopeAngle.
	bool IsWithinSlopeAngle(float NormalZ, float MinAngle, float MaxAngle)
	{
		const float MaxNormalAngle = FMath::Cos(FMath::DegreesToRadians(MaxAngle));
		const float MinNormalAngle = FMath::Cos(FMath::DegreesToRadians(MinAngle));
		return !(MaxNormalAngle > (NormalZ + SMALL_NUMBER) || MinNormalAngle < (NormalZ - SMALL_NUMBER));
	}

	// The only Engine struct read by offset here. If the modkit relaid it out,
	// ImpactPoint would be garbage; refuse rather than plant trees in the void.
	int32 ReflectedOffset(const UStruct* Struct, const TCHAR* Name)
	{
		FProperty* Prop = Struct ? Struct->FindPropertyByName(Name) : nullptr;
		return Prop ? Prop->GetOffset_ForInternal() : -1;
	}

	bool HitResultLayoutOk()
	{
		// Size alone can hide a reordering; the three fields read below are
		// UPROPERTYs, so the running editor can tell us where they really are.
		static const bool bOk = [] {
			const UScriptStruct* Struct = FHitResult::StaticStruct();
			return Struct->GetStructureSize() == static_cast<int32>(sizeof(FHitResult))
				&& ReflectedOffset(Struct, TEXT("ImpactPoint")) == static_cast<int32>(STRUCT_OFFSET(FHitResult, ImpactPoint))
				&& ReflectedOffset(Struct, TEXT("ImpactNormal")) == static_cast<int32>(STRUCT_OFFSET(FHitResult, ImpactNormal))
				&& ReflectedOffset(Struct, TEXT("Component")) == static_cast<int32>(STRUCT_OFFSET(FHitResult, Component));
		}();
		if (!bOk)
		{
			UE_LOG(LogBRMKFoliage, Error, TEXT("FHitResult layout differs from stock 4.27 - tracing refused"));
		}
		return bOk;
	}

	UClass* LandscapeCollisionClass()
	{
		static UClass* Class = FindObject<UClass>(ANY_PACKAGE, TEXT("LandscapeHeightfieldCollisionComponent"));
		return Class;
	}

	// FFoliagePaintingGeometryFilter without the Landscape module and without a
	// single virtual call on the hit component (its class is UPrimitiveComponent-
	// derived, whose vtable the modkit shifted). GetOwner() is inline over a
	// member; the outer chain is CoreUObject and safe.
	FFoliageTraceFilterFunc MakeFilter(bool bLandscape, bool bStaticMesh, bool bBSP, bool bFoliage)
	{
		return [=](const UPrimitiveComponent* Component)
		{
			if (Component == nullptr)
			{
				return false;
			}
			const AActor* Owner = Component->GetTypedOuter<AActor>();
			static const FName NAME_FoliageActorInstance(TEXT("FoliageActorInstance"));
			const bool bFoliageOwned = Owner != nullptr && Owner->ActorHasTag(NAME_FoliageActorInstance);
			UClass* Landscape = LandscapeCollisionClass();
			const bool bIsFoliageComponent = Component->IsA<UFoliageInstancedStaticMeshComponent>();
			return (bLandscape && Landscape != nullptr && Component->IsA(Landscape))
				|| (bStaticMesh && Component->IsA<UStaticMeshComponent>() && !bIsFoliageComponent && !bFoliageOwned)
				|| (bBSP && (Component->IsA<UBrushComponent>() || Component->IsA<UModelComponent>()))
				|| (bFoliage && (bIsFoliageComponent || bFoliageOwned));
		};
	}

	// SpawnFoliageInstance: one AddInstances per (level, type), then a sync refresh.
	int32 CommitInstances(TMap<ULevel*, TArray<FFoliageInstance>>& PerLevel, UFoliageType* Type, bool bRefresh)
	{
		int32 Placed = 0;
		for (auto& Pair : PerLevel)
		{
			AInstancedFoliageActor* FoliageActor = AInstancedFoliageActor::GetInstancedFoliageActorForLevel(Pair.Key, true);
			if (FoliageActor == nullptr)
			{
				continue;
			}
			FFoliageInfo* Info = nullptr;
			UFoliageType* Keyed = FoliageActor->AddFoliageType(Type, &Info);
			if (Info == nullptr || Keyed == nullptr)
			{
				continue;
			}
			TArray<const FFoliageInstance*> Pointers;
			Pointers.Reserve(Pair.Value.Num());
			for (const FFoliageInstance& Instance : Pair.Value)
			{
				Pointers.Add(&Instance);
			}
			Info->AddInstances(FoliageActor, Keyed, Pointers);
			if (bRefresh)
			{
				// AddInstances suspends the automatic tree rebuild; without this the
				// overlap queries answer zero until an async build lands.
				Info->Refresh(FoliageActor, false, true);
			}
			FoliageActor->MarkPackageDirty();
			Placed += Pair.Value.Num();
		}
		return Placed;
	}
}

// ------------------------------------------------------------------ actor / types

AInstancedFoliageActor* UBRMKFoliageTools::GetFoliageActor(UWorld* World, bool bCreate)
{
	UWorld* Resolved = ResolveWorld(World);
	if (Resolved == nullptr)
	{
		return nullptr;
	}
	return AInstancedFoliageActor::GetInstancedFoliageActorForLevel(Resolved->GetCurrentLevel(), bCreate);
}

TArray<FString> UBRMKFoliageTools::ListFoliageTypes(AInstancedFoliageActor* FoliageActor)
{
	TArray<FString> Out;
	if (FoliageActor == nullptr)
	{
		return Out;
	}
	// Exported accessor; the FoliageInfos map itself sits behind an AActor
	// layout this plugin must not index into.
	TMap<UFoliageType*, FFoliageInfo*> All = FoliageActor->GetAllInstancesFoliageType();
	for (auto& Pair : All)
	{
		UObject* Source = Pair.Key ? Pair.Key->GetSource() : nullptr;
		Out.Add(FString::Printf(TEXT("%s|%s|%d|%d"),
			Pair.Key ? *Pair.Key->GetPathName() : TEXT("null"),
			Source ? *Source->GetPathName() : TEXT("none"),
			Pair.Value ? Pair.Value->Instances.Num() : 0,
			(Pair.Value && Pair.Value->IsInitialized()) ? 1 : 0));
	}
	Out.Sort();
	return Out;
}

TArray<UFoliageType*> UBRMKFoliageTools::GetFoliageTypes(AInstancedFoliageActor* FoliageActor)
{
	TArray<UFoliageType*> Out;
	if (FoliageActor == nullptr)
	{
		return Out;
	}
	TMap<UFoliageType*, FFoliageInfo*> All = FoliageActor->GetAllInstancesFoliageType();
	for (auto& Pair : All)
	{
		if (Pair.Key != nullptr)
		{
			Out.Add(Pair.Key);
		}
	}
	return Out;
}

int32 UBRMKFoliageTools::GetInstanceCount(AInstancedFoliageActor* FoliageActor, UFoliageType* Type)
{
	const FFoliageInfo* Info = (FoliageActor && Type) ? FoliageActor->FindInfo(Type) : nullptr;
	return Info ? Info->Instances.Num() : -1;
}

UFoliageType_InstancedStaticMesh* UBRMKFoliageTools::CreateFoliageTypeAsset(const FString& PackagePath,
	const FString& AssetName, UStaticMesh* Mesh)
{
	if (AssetName.IsEmpty() || Mesh == nullptr)
	{
		return nullptr;
	}
	UPackage* Package = CreatePackage(*(PackagePath / AssetName));
	if (Package == nullptr)
	{
		return nullptr;
	}
	Package->FullyLoad();

	UFoliageType_InstancedStaticMesh* Type = FindObject<UFoliageType_InstancedStaticMesh>(Package, *AssetName);
	const bool bNew = Type == nullptr;
	if (bNew)
	{
		// What UFoliageType_InstancedStaticMeshFactory does.
		Type = NewObject<UFoliageType_InstancedStaticMesh>(Package, *AssetName,
			RF_Public | RF_Standalone | RF_Transactional);
	}
	// The editor path of set_editor_property("mesh"): PreEditChange, assign,
	// PostEditChangeProperty - the last one bumps the update guid, recomputes
	// the bounds the collision check needs, and notifies loaded foliage actors.
	// SetSource is a UFoliageType virtual (UObject-derived class: slot intact),
	// so the write itself happens inside Foliage.dll.
	FProperty* MeshProperty = FindFProperty<FProperty>(UFoliageType_InstancedStaticMesh::StaticClass(), TEXT("Mesh"));
	Type->PreEditChange(MeshProperty);
	Type->SetSource(Mesh);
	FPropertyChangedEvent Event(MeshProperty);
	Type->PostEditChangeProperty(Event);
	Type->MarkPackageDirty();
	if (bNew)
	{
		FAssetRegistryModule::AssetCreated(Type);
	}
	return Type;
}

UFoliageType* UBRMKFoliageTools::AddFoliageType(AInstancedFoliageActor* FoliageActor, UFoliageType* Type)
{
	if (FoliageActor == nullptr || Type == nullptr)
	{
		return nullptr;
	}
	FFoliageInfo* Info = nullptr;
	// Idempotent; an asset type comes back as itself, a transient one as an
	// actor-owned duplicate. AddMesh() is NOT idempotent - it check()s and
	// would take the editor down on a second call.
	return FoliageActor->AddFoliageType(Type, &Info);
}

// ------------------------------------------------------------------ adding

int32 UBRMKFoliageTools::AddInstancesFromTransforms(AInstancedFoliageActor* FoliageActor, UFoliageType* Type,
	const TArray<FTransform>& Transforms, bool bRefresh)
{
	if (FoliageActor == nullptr || Type == nullptr || Transforms.Num() == 0)
	{
		return -1;
	}
	FScopedTransaction Transaction(NSLOCTEXT("BRMK", "AddFoliageInstances", "Add Foliage Instances"));
	FFoliageInfo* Info = nullptr;
	UFoliageType* Keyed = FoliageActor->AddFoliageType(Type, &Info);
	if (Info == nullptr || Keyed == nullptr)
	{
		return -1;
	}
	TArray<FFoliageInstance> Instances;
	Instances.Reserve(Transforms.Num());
	for (const FTransform& T : Transforms)
	{
		FFoliageInstance Instance;
		Instance.Location = T.GetLocation();
		Instance.Rotation = T.Rotator();
		Instance.PreAlignRotation = Instance.Rotation;
		Instance.DrawScale3D = T.GetScale3D();
		Instance.ZOffset = 0.f;
		Instance.Flags = FOLIAGE_NoRandomYaw;   // flags only steer the Reapply tool
		Instance.BaseComponent = nullptr;        // legal: becomes InvalidBaseId
		Instances.Add(Instance);
	}
	TArray<const FFoliageInstance*> Pointers;
	Pointers.Reserve(Instances.Num());
	for (const FFoliageInstance& Instance : Instances)
	{
		Pointers.Add(&Instance);
	}
	// Modify(), lazy HISM creation and registration, hashes - all inside Foliage.dll.
	Info->AddInstances(FoliageActor, Keyed, Pointers);
	if (bRefresh)
	{
		Info->Refresh(FoliageActor, false, true);
	}
	FoliageActor->MarkPackageDirty();
	return Instances.Num();
}

int32 UBRMKFoliageTools::AddInstancesByTrace(UWorld* InWorld, UFoliageType* Type, const TArray<FVector>& Points,
	float TraceUp, float TraceDown, bool bAllowLandscape, bool bAllowStaticMesh, bool bAllowBSP,
	bool bAllowFoliage, bool bCheckRadius, int32 Seed, bool bRefresh)
{
	UWorld* World = ResolveWorld(InWorld);
	if (World == nullptr || Type == nullptr || Points.Num() == 0 || !HitResultLayoutOk())
	{
		return -1;
	}
	if (Seed != 0)
	{
		// GetRandomScale and PlaceInstance draw from the global generator.
		FMath::RandInit(Seed);
		FMath::SRandInit(Seed);
	}
	const FFloatInterval Height = ReadInterval(Type, TEXT("Height"));
	const FFloatInterval Slope = ReadInterval(Type, TEXT("GroundSlopeAngle"));
	const float Radius = bCheckRadius ? ReadFloat(Type, TEXT("Radius"), 0.f) : 0.f;
	const FFoliageTraceFilterFunc Filter = MakeFilter(bAllowLandscape, bAllowStaticMesh, bAllowBSP, bAllowFoliage);
	static const FName NAME_AddFoliageInstances(TEXT("AddFoliageInstances"));

	FScopedTransaction Transaction(NSLOCTEXT("BRMK", "PaintFoliage", "Paint Foliage"));

	// CheckLocationForPotentialInstance: radius against what is already there
	// and against this batch.
	FFoliageInstanceHash LocalHash(7);
	TArray<FVector> LocalLocations;
	TMap<ULevel*, TArray<FFoliageInstance>> PerLevel;
	int32 NoHit = 0;
	int32 Rejected = 0;

	for (const FVector& Point : Points)
	{
		FDesiredFoliageInstance Desired(FVector(Point.X, Point.Y, Point.Z + TraceUp),
			FVector(Point.X, Point.Y, Point.Z - TraceDown), 0.f);
		Desired.FoliageType = Type;
		Desired.PlacementMode = EFoliagePlacementMode::Manual;
		Desired.ProceduralVolumeBodyInstance = nullptr;   // the constructor leaves it uninitialised

		FHitResult Hit;
		if (!AInstancedFoliageActor::FoliageTrace(World, Hit, Desired, NAME_AddFoliageInstances, true, Filter))
		{
			++NoHit;
			continue;
		}
		UPrimitiveComponent* Base = Hit.GetComponent();
		if (Base == nullptr)
		{
			++NoHit;
			continue;
		}
		if (!Height.Contains(Hit.ImpactPoint.Z) || !IsWithinSlopeAngle(Hit.ImpactNormal.Z, Slope.Min, Slope.Max))
		{
			++Rejected;
			continue;
		}
		if (Radius > 0.f)
		{
			bool bBlocked = false;
			for (ULevel* Level : World->GetLevels())
			{
				AInstancedFoliageActor* Existing = AInstancedFoliageActor::GetInstancedFoliageActorForLevel(Level, false);
				FFoliageInfo* Info = Existing ? Existing->FindInfo(Type) : nullptr;
				if (Info != nullptr && Info->IsInitialized()
					&& Info->CheckForOverlappingSphere(FSphere(Hit.ImpactPoint, Radius)))
				{
					bBlocked = true;
					break;
				}
			}
			if (!bBlocked)
			{
				for (int32 Index : LocalHash.GetInstancesOverlappingBox(FBox::BuildAABB(Hit.ImpactPoint, FVector(Radius))))
				{
					if ((LocalLocations[Index] - Hit.ImpactPoint).SizeSquared() < Radius * Radius)
					{
						bBlocked = true;
						break;
					}
				}
			}
			if (bBlocked)
			{
				++Rejected;
				continue;
			}
			LocalHash.InsertInstance(Hit.ImpactPoint, LocalLocations.Add(Hit.ImpactPoint));
		}
		// Vertex-colour masks and landscape layer weights are not replicated;
		// types relying on them place unfiltered.
		FPotentialInstance Potential(Hit.ImpactPoint, Hit.ImpactNormal, Base, 1.f, Desired);
		FFoliageInstance Instance;
		if (!Potential.PlaceInstance(World, Type, Instance))
		{
			++Rejected;
			continue;
		}
		Instance.ProceduralGuid = Desired.ProceduralGuid;   // invalid = hand placed
		// PlaceInstance may swap a UModelComponent hit for the brush component;
		// the editor stores the potential instance's component AFTER placing.
		UPrimitiveComponent* BaseAfter = Potential.HitComponent ? Potential.HitComponent : Base;
		Instance.BaseComponent = BaseAfter;
		PerLevel.FindOrAdd(BaseAfter->GetComponentLevel()).Add(MoveTemp(Instance));
	}

	const int32 Placed = CommitInstances(PerLevel, Type, bRefresh);
	UE_LOG(LogBRMKFoliage, Log, TEXT("AddInstancesByTrace: %d placed, %d without surface, %d rejected by type rules"),
		Placed, NoHit, Rejected);
	return Placed;
}

int32 UBRMKFoliageTools::AddInstancesFromActors(AInstancedFoliageActor* FoliageActor, UFoliageType* Type,
	const TArray<AActor*>& Actors, bool bUseMeshComponent, bool bDestroyActors, bool bRefresh)
{
	if (FoliageActor == nullptr || Type == nullptr || Actors.Num() == 0)
	{
		return -1;
	}
	TArray<FTransform> Transforms;
	TArray<AActor*> Converted;
	for (AActor* Actor : Actors)
	{
		if (Actor == nullptr || Actor->IsPendingKill())
		{
			continue;
		}
		FTransform Transform;
		bool bHave = false;
		if (bUseMeshComponent)
		{
			for (UActorComponent* Component : Actor->K2_GetComponentsByClass(UStaticMeshComponent::StaticClass()))
			{
				if (USceneComponent* Scene = Cast<USceneComponent>(Component))
				{
					Transform = Scene->K2_GetComponentToWorld();
					bHave = true;
					break;
				}
			}
		}
		if (!bHave)
		{
			// K2_GetActorLocation is FORCEINLINE over RootComponent; read the root
			// through reflection and take its exported world transform instead.
			static FObjectProperty* RootProp = FindFProperty<FObjectProperty>(AActor::StaticClass(), TEXT("RootComponent"));
			USceneComponent* Root = RootProp ? Cast<USceneComponent>(RootProp->GetObjectPropertyValue_InContainer(Actor)) : nullptr;
			if (Root == nullptr)
			{
				continue;
			}
			Transform = Root->K2_GetComponentToWorld();
		}
		Transforms.Add(Transform);
		Converted.Add(Actor);
	}
	const int32 Added = AddInstancesFromTransforms(FoliageActor, Type, Transforms, bRefresh);
	if (Added > 0 && bDestroyActors && !IsRunningCommandlet())
	{
		UWorld* World = ResolveWorld(nullptr);
		if (World != nullptr)
		{
			FScopedTransaction Transaction(NSLOCTEXT("BRMK", "DestroyConverted", "Delete Converted Actors"));
			for (AActor* Actor : Converted)
			{
				World->EditorDestroyActor(Actor, true);
			}
		}
	}
	return Added;
}

// ------------------------------------------------------------------ reading / removing

TArray<FTransform> UBRMKFoliageTools::GetInstanceTransforms(AInstancedFoliageActor* FoliageActor,
	UFoliageType* Type, const FBox& Box, bool bUseBox)
{
	TArray<FTransform> Out;
	FFoliageInfo* Info = (FoliageActor && Type) ? FoliageActor->FindInfo(Type) : nullptr;
	if (Info == nullptr)
	{
		return Out;
	}
	if (bUseBox)
	{
		// The hash answers by XY cell; the Z test is ours.
		for (int32 Index : Info->GetInstancesOverlappingBox(Box))
		{
			if (Info->Instances.IsValidIndex(Index) && Box.IsInside(Info->Instances[Index].Location))
			{
				Out.Add(Info->Instances[Index].GetInstanceWorldTransform());
			}
		}
	}
	else
	{
		Out.Reserve(Info->Instances.Num());
		for (const FFoliageInstance& Instance : Info->Instances)
		{
			Out.Add(Instance.GetInstanceWorldTransform());
		}
	}
	return Out;
}

int32 UBRMKFoliageTools::RemoveInstancesInBox(AInstancedFoliageActor* FoliageActor, UFoliageType* Type, const FBox& Box)
{
	FFoliageInfo* Info = (FoliageActor && Type) ? FoliageActor->FindInfo(Type) : nullptr;
	if (Info == nullptr || !Info->IsInitialized())
	{
		// RemoveInstances check()s IsInitialized: a type with no component yet
		// would take the editor down instead of returning zero.
		return -1;
	}
	TArray<int32> Indices;
	for (int32 Index : Info->GetInstancesOverlappingBox(Box))
	{
		if (Info->Instances.IsValidIndex(Index) && Box.IsInside(Info->Instances[Index].Location))
		{
			Indices.Add(Index);
		}
	}
	if (Indices.Num() > 0)
	{
		FScopedTransaction Transaction(NSLOCTEXT("BRMK", "RemoveFoliageInstances", "Remove Foliage Instances"));
		Info->RemoveInstances(FoliageActor, Indices, true);
		FoliageActor->MarkPackageDirty();
	}
	return Indices.Num();
}

int32 UBRMKFoliageTools::RemoveAllInstances(AInstancedFoliageActor* FoliageActor, UFoliageType* Type, bool bRemoveType)
{
	if (FoliageActor == nullptr || Type == nullptr)
	{
		return -1;
	}
	FFoliageInfo* Info = FoliageActor->FindInfo(Type);
	if (Info == nullptr)
	{
		return 0;
	}
	const int32 Count = Info->Instances.Num();
	FScopedTransaction Transaction(NSLOCTEXT("BRMK", "RemoveAllFoliage", "Remove Foliage Type"));
	if (bRemoveType)
	{
		UFoliageType* TypePointer = Type;
		FoliageActor->RemoveFoliageType(&TypePointer, 1);
	}
	else if (Count > 0 && Info->IsInitialized())
	{
		TArray<int32> Indices;
		Indices.Reserve(Count);
		for (int32 i = 0; i < Count; ++i)
		{
			Indices.Add(i);
		}
		Info->RemoveInstances(FoliageActor, Indices, true);
	}
	FoliageActor->MarkPackageDirty();
	return Count;
}

// ------------------------------------------------------------------ procedural

int32 UBRMKFoliageTools::RunProceduralFoliage(UProceduralFoliageComponent* Component, bool bRemoveExisting)
{
	if (Component == nullptr || !HitResultLayoutOk())
	{
		return -1;
	}
	// UActorComponent::GetWorld() is 'final' and inline over WorldPrivate; through
	// a UObject pointer the call dispatches into Engine.dll with its own offsets.
	UWorld* World = static_cast<const UObject*>(Component)->GetWorld();
	if (World == nullptr)
	{
		return -1;
	}
	// ProceduralFoliageComponentDetails::OnResimulateClicked, minus the UI.
	TArray<FDesiredFoliageInstance> Desired;
	if (!Component->GenerateProceduralContent(Desired))
	{
		return -1;
	}
	if (Desired.Num() == 0)
	{
		return 0;
	}
	FScopedTransaction Transaction(NSLOCTEXT("BRMK", "ProceduralFoliage", "Resimulate Procedural Foliage"));
	if (bRemoveExisting)
	{
		Component->RemoveProceduralContent(false);
	}
	// bAllow* live on a UActorComponent subclass: reflection, not offsets.
	const FFoliageTraceFilterFunc Filter = MakeFilter(
		ReadBool(Component, TEXT("bAllowLandscape"), true), ReadBool(Component, TEXT("bAllowStaticMesh"), true),
		ReadBool(Component, TEXT("bAllowBSP"), true), ReadBool(Component, TEXT("bAllowFoliage"), false));
	static const FName NAME_AddFoliageInstances(TEXT("AddFoliageInstances"));

	TMap<UFoliageType*, TMap<ULevel*, TArray<FFoliageInstance>>> Batches;
	for (const FDesiredFoliageInstance& Instance : Desired)
	{
		UFoliageType* Type = const_cast<UFoliageType*>(Instance.FoliageType);
		if (Type == nullptr)
		{
			continue;
		}
		FHitResult Hit;
		if (!AInstancedFoliageActor::FoliageTrace(World, Hit, Instance, NAME_AddFoliageInstances, true, Filter))
		{
			continue;
		}
		UPrimitiveComponent* Base = Hit.GetComponent();
		if (Base == nullptr)
		{
			continue;
		}
		const FFloatInterval Height = ReadInterval(Type, TEXT("Height"));
		const FFloatInterval Slope = ReadInterval(Type, TEXT("GroundSlopeAngle"));
		if (!Height.Contains(Hit.ImpactPoint.Z) || !IsWithinSlopeAngle(Hit.ImpactNormal.Z, Slope.Min, Slope.Max))
		{
			continue;
		}
		FPotentialInstance Potential(Hit.ImpactPoint, Hit.ImpactNormal, Base, 1.f, Instance);
		FFoliageInstance Placed;
		if (!Potential.PlaceInstance(World, Type, Placed))
		{
			continue;
		}
		Placed.ProceduralGuid = Instance.ProceduralGuid;
		UPrimitiveComponent* BaseAfter = Potential.HitComponent ? Potential.HitComponent : Base;
		Placed.BaseComponent = BaseAfter;
		Batches.FindOrAdd(Type).FindOrAdd(BaseAfter->GetComponentLevel()).Add(MoveTemp(Placed));
	}
	int32 Total = 0;
	for (auto& ByType : Batches)
	{
		Total += CommitInstances(ByType.Value, ByType.Key, true);
	}
	return Total;
}

int32 UBRMKFoliageTools::RefreshFoliage(AInstancedFoliageActor* FoliageActor, UFoliageType* Type)
{
	if (FoliageActor == nullptr)
	{
		return -1;
	}
	int32 Refreshed = 0;
	TMap<UFoliageType*, FFoliageInfo*> All = FoliageActor->GetAllInstancesFoliageType();
	for (auto& Pair : All)
	{
		if ((Type == nullptr || Pair.Key == Type) && Pair.Value != nullptr && Pair.Value->IsInitialized())
		{
			Pair.Value->Refresh(FoliageActor, false, true);
			++Refreshed;
		}
	}
	FoliageActor->MarkPackageDirty();
	return Refreshed;
}
