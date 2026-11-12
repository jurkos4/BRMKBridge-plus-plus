// BRMK Bridge - UMG widget tree authoring exposed to Python.

#include "BRMKWidgetTools.h"

#include "Blueprint/WidgetTree.h"
#include "Components/CanvasPanel.h"
#include "Components/CanvasPanelSlot.h"
#include "Components/Image.h"
#include "Components/PanelWidget.h"
#include "Engine/Texture2D.h"
#include "Kismet2/BlueprintEditorUtils.h"
#include "Kismet2/KismetEditorUtilities.h"
#include "Materials/MaterialInterface.h"
#include "UObject/Package.h"
#include "WidgetBlueprint.h"

DEFINE_LOG_CATEGORY_STATIC(LogBRMKWidget, Log, All);

namespace
{
	UCanvasPanel* GetCanvasRoot(UWidgetBlueprint* WidgetBlueprint, bool bCreate)
	{
		if (WidgetBlueprint == nullptr || WidgetBlueprint->WidgetTree == nullptr)
		{
			return nullptr;
		}
		UWidgetTree* Tree = WidgetBlueprint->WidgetTree;
		if (UCanvasPanel* Root = Cast<UCanvasPanel>(Tree->RootWidget))
		{
			return Root;
		}
		if (Tree->RootWidget != nullptr || !bCreate)
		{
			return nullptr;
		}
		Tree->Modify();
		UCanvasPanel* Root = Tree->ConstructWidget<UCanvasPanel>(UCanvasPanel::StaticClass(), TEXT("RootCanvas"));
		Tree->RootWidget = Root;
		return Root;
	}

	void Recompile(UWidgetBlueprint* WidgetBlueprint)
	{
		FBlueprintEditorUtils::MarkBlueprintAsStructurallyModified(WidgetBlueprint);
		FKismetEditorUtilities::CompileBlueprint(WidgetBlueprint);
		WidgetBlueprint->MarkPackageDirty();
	}

	// Detaches a widget and moves it out of the tree's namespace, so a new one
	// can take its name. Class-qualified calls only (ABI rule 2 of the bridge).
	bool DropWidget(UWidgetTree* Tree, UWidget* Old)
	{
		if (Old == nullptr)
		{
			return false;
		}
		Tree->Modify();
		Old->Modify();
		if (UPanelWidget* Parent = Old->GetParent())
		{
			Parent->RemoveChild(Old);
		}
		if (Tree->RootWidget == Old)
		{
			Tree->RootWidget = nullptr;
		}
		Old->Rename(nullptr, GetTransientPackage(), REN_DontCreateRedirectors | REN_NonTransactional);
		return true;
	}
}

FString UBRMKWidgetTools::EnsureCanvasRoot(UWidgetBlueprint* WidgetBlueprint)
{
	const bool bHadRoot = WidgetBlueprint && WidgetBlueprint->WidgetTree && WidgetBlueprint->WidgetTree->RootWidget;
	UCanvasPanel* Root = GetCanvasRoot(WidgetBlueprint, true);
	if (Root == nullptr)
	{
		return FString();
	}
	if (!bHadRoot)
	{
		Recompile(WidgetBlueprint);
	}
	return Root->GetName();
}

