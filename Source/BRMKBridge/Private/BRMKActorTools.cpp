#include "BRMKActorTools.h"

#include "Components/SceneComponent.h"
#include "Components/SplineComponent.h"
#include "Components/SplineMeshComponent.h"
#include "Components/StaticMeshComponent.h"
#include "Editor.h"
#include "Engine/Level.h"
#include "Engine/StaticMesh.h"
#include "Engine/World.h"
#include "GameFramework/Actor.h"
#include "Kismet2/ComponentEditorUtils.h"
#include "LevelUtils.h"
#include "Materials/MaterialInterface.h"
#include "Math/RandomStream.h"
#include "ScopedTransaction.h"
#include "UObject/UObjectGlobals.h"
#include "UObject/UnrealType.h"

DEFINE_LOG_CATEGORY_STATIC(LogBRMKActor, Log, All);

// ------------------------------------------------------------- reflection
//
// Every one of these is a FORCEINLINE accessor in the stock headers, i.e. a
// member read at a compile-time offset into a class the modkit may have
// relaid out. The property system reads the offset from the running editor.

namespace
{
	USceneComponent* RootOf(const AActor* Actor)
	{
		static FObjectProperty* Prop = FindFProperty<FObjectProperty>(AActor::StaticClass(), TEXT("RootComponent"));
		return (Actor && Prop) ? Cast<USceneComponent>(Prop->GetObjectPropertyValue_InContainer(Actor)) : nullptr;
	}

	USceneComponent* AttachParentOf(const USceneComponent* Component)
	{
		static FObjectProperty* Prop = FindFProperty<FObjectProperty>(USceneComponent::StaticClass(), TEXT("AttachParent"));
		return (Component && Prop) ? Cast<USceneComponent>(Prop->GetObjectPropertyValue_InContainer(Component)) : nullptr;
	}

	EComponentMobility::Type MobilityOf(const USceneComponent* Component)
	{
		static FByteProperty* Prop = FindFProperty<FByteProperty>(USceneComponent::StaticClass(), TEXT("Mobility"));
		return (Component && Prop)
			? static_cast<EComponentMobility::Type>(Prop->GetPropertyValue_InContainer(Component))
			: EComponentMobility::Movable;
	}

	FString CreationMethodOf(const UActorComponent* Component)
	{
		static FEnumProperty* Prop = FindFProperty<FEnumProperty>(UActorComponent::StaticClass(), TEXT("CreationMethod"));
		if (Component == nullptr || Prop == nullptr)
		{
			return TEXT("?");
		}
		const int64 Value = Prop->GetUnderlyingProperty()->GetSignedIntPropertyValue(
			Prop->ContainerPtrToValuePtr<void>(Component));
		return Prop->GetEnum()->GetNameStringByValue(Value);
	}

	TArray<FName>* TagsOf(UActorComponent* Component)
	{
		static FArrayProperty* Prop = FindFProperty<FArrayProperty>(UActorComponent::StaticClass(), TEXT("ComponentTags"));
		return (Component && Prop) ? Prop->ContainerPtrToValuePtr<TArray<FName>>(Component) : nullptr;
	}

	// GetOwner() is FORCEINLINE over OwnerPrivate; the outer chain is CoreUObject.
	AActor* OwnerOf(const UActorComponent* Component)
	{
		return Component ? Component->GetTypedOuter<AActor>() : nullptr;
	}

	// NewObject with a taken name silently renames the existing sub-object (into
	// TRASH_ land) - the same failure that ate BP_BreakableProp components.
	FName UniqueComponentName(AActor* Owner, UClass* Class, FName Wanted)
	{
		if (Wanted.IsNone())
		{
			return FName(*FComponentEditorUtils::GenerateValidVariableName(Class, Owner));
		}
		if (FComponentEditorUtils::IsComponentNameAvailable(Wanted.ToString(), Owner, nullptr))
		{
			return Wanted;
		}
		return MakeUniqueObjectName(Owner, Class, Wanted);
	}

