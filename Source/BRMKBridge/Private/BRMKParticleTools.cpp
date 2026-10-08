// BRMK Bridge - Cascade particle authoring exposed to Python.

#include "BRMKParticleTools.h"

#include "AssetRegistryModule.h"
#include "Distributions/DistributionFloatConstant.h"
#include "Distributions/DistributionFloatUniform.h"
#include "Distributions/DistributionVectorConstant.h"
#include "Distributions/DistributionVectorUniform.h"
#include "Distributions/DistributionFloatConstantCurve.h"
#include "Distributions/DistributionVectorConstantCurve.h"
#include "Materials/MaterialInterface.h"
#include "Particles/Acceleration/ParticleModuleAcceleration.h"
#include "Particles/Acceleration/ParticleModuleAccelerationConstant.h"
#include "Particles/Acceleration/ParticleModuleAccelerationDrag.h"
#include "Particles/Color/ParticleModuleColorOverLife.h"
#include "Particles/Lifetime/ParticleModuleLifetime.h"
#include "Particles/Location/ParticleModuleLocation.h"
#include "Particles/Location/ParticleModuleLocationPrimitiveCylinder.h"
#include "Particles/ParticleEmitter.h"
#include "Particles/ParticleLODLevel.h"
#include "Particles/ParticleModuleRequired.h"
#include "Particles/ParticleSpriteEmitter.h"
#include "Particles/ParticleSystem.h"
#include "Particles/Rotation/ParticleModuleRotation.h"
#include "Particles/RotationRate/ParticleModuleRotationRate.h"
#include "Particles/Size/ParticleModuleSize.h"
#include "Particles/Size/ParticleModuleSizeScaleBySpeed.h"
#include "Particles/Size/ParticleModuleSizeMultiplyLife.h"
#include "Particles/Spawn/ParticleModuleSpawn.h"
#include "Particles/TypeData/ParticleModuleTypeDataBase.h"
#include "Particles/Velocity/ParticleModuleVelocity.h"
#include "Particles/Velocity/ParticleModuleVelocityCone.h"
#include "UObject/Package.h"
#include "UObject/SavePackage.h"

DEFINE_LOG_CATEGORY_STATIC(LogBRMKParticles, Log, All);

namespace
{
	// Modules are Within=ParticleSystem: any other outer is a fatal check in
	// StaticConstructObject, not a warning. Cascade uses the system too.
	template <typename TModule>
	TModule* NewModule(UParticleSystem* System)
	{
		TModule* Module = NewObject<TModule>(System, NAME_None, RF_Transactional);
		Module->LODValidity = 1;
		return Module;
	}

	UDistributionFloatUniform* FloatUniform(UObject* Outer, float Min, float Max)
	{
		UDistributionFloatUniform* D = NewObject<UDistributionFloatUniform>(Outer);
		D->Min = Min;
		D->Max = Max;
		return D;
	}

	UDistributionFloatConstant* FloatConst(UObject* Outer, float V)
	{
		UDistributionFloatConstant* D = NewObject<UDistributionFloatConstant>(Outer);
		D->Constant = V;
		return D;
	}

	UDistributionVectorUniform* VecUniform(UObject* Outer, FVector Min, FVector Max)
	{
		UDistributionVectorUniform* D = NewObject<UDistributionVectorUniform>(Outer);
		D->Min = Min;
		D->Max = Max;
		return D;
	}

	UDistributionVectorConstant* VecConst(UObject* Outer, FVector V)
	{
		UDistributionVectorConstant* D = NewObject<UDistributionVectorConstant>(Outer);
		D->Constant = V;
		return D;
	}
}

