#include "BRMKViewportTools.h"

#include "Editor.h"
#include "UnrealClient.h"
#include "ImageUtils.h"
#include "IImageWrapper.h"
#include "IImageWrapperModule.h"
#include "Modules/ModuleManager.h"
#include "Misc/FileHelper.h"
#include "Misc/Paths.h"
#include "PlayInEditorDataTypes.h"
#include "Framework/Application/SlateApplication.h"
#include "Widgets/SWindow.h"

DEFINE_LOG_CATEGORY_STATIC(LogBRMKViewport, Log, All);

// GetActiveViewport follows the mouse and is null whenever focus sits anywhere
// else - which, for a script driving the editor from another process, is
// always. The level viewport clients are the stable target, so they come first
// and the "active" one is only a fallback.
static FViewport* FindViewport()
{
	if (GEditor == nullptr)
	{
		return nullptr;
	}
	for (FEditorViewportClient* Client : GEditor->GetAllViewportClients())
	{
		if (Client != nullptr && Client->Viewport != nullptr
			&& Client->Viewport->GetSizeXY().X > 0)
		{
			return Client->Viewport;
		}
	}
	return GEditor->GetActiveViewport();
}

static bool ReadFrame(bool bRedrawFirst, TArray<FColor>& OutPixels,
	int32& OutWidth, int32& OutHeight)
{
	FViewport* Viewport = FindViewport();
	if (Viewport == nullptr)
	{
		return false;
	}
	if (bRedrawFirst)
	{
		// Without this the readback returns whatever was last drawn, which
		// after a camera move or a material edit in the same script is the
		// frame from before the change - a measurement of the old state
		// wearing the new state's label.
		GEditor->RedrawLevelEditingViewports(true);
		Viewport->Draw(false);
	}
	const FIntPoint Size = Viewport->GetSizeXY();
	OutWidth = Size.X;
	OutHeight = Size.Y;
	OutPixels.Reset();
	if (!Viewport->ReadPixels(OutPixels))
	{
		return false;
	}
	return OutPixels.Num() >= OutWidth * OutHeight && OutWidth > 0 && OutHeight > 0;
}

static FORCEINLINE float Luma(const FColor& C)
{
	// Rec.709 on the displayed, already tonemapped pixels - the same quantity
	// the numpy-on-a-screenshot measurements produced, so numbers taken before
	// this library stay comparable with numbers taken after it.
	return 0.2126f * C.R + 0.7152f * C.G + 0.0722f * C.B;
}

// The name is prefixed on purpose: the engine already has a `Stats` namespace,
// and a bare `Stats` gives C2365 redefinition.
static void BRMKStats(TArray<float>& Values, float& OutMean, float& OutP10,
	float& OutP50, float& OutP90)
{
	if (Values.Num() == 0)
	{
		OutMean = OutP10 = OutP50 = OutP90 = -1.0f;
		return;
	}
	double Sum = 0.0;
	for (float V : Values)
	{
		Sum += V;
	}
	OutMean = static_cast<float>(Sum / Values.Num());
	Values.Sort();
	const int32 Last = Values.Num() - 1;
	OutP10 = Values[FMath::Clamp(FMath::RoundToInt(0.10f * Last), 0, Last)];
	OutP50 = Values[FMath::Clamp(FMath::RoundToInt(0.50f * Last), 0, Last)];
	OutP90 = Values[FMath::Clamp(FMath::RoundToInt(0.90f * Last), 0, Last)];
}

FString UBRMKViewportTools::GetViewportSize()
{
	FViewport* Viewport = FindViewport();
	if (Viewport == nullptr)
	{
		return FString();
	}
	const FIntPoint Size = Viewport->GetSizeXY();
	return FString::Printf(TEXT("%dx%d"), Size.X, Size.Y);
}

