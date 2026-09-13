#include "BRMKMeshTools.h"

#include "Engine/StaticMesh.h"
#include "PhysicsEngine/BodySetup.h"
#include "PhysicsEngine/ConvexElem.h"
#include "Rendering/PositionVertexBuffer.h"
#include "Rendering/ColorVertexBuffer.h"
#include "StaticMeshResources.h"

DEFINE_LOG_CATEGORY_STATIC(LogBRMKMesh, Log, All);

static UBodySetup* EnsureBodySetup(UStaticMesh* Mesh)
{
	if (Mesh == nullptr)
	{
		return nullptr;
	}
	if (Mesh->BodySetup == nullptr)
	{
		Mesh->CreateBodySetup();
	}
	return Mesh->BodySetup;
}

int32 UBRMKMeshTools::SetConvexCollisions(UStaticMesh* Mesh, const TArray<FVector>& Verts,
	const TArray<int32>& HullVertCounts, bool bClearExisting)
{
	UBodySetup* BodySetup = EnsureBodySetup(Mesh);
	if (BodySetup == nullptr)
	{
		return -1;
	}

	Mesh->Modify();
	BodySetup->Modify();

	if (bClearExisting)
	{
		// Boxes go too: a trigger that carries both would keep firing on the
		// old approximation wherever a box reaches past the hulls.
		BodySetup->AggGeom.ConvexElems.Empty();
		BodySetup->AggGeom.BoxElems.Empty();
		BodySetup->AggGeom.SphereElems.Empty();
		BodySetup->AggGeom.SphylElems.Empty();
	}

	int32 Cursor = 0;
	int32 Built = 0;
	for (int32 Count : HullVertCounts)
	{
		if (Count < 4 || Cursor + Count > Verts.Num())
		{
			// Fewer than four points is a flat shape, not a solid; PhysX would
			// fail to cook it and leave a hole in the trigger.
			Cursor += FMath::Max(Count, 0);
			continue;
		}

		FKConvexElem Elem;
		Elem.VertexData.Reserve(Count);
		for (int32 Index = 0; Index < Count; ++Index)
		{
			Elem.VertexData.Add(Verts[Cursor + Index]);
		}
		Elem.UpdateElemBox();
		BodySetup->AggGeom.ConvexElems.Add(Elem);

		Cursor += Count;
		++Built;
	}

	// Cooked physics data is built when the mesh is built, and editing AggGeom
	// from script does not trigger that. Without this pair the render side
	// shows the new hulls while the physics scene still answers with the old
	// ones - measured on the water trigger, where the change only appeared
	// after the level was reloaded.
	BodySetup->InvalidatePhysicsData();
	BodySetup->CreatePhysicsMeshes();

	Mesh->MarkPackageDirty();
	UE_LOG(LogBRMKMesh, Log, TEXT("SetConvexCollisions: %d hulls on %s"),
		Built, *Mesh->GetName());
	return Built;
}

int32 UBRMKMeshTools::CountConvexHulls(UStaticMesh* Mesh)
{
	if (Mesh == nullptr || Mesh->BodySetup == nullptr)
	{
		return -1;
	}
	return Mesh->BodySetup->AggGeom.ConvexElems.Num();
}

int32 UBRMKMeshTools::CountConvexVerts(UStaticMesh* Mesh)
{
	if (Mesh == nullptr || Mesh->BodySetup == nullptr)
	{
		return -1;
	}

	int32 Total = 0;
	for (const FKConvexElem& Elem : Mesh->BodySetup->AggGeom.ConvexElems)
	{
		Total += Elem.VertexData.Num();
	}
	return Total;
}


// ---------------------------------------------------------------- readback

static FStaticMeshLODResources* GetLOD(UStaticMesh* Mesh, int32 LOD)
{
	if (Mesh == nullptr || Mesh->RenderData == nullptr || LOD < 0)
	{
		return nullptr;
	}
	if (LOD >= Mesh->RenderData->LODResources.Num())
	{
		return nullptr;
	}
	return &Mesh->RenderData->LODResources[LOD];
}