UParticleSystem* UBRMKParticleTools::BuildBurstSystem(const FString& PackagePath,
	const FString& AssetName, const TArray<FBRMKBurstEmitterSpec>& Emitters)
{
	if (AssetName.IsEmpty() || Emitters.Num() == 0)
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

	// Replace whatever is there: the port rebuilds effects from data each run.
	if (UObject* Existing = FindObject<UObject>(Package, *AssetName))
	{
		Existing->Rename(nullptr, GetTransientPackage(), REN_DontCreateRedirectors | REN_NonTransactional);
		Existing->MarkPendingKill();
	}

	UParticleSystem* PS = NewObject<UParticleSystem>(Package, *AssetName,
		RF_Public | RF_Standalone | RF_Transactional);
	PS->bAutoDeactivate = true;
	PS->SystemUpdateMode = EPSUM_RealTime;
	PS->SecondsBeforeInactive = 0.f;

	for (const FBRMKBurstEmitterSpec& Spec : Emitters)
	{
		UParticleSpriteEmitter* Emitter = NewObject<UParticleSpriteEmitter>(PS, NAME_None, RF_Transactional);
		Emitter->EmitterName = FName(*Spec.Name);
		Emitter->CreateLODLevel(0);
		UParticleLODLevel* LOD = Emitter->GetLODLevel(0);
		if (LOD == nullptr)
		{
			continue;
		}

		// One burst, no continuous spawning: the whole effect is a single event.
		UParticleModuleRequired* Req = LOD->RequiredModule;
		Req->Material = Spec.Material;
		Req->EmitterDuration = FMath::Max(Spec.LifeMax + Spec.Delay, 0.1f);
		Req->EmitterLoops = 1;
		Req->EmitterDelay = Spec.Delay;
		Req->bKillOnDeactivate = false;
		Req->bKillOnCompleted = true;
		Req->ScreenAlignment = Spec.bVelocityAligned ? PSA_Velocity : PSA_Square;
		Req->bUseLocalSpace = false;
		Req->bDurationRecalcEachLoop = false;
		if (Spec.MaxDrawCount > 0)
		{
			Req->bUseMaxDrawCount = true;
			Req->MaxDrawCount = Spec.MaxDrawCount;
		}

		UParticleModuleSpawn* Spawn = LOD->SpawnModule;
		Spawn->RateScale.Distribution = FloatConst(Spawn, 1.f);
		if (Spec.SpawnRate > 0.f)
		{
			// Continuous ambient stream: endless loop, no burst.
			Spawn->Rate.Distribution = FloatConst(Spawn, Spec.SpawnRate);
			Req->EmitterDuration = 1.f;
			Req->EmitterLoops = 0;
			Req->bKillOnCompleted = false;
			PS->bAutoDeactivate = false;
		}
		else
		{
			Spawn->Rate.Distribution = FloatConst(Spawn, 0.f);
			FParticleBurst Burst;
			Burst.Count = Spec.Count;
			Burst.CountLow = -1;
			Burst.Time = 0.f;
			Spawn->BurstList.Add(Burst);
		}

		UParticleModuleLifetime* Life = NewModule<UParticleModuleLifetime>(PS);
		Life->Lifetime.Distribution = FloatUniform(Life, Spec.LifeMin, Spec.LifeMax);
		LOD->Modules.Add(Life);

		if (!Spec.LocationMin.IsZero() || !Spec.LocationMax.IsZero())
		{
			// Uniform point of a local box; SpawnEx runs it through
			// EmitterToSimulation = the component's rotation and translation
			// (ToMatrixNoScale - the component scale does NOT stretch the box).
			UParticleModuleLocation* Loc = NewModule<UParticleModuleLocation>(PS);
			Loc->StartLocation.Distribution = VecUniform(Loc, Spec.LocationMin, Spec.LocationMax);
			LOD->Modules.Add(Loc);
		}

		if (Spec.RingRadiusMax > 0.f)
		{
			// Circle in local XZ: height axis Y. SurfaceOnly puts the point on the
			// circle of the sampled radius, but only while |h| != StartHeight/2 -
			// with StartHeight 0 every point counts as a cap and the disc fills
			// up, hence the 1 uu floor.
			UParticleModuleLocationPrimitiveCylinder* Ring = NewModule<UParticleModuleLocationPrimitiveCylinder>(PS);
			Ring->StartRadius.Distribution = FloatUniform(Ring,
				FMath::Max(0.f, Spec.RingRadiusMin), Spec.RingRadiusMax);
			Ring->StartHeight.Distribution = FloatConst(Ring, FMath::Max(1.f, Spec.RingThickness));
			Ring->StartLocation.Distribution = VecConst(Ring, FVector::ZeroVector);
			Ring->HeightAxis = PMLPC_HEIGHTAXIS_Y;
			Ring->SurfaceOnly = true;
			Ring->Velocity = false;
			Ring->RadialVelocity = false;
			Ring->Positive_X = Ring->Negative_X = true;
			Ring->Positive_Y = Ring->Negative_Y = true;
			Ring->Positive_Z = true;
			Ring->Negative_Z = !Spec.bRingUpperHalf;
			LOD->Modules.Add(Ring);
		}

		UParticleModuleSize* Size = NewModule<UParticleModuleSize>(PS);
		Size->StartSize.Distribution = VecUniform(Size,
			FVector(Spec.SizeMin), FVector(Spec.SizeMax));
		LOD->Modules.Add(Size);

		if (Spec.ConeHalfAngle < 180.f)
		{
			UParticleModuleVelocityCone* Cone = NewModule<UParticleModuleVelocityCone>(PS);
			// VelocityCone::Angle is in legacy rotator units: SpawnEx does
			// Angle * (PI/180) * 10430 -> FRotator degrees, so 1.0 = 182.04 deg.
			Cone->Angle.Distribution = FloatUniform(Cone, 0.f, Spec.ConeHalfAngle / 182.0444f);
			Cone->Velocity.Distribution = FloatUniform(Cone, Spec.SpeedMin, Spec.SpeedMax);
			Cone->Direction = FVector(0.f, 0.f, 1.f);
			Cone->bInWorldSpace = Spec.bVelocityWorldSpace;
			LOD->Modules.Add(Cone);
		}
		else
		{
			// Uniform box of velocities ~ random direction; good enough for a burst.
			UParticleModuleVelocity* Vel = NewModule<UParticleModuleVelocity>(PS);
			const float S = Spec.SpeedMax;
			Vel->StartVelocity.Distribution = VecUniform(Vel, FVector(-S, -S, -S * 0.3f), FVector(S, S, S));
			Vel->StartVelocityRadial.Distribution = FloatUniform(Vel, Spec.SpeedMin, Spec.SpeedMax);
			LOD->Modules.Add(Vel);
		}

		if (Spec.Gravity != 0.f)
		{
			UParticleModuleAccelerationConstant* Acc = NewModule<UParticleModuleAccelerationConstant>(PS);
			Acc->Acceleration = FVector(0.f, 0.f, -Spec.Gravity);
			LOD->Modules.Add(Acc);
		}

		if (!Spec.AccelMin.IsZero() || !Spec.AccelMax.IsZero())
		{
			UParticleModuleAcceleration* AccR = NewModule<UParticleModuleAcceleration>(PS);
			AccR->Acceleration.Distribution = VecUniform(AccR, Spec.AccelMin, Spec.AccelMax);
			AccR->bAlwaysInWorldSpace = false;
			LOD->Modules.Add(AccR);
		}

		if (Spec.Drag > 0.f)
		{
			UParticleModuleAccelerationDrag* DragMod = NewModule<UParticleModuleAccelerationDrag>(PS);
			DragMod->DragCoefficientRaw.Distribution = FloatConst(DragMod, Spec.Drag);
			LOD->Modules.Add(DragMod);
		}

		if (Spec.RotationRate > 0.f)
		{
			UParticleModuleRotation* Rot = NewModule<UParticleModuleRotation>(PS);
			Rot->StartRotation.Distribution = FloatUniform(Rot, 0.f, 1.f);
			LOD->Modules.Add(Rot);
			UParticleModuleRotationRate* Rate = NewModule<UParticleModuleRotationRate>(PS);
			// Cascade rotation is in turns/s; FlatOut gives degrees/s.
			const float Turns = Spec.RotationRate / 360.f;
			Rate->StartRotationRate.Distribution = FloatUniform(Rate, -Turns, Turns);
			LOD->Modules.Add(Rate);
		}

		if (Spec.GrowPerSecond != 0.f)
		{
			UParticleModuleSizeMultiplyLife* Grow = NewModule<UParticleModuleSizeMultiplyLife>(PS);
			UDistributionVectorConstantCurve* Curve = NewObject<UDistributionVectorConstantCurve>(Grow);
			FInterpCurvePoint<FVector> P0;
			P0.InVal = 0.f;
			P0.OutVal = FVector(1.f);
			P0.InterpMode = CIM_Linear;
			FInterpCurvePoint<FVector> P1;
			P1.InVal = 1.f;
			// growth over the whole life, relative to start size
			const float Mul = 1.f + Spec.GrowPerSecond * Spec.LifeMax;
			P1.OutVal = FVector(Mul);
			P1.InterpMode = CIM_Linear;
			Curve->ConstantCurve.Points.Add(P0);
			Curve->ConstantCurve.Points.Add(P1);
			Grow->LifeMultiplier.Distribution = Curve;
			Grow->MultiplyX = Grow->MultiplyY = Grow->MultiplyZ = true;
			LOD->Modules.Add(Grow);
		}

		// Colour + alpha fade over life.
		UParticleModuleColorOverLife* Col = NewModule<UParticleModuleColorOverLife>(PS);
		Col->ColorOverLife.Distribution = VecConst(Col,
			FVector(Spec.Color.R, Spec.Color.G, Spec.Color.B));
		UDistributionFloatConstantCurve* Alpha = NewObject<UDistributionFloatConstantCurve>(Col);
		{
			const float Fade = FMath::Clamp(Spec.FadeFraction, 0.01f, 1.f);
			FInterpCurvePoint<float> A0; A0.InVal = 0.f; A0.OutVal = Spec.Color.A; A0.InterpMode = CIM_Linear;
			FInterpCurvePoint<float> A1; A1.InVal = 1.f - Fade; A1.OutVal = Spec.Color.A; A1.InterpMode = CIM_Linear;
			FInterpCurvePoint<float> A2; A2.InVal = 1.f; A2.OutVal = 0.f; A2.InterpMode = CIM_Linear;
			Alpha->ConstantCurve.Points.Add(A0);
			Alpha->ConstantCurve.Points.Add(A1);
			Alpha->ConstantCurve.Points.Add(A2);
		}
		Col->AlphaOverLife.Distribution = Alpha;
		LOD->Modules.Add(Col);

		PS->Emitters.Add(Emitter);
	}

	PS->UpdateAllModuleLists();
	PS->PostEditChange();
	PS->MarkPackageDirty();
	FAssetRegistryModule::AssetCreated(PS);

	UE_LOG(LogBRMKParticles, Log, TEXT("BuildBurstSystem: %s with %d emitters"),
		*PackageName, PS->Emitters.Num());
	return PS;
}

