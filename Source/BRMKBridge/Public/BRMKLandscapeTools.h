// BRMK Bridge - landscape splines exposed to Python.
//
// Why this exists: Python 4.27 sees ULandscapeSplinesComponent with a single
// method and cannot create control points or segments - the arrays holding
// them are protected with friend access only. The editor's spline tool
// (FLandscapeToolSplines) is file-local to LandscapeEditor. Everything needed
// is nevertheless reachable from the Landscape runtime module, whose export
// set in the modkit is identical to stock 4.27.
//
// ABI notes specific to this file:
//  * ULandscapeSplineControlPoint / Segment derive from UObject directly, so
//    their editing virtuals (UpdateSplinePoints, AutoCalcRotation, ...) are
//    called through the vtable - they are MinimalAPI and not exported, but
//    CoreUObject's vtable is unchanged in the modkit;
//  * ULandscapeSplinesComponent derives from UPrimitiveComponent, whose vtable
//    the modkit shifted: none of its virtuals is called; its protected arrays
//    are reached by reflection;
//  * ALandscapeProxy is an AActor: no unqualified virtual calls (GetLandscapeActor,
//    HasLayersContent), no member reads by offset (SplineComponent goes through
//    reflection, LandscapeActor through ULandscapeInfo).

#pragma once

#include "CoreMinimal.h"
#include "Kismet/BlueprintFunctionLibrary.h"
#include "Components/SplineMeshComponent.h"
#include "BRMKLandscapeTools.generated.h"

class AActor;
class ALandscapeProxy;
class ULandscapeSplinesComponent;
class ULandscapeSplineControlPoint;
class ULandscapeSplineSegment;
class UStaticMesh;
class UMaterialInterface;

/** FLandscapeSplineMeshEntry is not BlueprintType, so UHT refuses it in a callable signature; this mirrors it. */
USTRUCT(BlueprintType)
struct FBRMKLandscapeMeshSpec
{
	GENERATED_BODY()

	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "BRMK") UStaticMesh* Mesh = nullptr;
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "BRMK") FVector Scale = FVector(1.f, 1.f, 1.f);
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "BRMK") TEnumAsByte<ESplineMeshAxis::Type> ForwardAxis = ESplineMeshAxis::X;
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "BRMK") TEnumAsByte<ESplineMeshAxis::Type> UpAxis = ESplineMeshAxis::Z;
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "BRMK") bool bScaleToWidth = true;
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "BRMK") bool bCenterH = true;
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "BRMK") FVector2D CenterAdjust = FVector2D(0.f, 0.f);
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "BRMK") TArray<UMaterialInterface*> MaterialOverrides;
};

UCLASS()
class BRMKBRIDGE_API UBRMKLandscapeTools : public UBlueprintFunctionLibrary
{
	GENERATED_BODY()

public:
	/** Every ALandscapeProxy of the editor world (the landscape itself plus streaming proxies). */
	UFUNCTION(BlueprintCallable, Category = "BRMK|Landscape")
	static TArray<AActor*> FindLandscapeProxies();

	/** The proxy's spline component, created the editor's way when missing. */
	UFUNCTION(BlueprintCallable, Category = "BRMK|Landscape")
	static ULandscapeSplinesComponent* GetOrCreateSplinesComponent(ALandscapeProxy* Proxy);

	/**
	 * A polyline of WORLD points becomes control points and segments, built the
	 * way FLandscapeToolSplines::AddControlPoint / AddSegment do. HalfWidth,
	 * falloffs in cm. LayerName paints a weight layer only when a layer info
	 * object with that name is assigned on the landscape (HasLayerInfo).
	 * Returns the new control points, which Python may edit further through
	 * get/set_editor_property.
	 */
	UFUNCTION(BlueprintCallable, Category = "BRMK|Landscape")
	static TArray<ULandscapeSplineControlPoint*> AddSpline(ALandscapeProxy* Proxy, const TArray<FVector>& WorldPoints,
		const TArray<FBRMKLandscapeMeshSpec>& Meshes, float HalfWidth = 200.f, float SideFalloff = 200.f,
		float EndFalloff = 200.f, FName LayerName = NAME_None, bool bRaiseTerrain = true,
		bool bLowerTerrain = true, bool bClosedLoop = false, bool bUpdateCollision = true);