	UWorld* EditorWorld()
	{
		return GEditor ? GEditor->GetEditorWorldContext().World() : nullptr;
	}
}

// ------------------------------------------------------------- components

UActorComponent* UBRMKActorTools::AddInstanceComponent(AActor* Actor, UClass* ComponentClass, FName Name,
	USceneComponent* AttachTo, const FTransform& RelativeTransform, bool bInheritMobility,
	TEnumAsByte<EComponentMobility::Type> Mobility, bool bRerunConstructionScripts)
{
	if (Actor == nullptr || ComponentClass == nullptr
		|| !ComponentClass->IsChildOf(UActorComponent::StaticClass())
		|| ComponentClass->HasAnyClassFlags(CLASS_Abstract))
	{
		return nullptr;
	}
	if (AttachTo != nullptr && OwnerOf(AttachTo) != Actor)
	{
		UE_LOG(LogBRMKActor, Warning, TEXT("AddInstanceComponent: %s does not belong to %s"),
			*AttachTo->GetName(), *Actor->GetName());
		return nullptr;
	}

	// SSCSEditor::AddNewComponent, actor-instance branch. FScopedTransaction is
	// a no-op when there is no transaction buffer (commandlet).
	FScopedTransaction Transaction(NSLOCTEXT("BRMK", "AddInstanceComponent", "Add Component"));
	Actor->Modify();

	const FName NewName = UniqueComponentName(Actor, ComponentClass, Name);
	UActorComponent* NewComponent = NewObject<UActorComponent>(Actor, ComponentClass, NewName, RF_Transactional);
	if (NewComponent == nullptr)
	{
		return nullptr;
	}
	NewComponent->Modify();

	if (USceneComponent* NewScene = Cast<USceneComponent>(NewComponent))
	{
		USceneComponent* Root = RootOf(Actor);
		USceneComponent* Parent = AttachTo != nullptr ? AttachTo : Root;
		if (Parent == nullptr)
		{
			// No root yet: this component becomes it.
			NewScene->USceneComponent::SetMobility(bInheritMobility ? EComponentMobility::Static : Mobility.GetValue());
			NewScene->SetWorldTransform(RelativeTransform);
			Actor->SetRootComponent(NewScene);
		}
		else
		{
			// AttachToComponent refuses a Static child under a non-Static parent
			// and logs instead of failing loudly - the same rule the SCS editor
			// applies before attaching.
			const EComponentMobility::Type ParentMobility = MobilityOf(Parent);
			EComponentMobility::Type Want = bInheritMobility ? ParentMobility : Mobility.GetValue();
			if (ParentMobility == EComponentMobility::Movable)
			{
				Want = EComponentMobility::Movable;
			}
			else if (ParentMobility == EComponentMobility::Stationary && Want == EComponentMobility::Static)
			{
				Want = EComponentMobility::Stationary;
			}
			NewScene->USceneComponent::SetMobility(Want);
			NewScene->SetRelativeTransform(RelativeTransform);
			if (!NewScene->AttachToComponent(Parent, FAttachmentTransformRules::KeepRelativeTransform))
			{
				UE_LOG(LogBRMKActor, Warning, TEXT("AddInstanceComponent: attach of %s to %s refused"),
					*NewName.ToString(), *Parent->GetName());
			}
		}
	}

	// CreationMethod=Instance + InstanceComponents: what makes it saved, shown
	// and undoable. A component without this is exactly the one that vanished.
	Actor->AddInstanceComponent(NewComponent);
	NewComponent->OnComponentCreated();
	NewComponent->RegisterComponent();

	if (bRerunConstructionScripts)
	{
		// Qualified: AActor's own virtuals sit in shifted slots in the modkit.
		Actor->AActor::RerunConstructionScripts();
	}
	Actor->MarkPackageDirty();
	return NewComponent->IsPendingKill() ? nullptr : NewComponent;
}

