#include "BRMKLandscapeTools.h"

#include "Editor.h"
#include "Engine/World.h"
#include "Kismet/GameplayStatics.h"
#include "Landscape.h"
#include "LandscapeInfo.h"
#include "LandscapeLayerInfoObject.h"
#include "LandscapeProxy.h"
#include "LandscapeSplineControlPoint.h"
#include "LandscapeSplineSegment.h"
#include "LandscapeSplinesComponent.h"
#include "ScopedTransaction.h"
#include "UObject/UnrealType.h"

DEFINE_LOG_CATEGORY_STATIC(LogBRMKLandscape, Log, All);

namespace
{
	// ALandscapeProxy is AActor-derived and ULandscapeSplinesComponent is
	// UPrimitiveComponent-derived: neither base layout is trusted, so their
	// members come through the property system.
	ULandscapeSplinesComponent* SplinesOf(ALandscapeProxy* Proxy)
	{
		if (Proxy == nullptr)
		{
			return nullptr;
		}
		static FObjectProperty* Prop = FindFProperty<FObjectProperty>(ALandscapeProxy::StaticClass(), TEXT("SplineComponent"));
		return Prop ? Cast<ULandscapeSplinesComponent>(Prop->GetObjectPropertyValue_InContainer(Proxy)) : nullptr;
	}

	TArray<ULandscapeSplineControlPoint*>* ControlPointsOf(ULandscapeSplinesComponent* Component)
	{
		static FArrayProperty* Prop = FindFProperty<FArrayProperty>(ULandscapeSplinesComponent::StaticClass(), TEXT("ControlPoints"));
		return (Component && Prop && CastField<FObjectProperty>(Prop->Inner))
			? Prop->ContainerPtrToValuePtr<TArray<ULandscapeSplineControlPoint*>>(Component) : nullptr;
	}

	TArray<ULandscapeSplineSegment*>* SegmentsOf(ULandscapeSplinesComponent* Component)
	{
		static FArrayProperty* Prop = FindFProperty<FArrayProperty>(ULandscapeSplinesComponent::StaticClass(), TEXT("Segments"));
		return (Component && Prop && CastField<FObjectProperty>(Prop->Inner))
			? Prop->ContainerPtrToValuePtr<TArray<ULandscapeSplineSegment*>>(Component) : nullptr;
	}

	// ULandscapeSplineControlPoint and ULandscapeSplineSegment both embed an
	// FBodyInstance, which is 80 bytes larger in the modkit (measured: control
	// point 784 -> 864, segment 728 -> 880). Every member after it sits at a
	// different offset than the stock header says, so nothing here is written
	// by offset: each field goes through the property system.
	template <typename T>
	T* FieldPtr(UObject* Object, const TCHAR* Name, int32 Index = 0)
	{
		FProperty* Prop = Object ? Object->GetClass()->FindPropertyByName(Name) : nullptr;
		if (Prop == nullptr || Index >= Prop->ArrayDim)
		{
			UE_LOG(LogBRMKLandscape, Error, TEXT("property %s not found on %s"), Name,
				Object ? *Object->GetClass()->GetName() : TEXT("null"));
			return nullptr;
		}
		return Prop->ContainerPtrToValuePtr<T>(Object, Index);
	}

	template <typename T>
	bool SetField(UObject* Object, const TCHAR* Name, const T& Value, int32 Index = 0)
	{
		T* Ptr = FieldPtr<T>(Object, Name, Index);
		if (Ptr == nullptr)
		{
			return false;
		}
		*Ptr = Value;
		return true;
	}

	bool SetBit(UObject* Object, const TCHAR* Name, bool bValue)
	{
		FBoolProperty* Prop = Object ? FindFProperty<FBoolProperty>(Object->GetClass(), Name) : nullptr;
		if (Prop == nullptr)
		{
			return false;
		}
		Prop->SetPropertyValue_InContainer(Object, bValue);
		return true;
	}

	// Structs copied by value into reflected fields must have the size the
	// running editor expects, or the copy would overrun. StaticStruct() of a
	// plain USTRUCT() in another module is not exported; the class registry is.
	bool StructSizeOk(const TCHAR* Name, size_t Compiled)
	{
		UScriptStruct* Struct = FindObject<UScriptStruct>(ANY_PACKAGE, Name);
		const bool bOk = Struct != nullptr && Struct->GetStructureSize() == static_cast<int32>(Compiled);
		if (!bOk)
		{
			UE_LOG(LogBRMKLandscape, Error, TEXT("struct %s: runtime size %d, compiled %d - refusing"),
				Name, Struct ? Struct->GetStructureSize() : -1, static_cast<int32>(Compiled));
		}
		return bOk;
	}