bool UBRMKViewportTools::CaptureToFile(const FString& AbsolutePngPath, bool bRedrawFirst)
{
	TArray<FColor> Pixels;
	int32 Width = 0;
	int32 Height = 0;
	if (!ReadFrame(bRedrawFirst, Pixels, Width, Height))
	{
		UE_LOG(LogBRMKViewport, Warning, TEXT("no readable viewport"));
		return false;
	}
	// ReadPixels leaves alpha at whatever the scene wrote; a PNG saved with it
	// opens transparent in half the tools that would then be used to look at it.
	for (FColor& C : Pixels)
	{
		C.A = 255;
	}
	TArray<uint8> Png;
	FImageUtils::CompressImageArray(Width, Height, Pixels, Png);
	if (Png.Num() == 0)
	{
		return false;
	}
	return FFileHelper::SaveArrayToFile(Png, *AbsolutePngPath);
}

int32 UBRMKViewportTools::MeasureRegions(const TArray<int32>& RectsX0Y0X1Y1,
	bool bRedrawFirst, TArray<float>& OutMean, TArray<float>& OutP10,
	TArray<float>& OutP50, TArray<float>& OutP90)
{
	OutMean.Reset();
	OutP10.Reset();
	OutP50.Reset();
	OutP90.Reset();

	TArray<FColor> Pixels;
	int32 Width = 0;
	int32 Height = 0;
	if (!ReadFrame(bRedrawFirst, Pixels, Width, Height))
	{
		return -1;
	}

	const int32 Count = RectsX0Y0X1Y1.Num() / 4;
	TArray<float> Values;
	for (int32 i = 0; i < Count; ++i)
	{
		const int32 X0 = FMath::Clamp(RectsX0Y0X1Y1[i * 4 + 0], 0, Width);
		const int32 Y0 = FMath::Clamp(RectsX0Y0X1Y1[i * 4 + 1], 0, Height);
		const int32 X1 = FMath::Clamp(RectsX0Y0X1Y1[i * 4 + 2], 0, Width);
		const int32 Y1 = FMath::Clamp(RectsX0Y0X1Y1[i * 4 + 3], 0, Height);

		Values.Reset();
		Values.Reserve(FMath::Max(0, (X1 - X0) * (Y1 - Y0)));
		for (int32 Y = Y0; Y < Y1; ++Y)
		{
			for (int32 X = X0; X < X1; ++X)
			{
				Values.Add(Luma(Pixels[Y * Width + X]));
			}
		}
		float Mean, P10, P50, P90;
		BRMKStats(Values, Mean, P10, P50, P90);
		OutMean.Add(Mean);
		OutP10.Add(P10);
		OutP50.Add(P50);
		OutP90.Add(P90);
	}
	return Count;
}

// Decoding the earlier frame needs the image wrapper module; FImageUtils only
// compresses.
static bool LoadPng(const FString& Path, TArray<FColor>& OutPixels,
	int32& OutWidth, int32& OutHeight)
{
	TArray<uint8> Raw;
	if (!FFileHelper::LoadFileToArray(Raw, *Path))
	{
		return false;
	}
	IImageWrapperModule& Module =
		FModuleManager::LoadModuleChecked<IImageWrapperModule>(TEXT("ImageWrapper"));
	TSharedPtr<IImageWrapper> Wrapper = Module.CreateImageWrapper(EImageFormat::PNG);
	if (!Wrapper.IsValid() || !Wrapper->SetCompressed(Raw.GetData(), Raw.Num()))
	{
		return false;
	}
	TArray<uint8> Bgra;
	if (!Wrapper->GetRaw(ERGBFormat::BGRA, 8, Bgra))
	{
		return false;
	}
	OutWidth = Wrapper->GetWidth();
	OutHeight = Wrapper->GetHeight();
	const int32 Num = OutWidth * OutHeight;
	OutPixels.SetNumUninitialized(Num);
	for (int32 i = 0; i < Num; ++i)
	{
		OutPixels[i] = FColor(Bgra[i * 4 + 2], Bgra[i * 4 + 1], Bgra[i * 4 + 0], 255);
	}
	return true;
}