bool UBRMKActorTools::RemoveComponentByName(AActor* Actor, FName Name)
{
	UActorComponent* Found = FindComponentByName(Actor, Name);
	if (Found == nullptr)
	{
		return false;
	}
	TArray<UActorComponent*> ToDelete;
	ToDelete.Add(Found);
	if (!FComponentEditorUtils::CanDeleteComponents(ToDelete))
	{
		UE_LOG(LogBRMKActor, Warning,
			TEXT("RemoveComponentByName: %s is not an instance component (or is the root) - refused, like the editor"),
			*Name.ToString());
		return false;
	}
	FScopedTransaction Transaction(NSLOCTEXT("BRMK", "RemoveComponent", "Delete Component"));
	Actor->Modify();
	UActorComponent* NewSelection = nullptr;
	const int32 Removed = FComponentEditorUtils::DeleteComponents(ToDelete, NewSelection);
	Actor->MarkPackageDirty();
	return Removed > 0;
}

UActorComponent* UBRMKActorTools::FindComponentByName(AActor* Actor, FName Name)
{
	if (Actor == nullptr || Name.IsNone())
	{
		return nullptr;
	}
	for (UActorComponent* Component : Actor->K2_GetComponentsByClass(UActorComponent::StaticClass()))
	{
		if (Component != nullptr && Component->GetFName() == Name)
		{
			return Component;
		}
	}
	return nullptr;
}

int32 UBRMKActorTools::ListComponents(AActor* Actor, TArray<UActorComponent*>& OutComponents,
	TArray<FString>& OutInfo, TArray<FTransform>& OutWorld)
{
	OutComponents.Reset();
	OutInfo.Reset();
	OutWorld.Reset();
	if (Actor == nullptr)
	{
		return 0;
	}
	for (UActorComponent* Component : Actor->K2_GetComponentsByClass(UActorComponent::StaticClass()))
	{
		if (Component == nullptr)
		{
			continue;
		}
		USceneComponent* Scene = Cast<USceneComponent>(Component);
		USceneComponent* Parent = Scene ? AttachParentOf(Scene) : nullptr;
		OutComponents.Add(Component);
		OutInfo.Add(FString::Printf(TEXT("%s|%s|%s|%s"), *Component->GetName(),
			*Component->GetClass()->GetName(), *CreationMethodOf(Component),
			Parent ? *Parent->GetName() : TEXT("")));
		// K2_GetComponentToWorld is out-of-line and exported; GetComponentTransform is not.
		OutWorld.Add(Scene ? Scene->K2_GetComponentToWorld() : FTransform::Identity);
	}
	return OutComponents.Num();
}

// ------------------------------------------------------------- actors

AActor* UBRMKActorTools::SpawnEmptyActor(const FTransform& Transform, const FString& Label,
	bool bStaticRoot, ULevel* Level)
{
	UWorld* World = EditorWorld();
	if (World == nullptr)
	{
		return nullptr;
	}
	ULevel* TargetLevel = Level != nullptr ? Level : World->GetCurrentLevel();
	if (TargetLevel == nullptr || FLevelUtils::IsLevelLocked(TargetLevel))
	{
		return nullptr;
	}

	FScopedTransaction Transaction(NSLOCTEXT("BRMK", "SpawnEmptyActor", "Add Actor"));

	// UEditorEngine::AddActor minus selection and layers (which dereference
	// editor subsystems that do not exist in a commandlet); SpawnActor itself
	// already broadcasts LevelActorAdded, which is what the outliner and the
	// layers subsystem listen to.
	FActorSpawnParameters Params;
	Params.OverrideLevel = TargetLevel;
	Params.SpawnCollisionHandlingOverride = ESpawnActorCollisionHandlingMethod::AlwaysSpawn;
	Params.bCreateActorPackage = true;
	Params.ObjectFlags = RF_Transactional;
	AActor* Actor = World->SpawnActor(AActor::StaticClass(), &Transform, Params);
	if (Actor == nullptr)
	{
		return nullptr;
	}

	// UActorFactoryEmptyActor: the root is an INSTANCE component named DefaultSceneRoot.
	USceneComponent* Root = NewObject<USceneComponent>(Actor,
		USceneComponent::GetDefaultSceneRootVariableName(), RF_Transactional);
	Root->USceneComponent::SetMobility(bStaticRoot ? EComponentMobility::Static : EComponentMobility::Movable);
	Root->SetWorldTransform(Transform);   // an actor without a root ignored the spawn transform
	Actor->SetRootComponent(Root);
	Actor->AddInstanceComponent(Root);
	Root->RegisterComponent();

	if (!Label.IsEmpty())
	{
		Actor->SetActorLabel(Label, true);
	}
	Actor->AActor::PostEditMove(true);
	Actor->MarkPackageDirty();
	ULevel::LevelDirtiedEvent.Broadcast();

	if (!IsRunningCommandlet() && GEditor != nullptr)
	{
		GEditor->SelectNone(false, true);
		GEditor->SelectActor(Actor, true, true);
		GEditor->NoteSelectionChange();
	}
	return Actor;
}