	UFUNCTION(BlueprintCallable, Category = "BRMK|Landscape")
	static TArray<ULandscapeSplineControlPoint*> GetControlPoints(ALandscapeProxy* Proxy);

	UFUNCTION(BlueprintCallable, Category = "BRMK|Landscape")
	static TArray<ULandscapeSplineSegment*> GetSegments(ALandscapeProxy* Proxy);

	UFUNCTION(BlueprintCallable, Category = "BRMK|Landscape")
	static int32 CountControlPoints(ALandscapeProxy* Proxy);

	UFUNCTION(BlueprintCallable, Category = "BRMK|Landscape")
	static int32 CountSegments(ALandscapeProxy* Proxy);

	/**
	 * Deletes EVERY control point and segment of the landscape, including the
	 * map's own roads (Raceway ships with 58 of them). Terrain already applied
	 * is NOT restored on a classic landscape. For your own splines use
	 * DeleteControlPoints with what AddSpline returned.
	 */
	UFUNCTION(BlueprintCallable, Category = "BRMK|Landscape")
	static int32 DeleteAllSplines(ALandscapeProxy* Proxy);

	/** Deletes just these control points and every segment attached to them. Returns objects removed. */
	UFUNCTION(BlueprintCallable, Category = "BRMK|Landscape")
	static int32 DeleteControlPoints(ALandscapeProxy* Proxy, const TArray<ULandscapeSplineControlPoint*>& Points);

	/**
	 * Bake the splines into the landscape. 0 = applied synchronously (classic
	 * landscape, one-way), 1 = queued into an edit layer (poll IsLandscapeUpToDate),
	 * negative = error: -2 no landscape info, -3 no splines, -4 no edit layer, -5 apply failed.
	 */
	UFUNCTION(BlueprintCallable, Category = "BRMK|Landscape")
	static int32 ApplySplines(ALandscapeProxy* Proxy, FName EditLayerName = NAME_None);

	UFUNCTION(BlueprintCallable, Category = "BRMK|Landscape")
	static bool HasLayersContent(ALandscapeProxy* Proxy);

	UFUNCTION(BlueprintCallable, Category = "BRMK|Landscape")
	static bool IsLandscapeUpToDate(ALandscapeProxy* Proxy);

	/** Edit layers only: find-or-create a layer and reserve it for splines so re-applies replace instead of accumulate. Returns its index or -1. */
	UFUNCTION(BlueprintCallable, Category = "BRMK|Landscape")
	static int32 EnsureSplinesReservedLayer(ALandscapeProxy* Proxy, FName LayerName = TEXT("Splines"));

	/** Whether a landscape layer info object named LayerName is assigned - required for weight painting. */
	UFUNCTION(BlueprintCallable, Category = "BRMK|Landscape")
	static bool HasLayerInfo(ALandscapeProxy* Proxy, FName LayerName);

	/** World Z of the landscape collision surface under WorldLocation.XY; false outside the landscape. Python returns the height, or None outside: z = L.get_height_at_location(proxy, v) */
	UFUNCTION(BlueprintCallable, Category = "BRMK|Landscape")
	static bool GetHeightAtLocation(ALandscapeProxy* Proxy, FVector WorldLocation, float& OutWorldZ);

	/** Show or hide the placeholder spline editor mesh on mesh-less segments. */
	UFUNCTION(BlueprintCallable, Category = "BRMK|Landscape")
	static void ShowSplineEditorMesh(ALandscapeProxy* Proxy, bool bShow);
};
