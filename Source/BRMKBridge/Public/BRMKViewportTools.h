// BRMK Bridge - taking a picture of the editor viewport and measuring it,
// without the queue-and-hope loop.
//
// Why, measured on the FlatOut port in one session:
//
// AutomationLibrary.take_high_res_screenshot only ENQUEUES a request; the file
// appears some number of frames later, or never. Every measurement therefore
// costs: send the request, poll the filesystem until a file of plausible size
// shows up, sleep a little more in case it is still being written, then load it
// in another process to get numbers out. Around twenty-five of those round
// trips went into calibrating one material.
//
// The queue also has teeth:
//   * two requests in one call - the second silently cancels the first, so a
//     before/after pair cannot be taken in a single script;
//   * "Use Less CPU when in Background" on (the default) - frames stop, the
//     file never appears, and the call still reports success;
//   * a shot taken right after load_level catches unstreamed mips, so the
//     picture is blurry and the numbers are wrong with no sign of it.
//
// FViewport::ReadPixels is synchronous: it hands back the frame that is on
// screen right now. The capture returns before the next line of script runs,
// so there is nothing to poll and nothing to race.
//
// MeasureRegions exists because the numbers, not the picture, are usually the
// point. One readback answers several regions at once - subject and controls in
// the same frame under the same light, which is the only way a brightness
// comparison means anything.

#pragma once

#include "CoreMinimal.h"
#include "Kismet/BlueprintFunctionLibrary.h"
#include "BRMKViewportTools.generated.h"

UCLASS()
class BRMKBRIDGE_API UBRMKViewportTools : public UBlueprintFunctionLibrary
{
	GENERATED_BODY()

public:
	/**
	 * Size of the viewport that will be read, as "WIDTHxHEIGHT", or an empty
	 * string when there is no viewport to read. Cheap way to sanity-check the
	 * target before asking for pixels, and to turn fractions into pixel rects.
	 */
	UFUNCTION(BlueprintCallable, Category = "BRMK|Viewport")
	static FString GetViewportSize();

	/**
	 * Saves the current viewport frame to an absolute .png path.
	 *
	 * Synchronous: when this returns true the file is closed and complete.
	 * bRedrawFirst forces a fresh frame before reading, which is what you want
	 * after moving the camera or changing a material in the same script.
	 */
	UFUNCTION(BlueprintCallable, Category = "BRMK|Viewport")
	static bool CaptureToFile(const FString& AbsolutePngPath, bool bRedrawFirst = true);

	/**
	 * Luminance statistics for rectangles of the current frame, from one
	 * readback.
	 *
	 * Rects arrive flat, four ints per region (x0, y0, x1, y1): FIntRect is a
	 * plain struct, not a USTRUCT, so UnrealHeaderTool refuses it in a
	 * UFUNCTION signature and a flat array is the honest way through.
	 * A rect that falls outside the viewport is
	 * clipped, and one that ends up empty yields -1 in every output so the
	 * arrays stay index-aligned with the input. Luminance is Rec.709 on the
	 * displayed (already tonemapped) pixels, 0..255 - the same quantity a
	 * screenshot measured in numpy gives, so old numbers stay comparable.
	 *
	 * Returns the number of regions measured, or -1 if the frame could not be
	 * read.
	 */
	UFUNCTION(BlueprintCallable, Category = "BRMK|Viewport")
	static int32 MeasureRegions(const TArray<int32>& RectsX0Y0X1Y1, bool bRedrawFirst,
		TArray<float>& OutMean, TArray<float>& OutP10, TArray<float>& OutP50,
		TArray<float>& OutP90);

	/**
	 * Luminance statistics over the pixels where two captures differ by more
	 * than Threshold - the mask trick, done in the engine.
	 *
	 * Take the first frame with the subject hidden, the second with it shown;
	 * the differing pixels are the subject, and everything else is the control.
	 * Doing it here removes the two-files-and-numpy detour, and removes the
	 * trap that made three measurements in a row read as "no change": the mask
	 * must not be recomputed per variant, because a brighter subject spills
	 * past the threshold into more pixels and drags its own mean down.
	 * Pass the SAME PreviousFrame for every variant and the mask stays fixed.
	 *
	 * PreviousFramePath is a .png written earlier by CaptureToFile. Returns the
	 * number of pixels in the mask, or -1 on failure.
	 */
	UFUNCTION(BlueprintCallable, Category = "BRMK|Viewport")
	static int32 MeasureAgainst(const FString& PreviousFramePath, int32 Threshold,
		bool bRedrawFirst, TArray<float>& OutMaskStats, TArray<float>& OutRestStats);

	/**
	 * Starts Play In Editor, the same session the toolbar Play button starts,
	 * in a new window. Python in 4.27 can only start Simulate, which has no
	 * player controller, so HUD widgets and anything driven by the local player
	 * could not be tested from a script at all.
	 *
	 * The request is queued: the session begins on the next editor tick, so
	 * check for it from a LATER script call (EditorLevelLibrary.get_game_world).
	 * Does not check for a running session: do that first from Python.
	 */
	UFUNCTION(BlueprintCallable, Category = "BRMK|Viewport")
	static bool RequestPlayInEditor();

	/**
	 * Saves a top-level window whose title contains TitleSubstring (for PIE:
	 * "Preview") to an absolute .png path, with everything Slate draws in it:
	 * the 3D view AND the UMG widgets on top. CaptureToFile reads the scene
	 * viewport only, where UMG never appears.
	 *
	 * The window is found through Slate alone, never through UEngine or
	 * UGameViewportClient members, whose layouts the Mod Kit changed.
	 * OutSize is "WIDTHxHEIGHT" of the saved image, empty on failure.
	 */
	UFUNCTION(BlueprintCallable, Category = "BRMK|Viewport")
	static bool CaptureWindowToFile(const FString& TitleSubstring, const FString& AbsolutePngPath,
		FString& OutSize);
};