int32 UBRMKMeshTools::GetNumTriangles(UStaticMesh* Mesh, int32 LOD)
{
	FStaticMeshLODResources* Res = GetLOD(Mesh, LOD);
	return Res != nullptr ? Res->GetNumTriangles() : -1;
}

int32 UBRMKMeshTools::GetNumVertices(UStaticMesh* Mesh, int32 LOD)
{
	FStaticMeshLODResources* Res = GetLOD(Mesh, LOD);
	return Res != nullptr ? Res->GetNumVertices() : -1;
}

TArray<FLinearColor> UBRMKMeshTools::GetVertexColors(UStaticMesh* Mesh, int32 LOD,
	int32 Stride)
{
	TArray<FLinearColor> Out;
	FStaticMeshLODResources* Res = GetLOD(Mesh, LOD);
	if (Res == nullptr)
	{
		return Out;
	}
	const FColorVertexBuffer& Colors = Res->VertexBuffers.ColorVertexBuffer;
	const uint32 Num = Colors.GetNumVertices();
	if (Num == 0)
	{
		// Not an error: a mesh with no colour buffer simply has none, and that
		// is the answer the caller is usually after.
		return Out;
	}
	const int32 Step = FMath::Max(1, Stride);
	for (uint32 i = 0; i < Num; i += Step)
	{
		Out.Add(FLinearColor(Colors.VertexColor(i)));
	}
	return Out;
}

TArray<FVector> UBRMKMeshTools::GetVertexPositions(UStaticMesh* Mesh, int32 LOD,
	int32 Stride)
{
	TArray<FVector> Out;
	FStaticMeshLODResources* Res = GetLOD(Mesh, LOD);
	if (Res == nullptr)
	{
		return Out;
	}
	const FPositionVertexBuffer& Positions = Res->VertexBuffers.PositionVertexBuffer;
	const uint32 Num = Positions.GetNumVertices();
	const int32 Step = FMath::Max(1, Stride);
	for (uint32 i = 0; i < Num; i += Step)
	{
		Out.Add(Positions.VertexPosition(i));
	}
	return Out;
}

TArray<float> UBRMKMeshTools::GetVertexColorStats(UStaticMesh* Mesh, int32 LOD)
{
	TArray<float> Out;
	FStaticMeshLODResources* Res = GetLOD(Mesh, LOD);
	if (Res == nullptr)
	{
		return Out;
	}
	const FColorVertexBuffer& Colors = Res->VertexBuffers.ColorVertexBuffer;
	const uint32 Num = Colors.GetNumVertices();
	if (Num == 0)
	{
		return Out;
	}
	// Colours are stored as sRGB bytes; the statistics are taken on the stored
	// value, 0..1, because that is what the material multiplies by.
	TArray<float> Lum;
	Lum.Reserve(Num);
	double Sum = 0.0;
	for (uint32 i = 0; i < Num; ++i)
	{
		const FColor C = Colors.VertexColor(i);
		const float L = (0.2126f * C.R + 0.7152f * C.G + 0.0722f * C.B) / 255.0f;
		Lum.Add(L);
		Sum += L;
	}
	Lum.Sort();
	const int32 Last = Lum.Num() - 1;
	auto Pct = [&Lum, Last](float F)
	{
		return Lum[FMath::Clamp(FMath::RoundToInt(F * Last), 0, Last)];
	};
	Out.Add(static_cast<float>(Num));
	Out.Add(static_cast<float>(Sum / Num));
	Out.Add(Pct(0.01f));
	Out.Add(Pct(0.50f));
	Out.Add(Pct(0.99f));
	Out.Add(Lum[0]);
	Out.Add(Lum[Last]);
	return Out;
}