	// The only struct copied by value here. FLandscapeSplineSegmentConnection is
	// 56 bytes in the modkit against 24 in stock (measured 2026-09-15) and
	// FLandscapeSplineMeshEntry is not trusted either: both are written field by
	// field through their UScriptStruct below.
	bool SplineStructsOk()
	{
		static const bool bOk = StructSizeOk(TEXT("LandscapeSplineConnection"), sizeof(FLandscapeSplineConnection));
		return bOk;
	}

	// A field inside a struct instance, located by the running editor's
	// reflection data rather than by the stock header's offsets.
	template <typename T>
	T* StructFieldPtr(UScriptStruct* Struct, void* StructPtr, const TCHAR* Name)
	{
		FProperty* Prop = Struct ? Struct->FindPropertyByName(Name) : nullptr;
		if (Prop == nullptr || StructPtr == nullptr)
		{
			UE_LOG(LogBRMKLandscape, Error, TEXT("field %s not found in %s"), Name,
				Struct ? *Struct->GetName() : TEXT("null"));
			return nullptr;
		}
		return Prop->ContainerPtrToValuePtr<T>(StructPtr);
	}

	bool SetStructBit(UScriptStruct* Struct, void* StructPtr, const TCHAR* Name, bool bValue)
	{
		FBoolProperty* Prop = Struct ? FindFProperty<FBoolProperty>(Struct, Name) : nullptr;
		if (Prop == nullptr || StructPtr == nullptr)
		{
			return false;
		}
		Prop->SetPropertyValue_InContainer(StructPtr, bValue);
		return true;
	}

	bool SetStructByte(UScriptStruct* Struct, void* StructPtr, const TCHAR* Name, uint8 Value)
	{
		FByteProperty* Prop = Struct ? FindFProperty<FByteProperty>(Struct, Name) : nullptr;
		if (Prop == nullptr || StructPtr == nullptr)
		{
			return false;
		}
		Prop->SetPropertyValue_InContainer(StructPtr, Value);
		return true;
	}

	bool SetStructObject(UScriptStruct* Struct, void* StructPtr, const TCHAR* Name, UObject* Value)
	{
		FObjectProperty* Prop = Struct ? FindFProperty<FObjectProperty>(Struct, Name) : nullptr;
		if (Prop == nullptr || StructPtr == nullptr)
		{
			return false;
		}
		Prop->SetObjectPropertyValue_InContainer(StructPtr, Value);
		return true;
	}

	// Segment->Connections[Index] as (struct type, address) - the element size
	// comes from the property, so index 1 lands where the modkit put it.
	bool ConnectionOf(ULandscapeSplineSegment* Segment, int32 Index, UScriptStruct*& OutStruct, void*& OutPtr)
	{
		FStructProperty* Prop = Segment ? FindFProperty<FStructProperty>(Segment->GetClass(), TEXT("Connections")) : nullptr;
		if (Prop == nullptr || Index >= Prop->ArrayDim)
		{
			return false;
		}
		OutStruct = Prop->Struct;
		OutPtr = Prop->ContainerPtrToValuePtr<void>(Segment, Index);
		return OutStruct != nullptr && OutPtr != nullptr;
	}

