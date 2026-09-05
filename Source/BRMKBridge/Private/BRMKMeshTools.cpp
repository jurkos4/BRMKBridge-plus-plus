#include "BRMKMeshTools.h"

#include "Engine/StaticMesh.h"
#include "PhysicsEngine/BodySetup.h"
#include "PhysicsEngine/ConvexElem.h"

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