bool UBRMKWidgetTools::AddImage(UWidgetBlueprint* WidgetBlueprint, FName Name, UObject* BrushResource,
	FVector2D AnchorMin, FVector2D AnchorMax, FVector2D Alignment,
	FVector2D Position, FVector2D Size, int32 ZOrder, bool bIsVariable)
{
	UCanvasPanel* Root = GetCanvasRoot(WidgetBlueprint, true);
	if (Root == nullptr || Name.IsNone())
	{
		UE_LOG(LogBRMKWidget, Warning, TEXT("AddImage: no canvas root or no name"));
		return false;
	}
	UWidgetTree* Tree = WidgetBlueprint->WidgetTree;
	WidgetBlueprint->Modify();
	DropWidget(Tree, Tree->FindWidget(Name));

	Tree->Modify();
	UImage* Image = Tree->ConstructWidget<UImage>(UImage::StaticClass(), Name);
	if (Image == nullptr)
	{
		return false;
	}
	Image->bIsVariable = bIsVariable;
	if (UMaterialInterface* Material = Cast<UMaterialInterface>(BrushResource))
	{
		Image->SetBrushFromMaterial(Material);
	}
	else if (UTexture2D* Texture = Cast<UTexture2D>(BrushResource))
	{
		Image->SetBrushFromTexture(Texture, false);
	}
	Image->SetBrushSize(Size);

	UCanvasPanelSlot* Slot = Root->AddChildToCanvas(Image);
	if (Slot == nullptr)
	{
		return false;
	}
	Slot->SetAnchors(FAnchors(AnchorMin.X, AnchorMin.Y, AnchorMax.X, AnchorMax.Y));
	Slot->SetAlignment(Alignment);
	Slot->SetPosition(Position);
	Slot->SetSize(Size);
	Slot->SetZOrder(ZOrder);

	Recompile(WidgetBlueprint);
	return Tree->FindWidget(Name) == Image;
}

UWidget* UBRMKWidgetTools::AddWidget(UWidgetBlueprint* WidgetBlueprint, UClass* WidgetClass, FName Name, FName ParentName,
	FVector2D AnchorMin, FVector2D AnchorMax, FVector2D Alignment,
	FVector2D Position, FVector2D Size, int32 ZOrder, bool bAutoSize, bool bIsVariable)
{
	if (WidgetClass == nullptr || !WidgetClass->IsChildOf(UWidget::StaticClass()) || WidgetClass->HasAnyClassFlags(CLASS_Abstract) || Name.IsNone())
	{
		UE_LOG(LogBRMKWidget, Warning, TEXT("AddWidget: no usable widget class or no name"));
		return nullptr;
	}
	UCanvasPanel* Root = GetCanvasRoot(WidgetBlueprint, true);
	if (Root == nullptr)
	{
		UE_LOG(LogBRMKWidget, Warning, TEXT("AddWidget: no canvas root"));
		return nullptr;
	}
	UWidgetTree* Tree = WidgetBlueprint->WidgetTree;
	UPanelWidget* Parent = Root;
	if (!ParentName.IsNone())
	{
		Parent = Cast<UPanelWidget>(Tree->FindWidget(ParentName));
		if (Parent == nullptr)
		{
			UE_LOG(LogBRMKWidget, Warning, TEXT("AddWidget: parent %s is not a panel in the tree"), *ParentName.ToString());
			return nullptr;
		}
	}
	WidgetBlueprint->Modify();
	DropWidget(Tree, Tree->FindWidget(Name));
	Tree->Modify();
	UWidget* Widget = Tree->ConstructWidget<UWidget>(WidgetClass, Name);
	if (Widget == nullptr)
	{
		return nullptr;
	}
	Widget->bIsVariable = bIsVariable;
	if (Parent == Root)
	{
		UCanvasPanelSlot* Slot = Root->AddChildToCanvas(Widget);
		if (Slot == nullptr)
		{
			return nullptr;
		}
		Slot->SetAnchors(FAnchors(AnchorMin.X, AnchorMin.Y, AnchorMax.X, AnchorMax.Y));
		Slot->SetAlignment(Alignment);
		Slot->SetPosition(Position);
		Slot->SetSize(Size);
		Slot->SetZOrder(ZOrder);
		Slot->SetAutoSize(bAutoSize);
	}
	else if (Parent->AddChild(Widget) == nullptr)
	{
		UE_LOG(LogBRMKWidget, Warning, TEXT("AddWidget: %s does not take more children"), *Parent->GetName());
		return nullptr;
	}
	Recompile(WidgetBlueprint);
	return Tree->FindWidget(Name);
}