int32 UBRMKActorTools::DestroyActors(const TArray<AActor*>& Actors)
{
	UWorld* World = EditorWorld();
	if (World == nullptr || IsRunningCommandlet())
	{
		// EditorDestroyActor goes through the layers subsystem, which the
		// commandlet lacks - the crash the memory notes describe.
		return -1;
	}
	FScopedTransaction Transaction(NSLOCTEXT("BRMK", "DestroyActors", "Delete Actors"));
	int32 Destroyed = 0;
	for (AActor* Actor : Actors)
	{
		if (Actor != nullptr && !Actor->IsPendingKill() && World->EditorDestroyActor(Actor, true))
		{
			++Destroyed;
		}
	}
	return Destroyed;
}

// ------------------------------------------------------------- splines

bool UBRMKActorTools::SetSplinePoints(USplineComponent* Spline, const TArray<FVector>& Points,
	bool bWorldSpace, bool bClosedLoop, bool bMarkEdited)
{
	if (Spline == nullptr || Points.Num() < 2)
	{
		return false;
	}
	FScopedTransaction Transaction(NSLOCTEXT("BRMK", "SetSplinePoints", "Set Spline Points"));
	Spline->Modify();
	Spline->SetSplinePoints(Points,
		bWorldSpace ? ESplineCoordinateSpace::World : ESplineCoordinateSpace::Local, false);
	// SetClosedLoop(..., true) runs UpdateSpline inside the DLL, where the vtable is right.
	Spline->SetClosedLoop(bClosedLoop, true);
	if (bMarkEdited)
	{
		// "Override Construction Script": without it a Blueprint UCS puts the
		// template's points back on the next construction pass.
		static FBoolProperty* Prop = FindFProperty<FBoolProperty>(USplineComponent::StaticClass(), TEXT("bSplineHasBeenEdited"));
		if (Prop != nullptr)
		{
			Prop->SetPropertyValue_InContainer(Spline, true);
		}
	}
	Spline->MarkPackageDirty();
	return true;
}

FString UBRMKActorTools::DescribeSpline(USplineComponent* Spline)
{
	if (Spline == nullptr)
	{
		return FString();
	}
	return FString::Printf(TEXT("%d|%.1f|%d"), Spline->GetNumberOfSplinePoints(),
		Spline->GetSplineLength(), Spline->IsClosedLoop() ? 1 : 0);
}