int32 UBRMKParticleTools::CountEmitters(UParticleSystem* System)
{
	return System ? System->Emitters.Num() : -1;
}

TArray<FString> UBRMKParticleTools::DescribeEmitters(UParticleSystem* System)
{
	TArray<FString> Out;
	if (System == nullptr)
	{
		return Out;
	}
	for (UParticleEmitter* E : System->Emitters)
	{
		if (E == nullptr)
		{
			continue;
		}
		int32 Count = 0;
		if (UParticleLODLevel* LOD = E->GetLODLevel(0))
		{
			if (LOD->SpawnModule && LOD->SpawnModule->BurstList.Num() > 0)
			{
				Count = LOD->SpawnModule->BurstList[0].Count;
			}
		}
		Out.Add(FString::Printf(TEXT("%s:%d"), *E->EmitterName.ToString(), Count));
	}
	return Out;
}

namespace
{
	float MaxSpawnRate(const UParticleModuleSpawn* Spawn)
	{
		float Min = 0.f;
		float Max = 0.f;
		if (Spawn && Spawn->Rate.Distribution)
		{
			Spawn->Rate.Distribution->GetOutRange(Min, Max);
		}
		return Max;
	}
}

int32 UBRMKParticleTools::SetDistanceLODs(UParticleSystem* System, const TArray<float>& Distances,
	const TArray<float>& SpawnScales)
{
	const int32 NumLODs = Distances.Num();
	if (System == nullptr || NumLODs < 1 || NumLODs > 8 || SpawnScales.Num() != NumLODs)
	{
		return -1;
	}
	System->Modify();

	for (UParticleEmitter* Emitter : System->Emitters)
	{
		if (Emitter == nullptr || Emitter->LODLevels.Num() == 0 || Emitter->LODLevels[0] == nullptr)
		{
			continue;
		}
		Emitter->Modify();
		// A LOD that ends up disabled must not report the emitter as completed,
		// or Complete() deactivates the component for good (HasCompleted).
		Emitter->bDisabledLODsKeepEmitterAlive = true;
		// Rebuild from LOD 0 alone, so a second call replaces instead of stacking.
		if (Emitter->LODLevels.Num() > 1)
		{
			Emitter->LODLevels.SetNum(1);
		}
		UParticleLODLevel* LOD0 = Emitter->LODLevels[0];
		UParticleModuleSpawn* Spawn0 = LOD0->SpawnModule;
		if (Spawn0 == nullptr)
		{
			continue;
		}
		const float Rate0 = MaxSpawnRate(Spawn0);

		for (int32 L = 1; L < NumLODs; ++L)
		{
			if (Emitter->CreateLODLevel(L, true) != L || !Emitter->LODLevels.IsValidIndex(L) || Emitter->LODLevels[L] == nullptr)
			{
				UE_LOG(LogBRMKParticles, Warning, TEXT("SetDistanceLODs: CreateLODLevel(%d) failed on %s"),
					L, *Emitter->EmitterName.ToString());
				return -1;
			}
			UParticleLODLevel* LODL = Emitter->LODLevels[L];
			// At 100% CreateLODLevel shares every module with the level above
			// (WillGeneratedModuleBeIdentical). This level gets a spawn module of
			// its own; SetupLODValidity below fixes the validity bits.
			UParticleModuleSpawn* Own = DuplicateObject<UParticleModuleSpawn>(Spawn0, Spawn0->GetOuter());
			const float Scale = FMath::Max(0.f, SpawnScales[L]);
			Own->Rate.Distribution = FloatConst(Own, Rate0 * Scale);
			Own->RateScale.Distribution = FloatConst(Own, 1.f);
			for (FParticleBurst& Burst : Own->BurstList)
			{
				Burst.Count = FMath::RoundToInt(Burst.Count * Scale);
				if (Burst.CountLow > 0)
				{
					Burst.CountLow = FMath::RoundToInt(Burst.CountLow * Scale);
				}
			}
			LODL->SpawnModule = Own;
		}
	}

	System->LODDistances.SetNum(NumLODs);
	for (int32 L = 0; L < NumLODs; ++L)
	{
		System->LODDistances[L] = (L == 0) ? 0.f : FMath::Max(0.f, Distances[L]);
	}
	while (System->LODSettings.Num() < NumLODs)
	{
		System->LODSettings.Add(FParticleSystemLOD::CreateParticleSystemLOD());
	}
	if (System->LODSettings.Num() > NumLODs)
	{
		System->LODSettings.SetNum(NumLODs);
	}
	System->LODMethod = PARTICLESYSTEMLODMETHOD_Automatic;
	System->SetupLODValidity();
	System->UpdateAllModuleLists();
	System->PostEditChange();
	System->MarkPackageDirty();

	UE_LOG(LogBRMKParticles, Log, TEXT("SetDistanceLODs: %s with %d LOD levels"), *System->GetPathName(), NumLODs);
	return NumLODs;
}

