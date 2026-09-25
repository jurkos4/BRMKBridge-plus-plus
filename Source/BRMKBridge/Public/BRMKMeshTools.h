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

	// ---------------------------------------------------------------- readback
	//
	// Nothing below writes anything; it exists because the render data is not
	// reachable from Python at all. The cost of that was measured on the grass:
	// answering "what is baked into these vertex colors" meant re-deriving it
	// from a 4 MB intermediate JSON and correlating it against a raster,
	// because the mesh sitting in the level could not simply be asked. The
	// answer - that FlatOut had already baked the shadow into every card - was
	// one call away the whole time.

	/** Triangles in a LOD, or -1 when the mesh or LOD does not exist. */
	UFUNCTION(BlueprintCallable, Category = "BRMK|Mesh")
	static int32 GetNumTriangles(UStaticMesh* Mesh, int32 LOD = 0);

	/** Vertices in a LOD, or -1 when the mesh or LOD does not exist. */
	UFUNCTION(BlueprintCallable, Category = "BRMK|Mesh")
	static int32 GetNumVertices(UStaticMesh* Mesh, int32 LOD = 0);

	/**
	 * Per-vertex colors of a LOD. Empty when the mesh carries none, which is
	 * itself the answer to "is anything baked in here".
	 *
	 * Stride samples every Nth vertex: a map-spanning baked mesh holds hundreds
	 * of thousands of them, and marshalling all of those into Python to compute
	 * a mean is slower than the question deserves.
	 */
	UFUNCTION(BlueprintCallable, Category = "BRMK|Mesh")
	static TArray<FLinearColor> GetVertexColors(UStaticMesh* Mesh, int32 LOD = 0,
		int32 Stride = 1);

	/** Per-vertex positions in mesh local space, sampled like GetVertexColors. */
	UFUNCTION(BlueprintCallable, Category = "BRMK|Mesh")
	static TArray<FVector> GetVertexPositions(UStaticMesh* Mesh, int32 LOD = 0,
		int32 Stride = 1);

	/**
	 * WHAT EXACTLY COMES BACK HERE - and it is not what was put in.
	 *
	 * The vertex color sits in the buffer as FColor, i.e. EIGHT BITS IN sRGB.
	 * A value the importer wrote as linear is read back encoded: measured on
	 * FlatOut grass - the source (grass.json) has p99 = 0.5882, this returns
	 * 0.791, and that is exactly sRGB(0.5882) = 1.055*0.5882^(1/2.4) - 0.055.
	 * The mismatch looks like a bug but is the encoding; converting back to
	 * linear is the job of whoever compares against the source data.
	 *
	 * Luminance statistics of the vertex colors as
	 * [count, mean, p01, p50, p99, min, max] - the whole question answered in
	 * one call, with no array crossing the bridge. Empty when there are no
	 * colors.
	 */
	UFUNCTION(BlueprintCallable, Category = "BRMK|Mesh")
	static TArray<float> GetVertexColorStats(UStaticMesh* Mesh, int32 LOD = 0);
};