int32 UBRMKActorTools::BuildSplineMeshes(USplineComponent* Spline, const FBRMKSplineMeshSpec& Spec,
	TArray<USplineMeshComponent*>& OutMeshes)
{
	OutMeshes.Reset();
	AActor* Actor = OwnerOf(Spline);
	if (Actor == nullptr || Spec.Mesh == nullptr)
	{
		return 0;
	}

	struct FPiece
	{
		FVector P0, T0, P1, T1;
	};
	TArray<FPiece> Pieces;
	const ESplineCoordinateSpace::Type Local = ESplineCoordinateSpace::Local;
	if (Spec.PieceLength <= 0.f)
	{
		const int32 NumPoints = Spline->GetNumberOfSplinePoints();
		const int32 NumSegments = Spline->GetNumberOfSplineSegments();
		for (int32 i = 0; i < NumSegments; ++i)
		{
			const int32 j = (i + 1) % NumPoints;
			FPiece Piece;
			// Leave tangent of i, arrive tangent of i+1: equal for CurveAuto points,
			// different for hand-edited ones. (GetLocationAndTangentAtSplinePoint would
			// hand back the ARRIVE tangent on the last point of an open spline.)
			Piece.P0 = Spline->GetLocationAtSplinePoint(i, Local);
			Piece.T0 = Spline->GetLeaveTangentAtSplinePoint(i, Local);
			Piece.P1 = Spline->GetLocationAtSplinePoint(j, Local);
			Piece.T1 = Spline->GetArriveTangentAtSplinePoint(j, Local);
			Pieces.Add(Piece);
		}
	}
	else
	{
		const float Length = Spline->GetSplineLength();
		const int32 Count = FMath::Max(1, FMath::CeilToInt(Length / Spec.PieceLength));
		const float Step = Length / Count;
		for (int32 k = 0; k < Count; ++k)
		{
			const float D0 = k * Step;
			const float D1 = FMath::Min(Length, (k + 1) * Step);
			FPiece Piece;
			Piece.P0 = Spline->GetLocationAtDistanceAlongSpline(D0, Local);
			// Unit direction scaled by the piece length is the Hermite tangent.
			Piece.T0 = Spline->GetDirectionAtDistanceAlongSpline(D0, Local) * (D1 - D0);
			Piece.P1 = Spline->GetLocationAtDistanceAlongSpline(D1, Local);
			Piece.T1 = Spline->GetDirectionAtDistanceAlongSpline(D1, Local) * (D1 - D0);
			Pieces.Add(Piece);
		}
	}

	FScopedTransaction Transaction(NSLOCTEXT("BRMK", "BuildSplineMeshes", "Build Spline Meshes"));
	Actor->Modify();
	const FName Tag = Spec.Tag.IsNone() ? FName(TEXT("BRMK_SplineMesh")) : Spec.Tag;
	const float Roll = FMath::DegreesToRadians(Spec.RollDegrees);
	for (int32 k = 0; k < Pieces.Num(); ++k)
	{
		const FName Name(*FString::Printf(TEXT("%s_SM%03d"), *Spline->GetName(), k));
		// Attached to the spline with identity transform: spline-local == mesh-local,
		// so the piece coordinates go straight into SetStartAndEnd.
		USplineMeshComponent* Mesh = Cast<USplineMeshComponent>(AddInstanceComponent(Actor,
			USplineMeshComponent::StaticClass(), Name, Spline, FTransform::Identity,
			false, Spec.Mobility, false));
		if (Mesh == nullptr)
		{
			continue;
		}
		// Qualified calls: virtuals declared below UPrimitiveComponent live in
		// shifted slots in the modkit. The exported symbol is what runs here.
		Mesh->UStaticMeshComponent::SetStaticMesh(Spec.Mesh);
		if (Spec.MaterialOverride != nullptr)
		{
			Mesh->UMeshComponent::SetMaterial(0, Spec.MaterialOverride);
		}
		if (!Spec.CollisionProfile.IsNone())
		{
			Mesh->UPrimitiveComponent::SetCollisionProfileName(Spec.CollisionProfile, true);
		}
		Mesh->SetForwardAxis(Spec.ForwardAxis, false);
		Mesh->SetSplineUpDir(Spec.UpDir, false);
		Mesh->SetStartScale(Spec.Scale, false);
		Mesh->SetEndScale(Spec.Scale, false);
		Mesh->SetStartRoll(Roll, false);
		Mesh->SetEndRoll(Roll, false);
		{
			// USplineMeshComponent's own layout is stock (exports identical), but
			// the property write through reflection costs nothing extra.
			static FBoolProperty* Prop = FindFProperty<FBoolProperty>(USplineMeshComponent::StaticClass(), TEXT("bSmoothInterpRollScale"));
			if (Prop != nullptr)
			{
				Prop->SetPropertyValue_InContainer(Mesh, Spec.bSmoothInterpRollScale);
			}
		}
		if (TArray<FName>* Tags = TagsOf(Mesh))
		{
			Tags->AddUnique(Tag);
			Tags->AddUnique(Spline->GetFName());
		}
		const FPiece& Piece = Pieces[k];
		Mesh->SetStartAndEnd(Piece.P0, Piece.T0, Piece.P1, Piece.T1, true);
		OutMeshes.Add(Mesh);
	}
	Actor->AActor::RerunConstructionScripts();
	Actor->MarkPackageDirty();
	return OutMeshes.Num();
}