	// Rebuild Segment->SplineMeshes from specs through FScriptArrayHelper: the
	// runtime element size is whatever the modkit compiled, not sizeof() here.
	int32 WriteSplineMeshes(ULandscapeSplineSegment* Segment, const TArray<FBRMKLandscapeMeshSpec>& Meshes)
	{
		FArrayProperty* ArrayProp = Segment ? FindFProperty<FArrayProperty>(Segment->GetClass(), TEXT("SplineMeshes")) : nullptr;
		FStructProperty* InnerProp = ArrayProp ? CastField<FStructProperty>(ArrayProp->Inner) : nullptr;
		if (ArrayProp == nullptr || InnerProp == nullptr)
		{
			return -1;
		}
		UScriptStruct* Entry = InnerProp->Struct;
		FScriptArrayHelper Helper(ArrayProp, ArrayProp->ContainerPtrToValuePtr<void>(Segment));
		Helper.EmptyValues();
		int32 Written = 0;
		for (const FBRMKLandscapeMeshSpec& Spec : Meshes)
		{
			if (Spec.Mesh == nullptr || Spec.ForwardAxis == Spec.UpAxis)
			{
				continue;
			}
			const int32 Index = Helper.AddValue();   // default-constructed by the runtime struct
			void* Elem = Helper.GetRawPtr(Index);
			SetStructObject(Entry, Elem, TEXT("Mesh"), Spec.Mesh);
			if (FVector* Scale = StructFieldPtr<FVector>(Entry, Elem, TEXT("Scale")))
			{
				*Scale = Spec.Scale;
			}
			if (FVector2D* Center = StructFieldPtr<FVector2D>(Entry, Elem, TEXT("CenterAdjust")))
			{
				*Center = Spec.CenterAdjust;
			}
			SetStructByte(Entry, Elem, TEXT("ForwardAxis"), static_cast<uint8>(Spec.ForwardAxis.GetValue()));
			SetStructByte(Entry, Elem, TEXT("UpAxis"), static_cast<uint8>(Spec.UpAxis.GetValue()));
			SetStructBit(Entry, Elem, TEXT("bScaleToWidth"), Spec.bScaleToWidth);
			SetStructBit(Entry, Elem, TEXT("bCenterH"), Spec.bCenterH);
			if (FArrayProperty* Materials = FindFProperty<FArrayProperty>(Entry, TEXT("MaterialOverrides")))
			{
				FObjectProperty* MatInner = CastField<FObjectProperty>(Materials->Inner);
				FScriptArrayHelper MatHelper(Materials, Materials->ContainerPtrToValuePtr<void>(Elem));
				MatHelper.EmptyValues();
				for (UMaterialInterface* Material : Spec.MaterialOverrides)
				{
					const int32 MatIndex = MatHelper.AddValue();
					if (MatInner != nullptr)
					{
						MatInner->SetObjectPropertyValue(MatHelper.GetRawPtr(MatIndex), Material);
					}
				}
			}
			++Written;
		}
		return Written;
	}

	FVector LocationOf(ULandscapeSplineControlPoint* Point)
	{
		FVector* Ptr = FieldPtr<FVector>(Point, TEXT("Location"));
		return Ptr ? *Ptr : FVector::ZeroVector;
	}

	TArray<FLandscapeSplineConnection>* ConnectedSegmentsOf(ULandscapeSplineControlPoint* Point)
	{
		return FieldPtr<TArray<FLandscapeSplineConnection>>(Point, TEXT("ConnectedSegments"));
	}

	// Not Proxy->GetLandscapeActor(): that virtual sits after AActor's slots,
	// which the modkit shifted. ULandscapeInfo is a plain UObject child.
	ALandscape* LandscapeOf(ALandscapeProxy* Proxy)
	{
		if (ALandscape* Landscape = Cast<ALandscape>(Proxy))
		{
			return Landscape;
		}
		ULandscapeInfo* Info = Proxy ? Proxy->GetLandscapeInfo() : nullptr;
		return Info ? Info->LandscapeActor.Get() : nullptr;
	}
}

TArray<AActor*> UBRMKLandscapeTools::FindLandscapeProxies()
{
	TArray<AActor*> Out;
	if (GEditor != nullptr)
	{
		UGameplayStatics::GetAllActorsOfClass(GEditor->GetEditorWorldContext().World(),
			ALandscapeProxy::StaticClass(), Out);
	}
	return Out;
}

ULandscapeSplinesComponent* UBRMKLandscapeTools::GetOrCreateSplinesComponent(ALandscapeProxy* Proxy)
{
	if (Proxy == nullptr)
	{
		return nullptr;
	}
	ULandscapeSplinesComponent* Component = SplinesOf(Proxy);
	if (Component == nullptr)
	{
		// The tool passes 1 / root scale; LandscapeActorToWorld() carries that
		// same scale and is exported, unlike GetRootComponent()->GetRelativeScale3D().
		const FVector Scale = Proxy->LandscapeActorToWorld().GetScale3D();
		if (FMath::IsNearlyZero(Scale.X) || FMath::IsNearlyZero(Scale.Y) || FMath::IsNearlyZero(Scale.Z))
		{
			return nullptr;
		}
		Proxy->CreateSplineComponent(FVector(1.f) / Scale);
		Component = SplinesOf(Proxy);
	}
	return Component;
}