UWidget* UBRMKWidgetTools::FindWidget(UWidgetBlueprint* WidgetBlueprint, FName Name)
{
	if (WidgetBlueprint == nullptr || WidgetBlueprint->WidgetTree == nullptr)
	{
		return nullptr;
	}
	return WidgetBlueprint->WidgetTree->FindWidget(Name);
}

bool UBRMKWidgetTools::SetCanvasSlot(UWidgetBlueprint* WidgetBlueprint, FName Name, FVector2D AnchorMin, FVector2D AnchorMax,
	FVector2D Alignment, FVector2D Position, FVector2D Size, int32 ZOrder, bool bAutoSize)
{
	UWidget* Widget = FindWidget(WidgetBlueprint, Name);
	UCanvasPanelSlot* Slot = Widget ? Cast<UCanvasPanelSlot>(Widget->Slot) : nullptr;
	if (Slot == nullptr)
	{
		return false;
	}
	WidgetBlueprint->Modify();
	Slot->Modify();
	Slot->SetAnchors(FAnchors(AnchorMin.X, AnchorMin.Y, AnchorMax.X, AnchorMax.Y));
	Slot->SetAlignment(Alignment);
	Slot->SetPosition(Position);
	Slot->SetSize(Size);
	Slot->SetZOrder(ZOrder);
	Slot->SetAutoSize(bAutoSize);
	Recompile(WidgetBlueprint);
	return true;
}

void UBRMKWidgetTools::RecompileWidgetBlueprint(UWidgetBlueprint* WidgetBlueprint)
{
	if (WidgetBlueprint != nullptr)
	{
		WidgetBlueprint->Modify();
		Recompile(WidgetBlueprint);
	}
}

bool UBRMKWidgetTools::RemoveWidget(UWidgetBlueprint* WidgetBlueprint, FName Name)
{
	if (WidgetBlueprint == nullptr || WidgetBlueprint->WidgetTree == nullptr)
	{
		return false;
	}
	WidgetBlueprint->Modify();
	const bool bRemoved = DropWidget(WidgetBlueprint->WidgetTree, WidgetBlueprint->WidgetTree->FindWidget(Name));
	if (bRemoved)
	{
		Recompile(WidgetBlueprint);
	}
	return bRemoved;
}

TArray<FString> UBRMKWidgetTools::DescribeWidgetTree(UWidgetBlueprint* WidgetBlueprint)
{
	TArray<FString> Out;
	if (WidgetBlueprint == nullptr || WidgetBlueprint->WidgetTree == nullptr)
	{
		return Out;
	}
	TArray<UWidget*> All;
	WidgetBlueprint->WidgetTree->GetAllWidgets(All);
	for (UWidget* W : All)
	{
		FString Line = FString::Printf(TEXT("%s|%s|%s"), *W->GetName(), *W->GetClass()->GetName(),
			W->GetParent() ? *W->GetParent()->GetName() : TEXT("-"));
		if (UCanvasPanelSlot* S = Cast<UCanvasPanelSlot>(W->Slot))
		{
			const FAnchors A = S->GetAnchors();
			const FVector2D Al = S->GetAlignment();
			const FVector2D P = S->GetPosition();
			const FVector2D Sz = S->GetSize();
			Line += FString::Printf(TEXT("|%g,%g,%g,%g|%g,%g|%g,%g|%g,%g|%d"),
				A.Minimum.X, A.Minimum.Y, A.Maximum.X, A.Maximum.Y, Al.X, Al.Y, P.X, P.Y, Sz.X, Sz.Y, S->GetZOrder());
		}
		if (UImage* I = Cast<UImage>(W))
		{
			UObject* Res = I->Brush.GetResourceObject();
			Line += FString::Printf(TEXT("|%s|var=%d"), Res ? *Res->GetPathName() : TEXT("None"), I->bIsVariable ? 1 : 0);
		}
		Out.Add(Line);
	}
	return Out;
}