int32 UBRMKActorTools::ClearSplineMeshes(USplineComponent* Spline, FName Tag, bool bOnlyAttachedToSpline)
{
	AActor* Actor = OwnerOf(Spline);
	if (Actor == nullptr)
	{
		return 0;
	}
	const FName WantTag = Tag.IsNone() ? FName(TEXT("BRMK_SplineMesh")) : Tag;
	TArray<UActorComponent*> Victims;
	// Copy: DestroyComponent edits the instance array while we walk it.
	for (UActorComponent* Component : TArray<UActorComponent*>(Actor->GetInstanceComponents()))
	{
		USplineMeshComponent* Mesh = Cast<USplineMeshComponent>(Component);
		if (Mesh == nullptr)
		{
			continue;
		}
		const TArray<FName>* Tags = TagsOf(Mesh);
		if (Tags == nullptr || !Tags->Contains(WantTag))
		{
			continue;
		}
		if (bOnlyAttachedToSpline && AttachParentOf(Mesh) != Spline)
		{
			continue;
		}
		Victims.Add(Mesh);
	}
	if (Victims.Num() == 0)
	{
		return 0;
	}
	FScopedTransaction Transaction(NSLOCTEXT("BRMK", "ClearSplineMeshes", "Clear Spline Meshes"));
	Actor->Modify();
	for (UActorComponent* Component : Victims)
	{
		Component->Modify();
		// UActorComponent-level virtual: that class gained no vtable slots.
		Component->DestroyComponent(false);
	}
	Actor->MarkPackageDirty();
	return Victims.Num();
}

TArray<FTransform> UBRMKActorTools::SampleSpline(USplineComponent* Spline, float Step, float StartDistance,
	float LateralOffset, float JitterAlong, float JitterLateral, float JitterYawDegrees,
	float ScaleMin, float ScaleMax, int32 Seed, bool bLocal)
{
	TArray<FTransform> Out;
	if (Spline == nullptr || Step <= 0.f)
	{
		return Out;
	}
	const ESplineCoordinateSpace::Type Space = bLocal ? ESplineCoordinateSpace::Local : ESplineCoordinateSpace::World;
	const float Length = Spline->GetSplineLength();
	FRandomStream Random(Seed);
	for (float D = FMath::Max(0.f, StartDistance); D <= Length; D += Step)
	{
		const float Dj = FMath::Clamp(D + Random.FRandRange(-JitterAlong, JitterAlong), 0.f, Length);
		FTransform T = Spline->GetTransformAtDistanceAlongSpline(Dj, Space, false);
		const FVector Right = Spline->GetRightVectorAtDistanceAlongSpline(Dj, Space);
		T.AddToTranslation(Right * (LateralOffset + Random.FRandRange(-JitterLateral, JitterLateral)));
		if (JitterYawDegrees != 0.f)
		{
			T.ConcatenateRotation(FQuat(FVector::UpVector,
				FMath::DegreesToRadians(Random.FRandRange(-JitterYawDegrees, JitterYawDegrees))));
		}
		T.SetScale3D(FVector(Random.FRandRange(ScaleMin, ScaleMax)));
		Out.Add(T);
	}
	return Out;
}