TArray<ULandscapeSplineControlPoint*> UBRMKLandscapeTools::AddSpline(ALandscapeProxy* Proxy,
	const TArray<FVector>& WorldPoints, const TArray<FBRMKLandscapeMeshSpec>& Meshes, float HalfWidth,
	float SideFalloff, float EndFalloff, FName LayerName, bool bRaiseTerrain, bool bLowerTerrain,
	bool bClosedLoop, bool bUpdateCollision)
{
	TArray<ULandscapeSplineControlPoint*> Result;
	ULandscapeSplinesComponent* Component = GetOrCreateSplinesComponent(Proxy);
	TArray<ULandscapeSplineControlPoint*>* ControlPoints = ControlPointsOf(Component);
	TArray<ULandscapeSplineSegment*>* Segments = SegmentsOf(Component);
	if (Component == nullptr || ControlPoints == nullptr || Segments == nullptr || WorldPoints.Num() < 2
		|| !SplineStructsOk())
	{
		return Result;
	}

	// Control point locations are in the spline COMPONENT's space (unit scale,
	// landscape origin and rotation). K2_GetComponentToWorld is out-of-line.
	const FTransform SplineToWorld = Component->K2_GetComponentToWorld();

	FScopedTransaction Transaction(NSLOCTEXT("BRMK", "AddLandscapeSpline", "Add Landscape Spline"));
	Component->Modify();

	// 1. control points (FLandscapeToolSplines::AddControlPoint)
	for (int32 i = 0; i < WorldPoints.Num(); ++i)
	{
		// Within=LandscapeSplinesComponent: the outer must be the component.
		ULandscapeSplineControlPoint* Point = NewObject<ULandscapeSplineControlPoint>(Component, NAME_None, RF_Transactional);
		ControlPoints->Add(Point);
		const FVector Direction = (i + 1 < WorldPoints.Num())
			? WorldPoints[i + 1] - WorldPoints[i] : WorldPoints[i] - WorldPoints[i - 1];
		SetField<FVector>(Point, TEXT("Location"), SplineToWorld.InverseTransformPosition(WorldPoints[i]));
		SetField<FRotator>(Point, TEXT("Rotation"), SplineToWorld.InverseTransformVector(Direction).Rotation());
		SetField<float>(Point, TEXT("Width"), HalfWidth);
		SetField<float>(Point, TEXT("SideFalloff"), SideFalloff);
		SetField<float>(Point, TEXT("EndFalloff"), EndFalloff);
		SetField<FName>(Point, TEXT("LayerName"), LayerName);
		SetBit(Point, TEXT("bRaiseTerrain"), bRaiseTerrain);
		SetBit(Point, TEXT("bLowerTerrain"), bLowerTerrain);
		Result.Add(Point);
	}

	// 2. segments (FLandscapeToolSplines::AddSegment)
	const int32 NumSegments = bClosedLoop ? Result.Num() : Result.Num() - 1;
	for (int32 i = 0; i < NumSegments; ++i)
	{
		ULandscapeSplineControlPoint* Start = Result[i];
		ULandscapeSplineControlPoint* End = Result[(i + 1) % Result.Num()];
		Start->Modify();
		End->Modify();
		ULandscapeSplineSegment* Segment = NewObject<ULandscapeSplineSegment>(Component, NAME_None, RF_Transactional);
		Segments->Add(Segment);
		UScriptStruct* ConnStruct = nullptr;
		void* Conn0 = nullptr;
		void* Conn1 = nullptr;
		TArray<FLandscapeSplineConnection>* StartConns = ConnectedSegmentsOf(Start);
		TArray<FLandscapeSplineConnection>* EndConns = ConnectedSegmentsOf(End);
		if (!ConnectionOf(Segment, 0, ConnStruct, Conn0) || !ConnectionOf(Segment, 1, ConnStruct, Conn1)
			|| StartConns == nullptr || EndConns == nullptr)
		{
			break;
		}
		// FLandscapeSplineSegmentConnection is a different size in the modkit:
		// every field is located through the struct's own reflection data.
		ULandscapeSplineControlPoint** CP0 = StructFieldPtr<ULandscapeSplineControlPoint*>(ConnStruct, Conn0, TEXT("ControlPoint"));
		ULandscapeSplineControlPoint** CP1 = StructFieldPtr<ULandscapeSplineControlPoint*>(ConnStruct, Conn1, TEXT("ControlPoint"));
		FName* Socket0 = StructFieldPtr<FName>(ConnStruct, Conn0, TEXT("SocketName"));
		FName* Socket1 = StructFieldPtr<FName>(ConnStruct, Conn1, TEXT("SocketName"));
		float* Tangent0 = StructFieldPtr<float>(ConnStruct, Conn0, TEXT("TangentLen"));
		float* Tangent1 = StructFieldPtr<float>(ConnStruct, Conn1, TEXT("TangentLen"));
		if (!CP0 || !CP1 || !Socket0 || !Socket1 || !Tangent0 || !Tangent1)
		{
			break;
		}
		*CP0 = Start;
		*CP1 = End;
		// Virtuals of a UObject-derived class: vtable calls are fine here.
		*Socket0 = Start->GetBestConnectionTo(LocationOf(End));
		*Socket1 = End->GetBestConnectionTo(LocationOf(Start));
		FVector StartLocation, EndLocation;
		FRotator StartRotation, EndRotation;
		Start->GetConnectionLocationAndRotation(*Socket0, StartLocation, StartRotation);
		End->GetConnectionLocationAndRotation(*Socket1, EndLocation, EndRotation);
		*Tangent0 = (EndLocation - StartLocation).Size();
		*Tangent1 = *Tangent0;
		Segment->AutoFlipTangents();
		SetField<FName>(Segment, TEXT("LayerName"), LayerName);
		SetBit(Segment, TEXT("bRaiseTerrain"), bRaiseTerrain);
		SetBit(Segment, TEXT("bLowerTerrain"), bLowerTerrain);
		WriteSplineMeshes(Segment, Meshes);
		StartConns->Add(FLandscapeSplineConnection(Segment, 0));
		EndConns->Add(FLandscapeSplineConnection(Segment, 1));
	}

	// 3. rotations and interpolated points; a control point's update also
	//    rebuilds its attached segments.
	for (ULandscapeSplineControlPoint* Point : Result)
	{
		TArray<FLandscapeSplineConnection>* Conns = ConnectedSegmentsOf(Point);
		if (Conns != nullptr && Conns->Num() > 0)
		{
			Point->AutoCalcRotation();
		}
	}
	for (ULandscapeSplineControlPoint* Point : Result)
	{
		Point->UpdateSplinePoints(bUpdateCollision, true);
	}
	// Idempotent; IsRegistered() is an inline bitfield read and is not used.
	Component->RegisterComponent();
	Component->MarkRenderStateDirty();
	Proxy->MarkPackageDirty();
	return Result;
}

