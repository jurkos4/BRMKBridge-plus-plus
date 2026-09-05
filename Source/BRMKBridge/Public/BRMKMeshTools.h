// BRMK Bridge - simple collision authoring exposed to Python.
//
// Why: FKConvexElem::VertexData is a plain UPROPERTY() with no BlueprintReadWrite,
// so from Python a KConvexElem exposes only Name/RestOffset/ContributeToMass -
// the hull points themselves cannot be written. Boxes can (FKBoxElem's fields
// are BlueprintReadWrite), which is why a shape that is not box-like has to be
// approximated by boxes, and an approximation is exactly what a water trigger
// must not be: a box bridges the gap between two puddles and fires the splash
// on dry bank.
//
// This library takes the hull points as a flat array plus per-hull counts,
// builds the convex elements in C++, and recooks the body. Everything is a
// static UFUNCTION on a UBlueprintFunctionLibrary - the shape Python calls.

#pragma once

#include "CoreMinimal.h"
#include "Kismet/BlueprintFunctionLibrary.h"
#include "BRMKMeshTools.generated.h"

class UStaticMesh;

UCLASS()
class BRMKBRIDGE_API UBRMKMeshTools : public UBlueprintFunctionLibrary
{
	GENERATED_BODY()

public:
	/**
	 * Replaces the mesh's simple collision with convex hulls.
	 *
	 * Verts is every hull's points laid end to end; HullVertCounts says how
	 * many of them belong to each hull, so hull i takes the next
	 * HullVertCounts[i] entries. Points are in the mesh's local space.
	 *
	 * A hull needs at least 4 points to be a solid; shorter entries are
	 * skipped. Returns how many hulls were built, or -1 if the mesh had no
	 * body setup and one could not be made.
	 */
	UFUNCTION(BlueprintCallable, Category = "BRMK|Mesh")
	static int32 SetConvexCollisions(UStaticMesh* Mesh, const TArray<FVector>& Verts,
		const TArray<int32>& HullVertCounts, bool bClearExisting = true);

	/** How many convex hulls the mesh's simple collision currently holds. */
	UFUNCTION(BlueprintCallable, Category = "BRMK|Mesh")
	static int32 CountConvexHulls(UStaticMesh* Mesh);

	/**
	 * Sum of the hulls' vertex counts - a cheap fingerprint that says the
	 * hulls came back with the points they were given.
	 *
	 * Volume is deliberately NOT offered: FKConvexElem::GetVolume is not
	 * exported from the modkit's Engine DLL (LNK2019), and the caller knows
	 * the shape it sent anyway.
	 */
	UFUNCTION(BlueprintCallable, Category = "BRMK|Mesh")
	static int32 CountConvexVerts(UStaticMesh* Mesh);
};