int32 UBRMKViewportTools::MeasureAgainst(const FString& PreviousFramePath,
	int32 Threshold, bool bRedrawFirst, TArray<float>& OutMaskStats,
	TArray<float>& OutRestStats)
{
	OutMaskStats.Reset();
	OutRestStats.Reset();

	TArray<FColor> Previous;
	int32 PrevW = 0;
	int32 PrevH = 0;
	if (!LoadPng(PreviousFramePath, Previous, PrevW, PrevH))
	{
		return -1;
	}
	TArray<FColor> Current;
	int32 Width = 0;
	int32 Height = 0;
	if (!ReadFrame(bRedrawFirst, Current, Width, Height))
	{
		return -1;
	}
	if (Width != PrevW || Height != PrevH)
	{
		// Comparing frames of different size would silently align the wrong
		// pixels; refusing is the only honest answer.
		UE_LOG(LogBRMKViewport, Warning,
			TEXT("frame size %dx%d does not match %dx%d in %s"),
			Width, Height, PrevW, PrevH, *PreviousFramePath);
		return -1;
	}

	TArray<float> Mask;
	TArray<float> Rest;
	const int32 Num = Width * Height;
	for (int32 i = 0; i < Num; ++i)
	{
		const FColor& A = Current[i];
		const FColor& B = Previous[i];
		const int32 Diff = FMath::Max3(
			FMath::Abs(static_cast<int32>(A.R) - static_cast<int32>(B.R)),
			FMath::Abs(static_cast<int32>(A.G) - static_cast<int32>(B.G)),
			FMath::Abs(static_cast<int32>(A.B) - static_cast<int32>(B.B)));
		if (Diff > Threshold)
		{
			Mask.Add(Luma(A));
		}
		else
		{
			Rest.Add(Luma(A));
		}
	}

	float Mean, P10, P50, P90;
	BRMKStats(Mask, Mean, P10, P50, P90);
	OutMaskStats = { Mean, P10, P50, P90 };
	BRMKStats(Rest, Mean, P10, P50, P90);
	OutRestStats = { Mean, P10, P50, P90 };
	return Mask.Num();
}

bool UBRMKViewportTools::RequestPlayInEditor()
{
	// Whether a session already runs is checked by the caller
	// (EditorLevelLibrary.get_game_world): PlayWorld and PlaySessionRequest are
	// UEditorEngine members, and member offsets are exactly what the Mod Kit's
	// changed engine classes make unsafe to read from this module.
	if (GEditor == nullptr)
	{
		return false;
	}
	// No DestinationSlateViewport: the engine opens a new window for the
	// session. Reaching a level viewport would need the LevelEditor module,
	// one more import library for a gain no test needs.
	FRequestPlaySessionParams Params;
	Params.WorldType = EPlaySessionWorldType::PlayInEditor;
	GEditor->RequestPlaySession(Params);
	return true;
}

bool UBRMKViewportTools::CaptureWindowToFile(const FString& TitleSubstring,
	const FString& AbsolutePngPath, FString& OutSize)
{
	OutSize.Reset();
	if (!FSlateApplication::IsInitialized())
	{
		return false;
	}
	FSlateApplication& Slate = FSlateApplication::Get();
	TSharedPtr<SWindow> Found;
	for (const TSharedRef<SWindow>& Window : Slate.GetTopLevelWindows())
	{
		if (Window->GetTitle().ToString().Contains(TitleSubstring))
		{
			Found = Window;
			break;
		}
	}
	if (!Found.IsValid())
	{
		UE_LOG(LogBRMKViewport, Warning, TEXT("no window titled *%s*"), *TitleSubstring);
		return false;
	}
	TArray<FColor> Pixels;
	FIntVector Size(0, 0, 0);
	if (!Slate.TakeScreenshot(Found.ToSharedRef(), Pixels, Size) || Size.X <= 0 || Size.Y <= 0
		|| Pixels.Num() < Size.X * Size.Y)
	{
		return false;
	}
	for (FColor& C : Pixels)
	{
		C.A = 255;
	}
	TArray<uint8> Png;
	FImageUtils::CompressImageArray(Size.X, Size.Y, Pixels, Png);
	if (Png.Num() == 0 || !FFileHelper::SaveArrayToFile(Png, *AbsolutePngPath))
	{
		return false;
	}
	OutSize = FString::Printf(TEXT("%dx%d"), Size.X, Size.Y);
	return true;
}