TArray<ULandscapeSplineControlPoint*> UBRMKLandscapeTools::GetControlPoints(ALandscapeProxy* Proxy)
{
	TArray<ULandscapeSplineControlPoint*> Out;
	if (TArray<ULandscapeSplineControlPoint*>* Points = ControlPointsOf(SplinesOf(Proxy)))
	{
		Out = *Points;
	}
	return Out;
}

TArray<ULandscapeSplineSegment*> UBRMKLandscapeTools::GetSegments(ALandscapeProxy* Proxy)
{
	TArray<ULandscapeSplineSegment*> Out;
	if (TArray<ULandscapeSplineSegment*>* Segments = SegmentsOf(SplinesOf(Proxy)))
	{
		Out = *Segments;
	}
	return Out;
}

int32 UBRMKLandscapeTools::CountControlPoints(ALandscapeProxy* Proxy)
{
	return GetControlPoints(Proxy).Num();
}

int32 UBRMKLandscapeTools::CountSegments(ALandscapeProxy* Proxy)
{
	return GetSegments(Proxy).Num();
}

int32 UBRMKLandscapeTools::DeleteAllSplines(ALandscapeProxy* Proxy)
{
	ULandscapeSplinesComponent* Component = SplinesOf(Proxy);
	TArray<ULandscapeSplineControlPoint*>* ControlPoints = ControlPointsOf(Component);
	TArray<ULandscapeSplineSegment*>* Segments = SegmentsOf(Component);
	if (Component == nullptr || ControlPoints == nullptr || Segments == nullptr)
	{
		return 0;
	}
	const int32 Count = ControlPoints->Num() + Segments->Num();
	FScopedTransaction Transaction(NSLOCTEXT("BRMK", "DeleteLandscapeSplines", "Delete Landscape Splines"));
	Component->Modify();
	for (ULandscapeSplineSegment* Segment : *Segments)
	{
		if (Segment != nullptr)
		{
			Segment->Modify();
			Segment->DeleteSplinePoints();   // destroys its spline mesh components
		}
	}
	for (ULandscapeSplineControlPoint* Point : *ControlPoints)
	{
		if (Point != nullptr)
		{
			Point->Modify();
			Point->DeleteSplinePoints();
			if (TArray<FLandscapeSplineConnection>* Conns = ConnectedSegmentsOf(Point))
			{
				Conns->Empty();
			}
		}
	}
	Segments->Empty();
	ControlPoints->Empty();
	Component->MarkRenderStateDirty();
	Proxy->MarkPackageDirty();
	return Count;
}