TArray<FString> UBRMKParticleTools::DescribeLODs(UParticleSystem* System)
{
	TArray<FString> Out;
	if (System == nullptr)
	{
		return Out;
	}
	FString Dist;
	for (int32 L = 0; L < System->LODDistances.Num(); ++L)
	{
		Dist += FString::Printf(TEXT("%s%.0f"), L ? TEXT(",") : TEXT(""), System->LODDistances[L]);
	}
	Out.Add(FString::Printf(TEXT("LODs:%d method:%d dist:%s"), System->LODDistances.Num(),
		(int32)System->LODMethod.GetValue(), *Dist));
	for (UParticleEmitter* E : System->Emitters)
	{
		if (E == nullptr)
		{
			continue;
		}
		FString Rates;
		for (int32 L = 0; L < E->LODLevels.Num(); ++L)
		{
			const UParticleLODLevel* LOD = E->LODLevels[L];
			const float R = LOD ? MaxSpawnRate(LOD->SpawnModule) : -1.f;
			int32 Modules = LOD ? LOD->Modules.Num() : -1;
			Rates += FString::Printf(TEXT("%s%.2f/%d"), L ? TEXT(",") : TEXT(""), R, Modules);
		}
		Out.Add(FString::Printf(TEXT("%s:%s"), *E->EmitterName.ToString(), *Rates));
	}
	return Out;
}