int32 UBRMKLandscapeTools::DeleteControlPoints(ALandscapeProxy* Proxy, const TArray<ULandscapeSplineControlPoint*>& Points)
{
	ULandscapeSplinesComponent* Component = SplinesOf(Proxy);
	TArray<ULandscapeSplineControlPoint*>* ControlPoints = ControlPointsOf(Component);
	TArray<ULandscapeSplineSegment*>* Segments = SegmentsOf(Component);
	if (Component == nullptr || ControlPoints == nullptr || Segments == nullptr || Points.Num() == 0 || !SplineStructsOk())
	{
		return 0;
	}
	// Segments hanging off the doomed points, found from the points' side only:
	// FLandscapeSplineConnection is stock-sized, the segment's own connection
	// struct is not read at all.
	TSet<ULandscapeSplineSegment*> Doomed;
	for (ULandscapeSplineControlPoint* Point : Points)
	{
		if (TArray<FLandscapeSplineConnection>* Conns = ConnectedSegmentsOf(Point))
		{
			for (const FLandscapeSplineConnection& Conn : *Conns)
			{
				if (Conn.Segment != nullptr)
				{
					Doomed.Add(Conn.Segment);
				}
			}
		}
	}
	FScopedTransaction Transaction(NSLOCTEXT("BRMK", "DeleteLandscapeSplinePoints", "Delete Landscape Spline Points"));
	Component->Modify();
	int32 Removed = 0;
	// Unlink the doomed segments from every surviving control point.
	for (ULandscapeSplineControlPoint* Other : *ControlPoints)
	{
		if (Other == nullptr || Points.Contains(Other))
		{
			continue;
		}
		if (TArray<FLandscapeSplineConnection>* Conns = ConnectedSegmentsOf(Other))
		{
			const int32 Before = Conns->Num();
			Conns->RemoveAll([&Doomed](const FLandscapeSplineConnection& Conn) { return Doomed.Contains(Conn.Segment); });
			if (Conns->Num() != Before)
			{
				Other->Modify();
				Other->UpdateSplinePoints(true, false);
			}
		}
	}
	for (ULandscapeSplineSegment* Segment : Doomed)
	{
		Segment->Modify();
		Segment->DeleteSplinePoints();
		Segments->Remove(Segment);
		++Removed;
	}
	for (ULandscapeSplineControlPoint* Point : Points)
	{
		if (Point == nullptr || !ControlPoints->Contains(Point))
		{
			continue;
		}
		Point->Modify();
		Point->DeleteSplinePoints();
		if (TArray<FLandscapeSplineConnection>* Conns = ConnectedSegmentsOf(Point))
		{
			Conns->Empty();
		}
		ControlPoints->Remove(Point);
		++Removed;
	}
	Component->MarkRenderStateDirty();
	Proxy->MarkPackageDirty();
	return Removed;
}

bool UBRMKLandscapeTools::HasLayersContent(ALandscapeProxy* Proxy)
{
	ALandscape* Landscape = LandscapeOf(Proxy);
	// Qualified: a direct call of the exported override, not a vtable slot.
	return Landscape != nullptr && Proxy->CanHaveLayersContent() && Landscape->ALandscape::HasLayersContent();
}

int32 UBRMKLandscapeTools::ApplySplines(ALandscapeProxy* Proxy, FName EditLayerName)
{
	if (Proxy == nullptr)
	{
		return -1;
	}
	ULandscapeInfo* Info = Proxy->GetLandscapeInfo();
	if (Info == nullptr)
	{
		return -2;
	}
	ULandscapeSplinesComponent* Component = SplinesOf(Proxy);
	TArray<ULandscapeSplineControlPoint*>* ControlPoints = ControlPointsOf(Component);
	TArray<ULandscapeSplineSegment*>* Segments = SegmentsOf(Component);
	if (Component == nullptr || ControlPoints == nullptr || Segments == nullptr
		|| ControlPoints->Num() == 0 || Segments->Num() == 0)
	{
		return -3;
	}
	Component->RegisterComponent();
	FScopedTransaction Transaction(NSLOCTEXT("BRMK", "ApplyLandscapeSplines", "Apply Landscape Splines"));
	if (HasLayersContent(Proxy))
	{
		// Edit layers: the reserved splines layer wins; else the named layer;
		// else the first one. Resolved over later editor ticks.
		ALandscape* Landscape = LandscapeOf(Proxy);
		FGuid Target;
		if (const FLandscapeLayer* Reserved = Landscape->GetLandscapeSplinesReservedLayer())
		{
			Target = Reserved->Guid;
		}
		else if (const FLandscapeLayer* Named = Landscape->GetLayer(EditLayerName))
		{
			Target = Named->Guid;
		}
		else if (Landscape->GetLayerCount() > 0)
		{
			Target = Landscape->GetLayer(0)->Guid;
		}
		if (!Target.IsValid())
		{
			return -4;
		}
		Landscape->UpdateLandscapeSplines(Target, false, true);
		return 1;
	}
	// Classic landscape: synchronous and one-way.
	return Info->ApplySplines(false, nullptr, true) ? 0 : -5;
}

bool UBRMKLandscapeTools::IsLandscapeUpToDate(ALandscapeProxy* Proxy)
{
	ALandscape* Landscape = LandscapeOf(Proxy);
	return Landscape ? Landscape->IsUpToDate() : true;
}

int32 UBRMKLandscapeTools::EnsureSplinesReservedLayer(ALandscapeProxy* Proxy, FName LayerName)
{
	ALandscape* Landscape = LandscapeOf(Proxy);
	if (Landscape == nullptr || !Proxy->CanHaveLayersContent())
	{
		return -1;
	}
	if (const FLandscapeLayer* Reserved = Landscape->GetLandscapeSplinesReservedLayer())
	{
		return Landscape->GetLayerIndex(Reserved->Name);
	}
	int32 Index = Landscape->GetLayerIndex(LayerName);
	if (Index == INDEX_NONE)
	{
		Index = Landscape->CreateLayer(LayerName);
	}
	if (Index == INDEX_NONE)
	{
		return -1;
	}
	Landscape->SetLandscapeSplinesReservedLayer(Index);
	return Index;
}

bool UBRMKLandscapeTools::HasLayerInfo(ALandscapeProxy* Proxy, FName LayerName)
{
	ULandscapeInfo* Info = Proxy ? Proxy->GetLandscapeInfo() : nullptr;
	return Info != nullptr && Info->GetLayerInfoByName(LayerName) != nullptr;
}

bool UBRMKLandscapeTools::GetHeightAtLocation(ALandscapeProxy* Proxy, FVector WorldLocation, float& OutWorldZ)
{
	OutWorldZ = 0.f;
	if (Proxy == nullptr)
	{
		return false;
	}
	// Collision heightfield lookup, exported; unset outside the landscape.
	TOptional<float> Height = Proxy->GetHeightAtLocation(WorldLocation);
	if (!Height.IsSet())
	{
		return false;
	}
	OutWorldZ = Height.GetValue();
	return true;
}

void UBRMKLandscapeTools::ShowSplineEditorMesh(ALandscapeProxy* Proxy, bool bShow)
{
	ULandscapeSplinesComponent* Component = SplinesOf(Proxy);
	TArray<ULandscapeSplineSegment*>* Segments = SegmentsOf(Component);
	if (Component == nullptr || Segments == nullptr)
	{
		return;
	}
	// ULandscapeSplinesComponent::ShowSplineEditorMesh is a virtual on a
	// UPrimitiveComponent-derived class: write the property and let each
	// segment recompute visibility instead.
	if (FBoolProperty* Prop = FindFProperty<FBoolProperty>(ULandscapeSplinesComponent::StaticClass(), TEXT("bShowSplineEditorMesh")))
	{
		Prop->SetPropertyValue_InContainer(Component, bShow);
	}
	for (ULandscapeSplineSegment* Segment : *Segments)
	{
		if (Segment != nullptr)
		{
			Segment->UpdateSplinePoints(true);
		}
	}
	Component->MarkRenderStateDirty();
}
