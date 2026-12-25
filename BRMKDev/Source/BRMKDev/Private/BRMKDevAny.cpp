// Any property, any function, any widget: by name, through reflection, so nothing depends on what the kit exposes to Python.
#include "BRMKDev.h"
#include "Internationalization/StringTable.h"
#include "Internationalization/StringTableCore.h"

#include "Editor.h"
#include "ScopedTransaction.h"
#include "Engine/World.h"
#include "Engine/Blueprint.h"
#include "Engine/SimpleConstructionScript.h"
#include "Engine/SCS_Node.h"
#include "GameFramework/Actor.h"
#include "Kismet2/BlueprintEditorUtils.h"
#include "UObject/UnrealType.h"
#include "UObject/Script.h"
#include "Blueprint/WidgetTree.h"
#include "Components/PanelWidget.h"
#include "Components/PanelSlot.h"
#include "Components/Widget.h"
#include "Dom/JsonObject.h"
#include "Policies/CondensedJsonPrintPolicy.h"
#include "Serialization/JsonReader.h"
#include "Serialization/JsonSerializer.h"

static FString ObjectText(const TSharedRef<FJsonObject>& Object)
{
	FString Out;
	auto Writer = TJsonWriterFactory<TCHAR, TCondensedJsonPrintPolicy<TCHAR>>::Create(&Out);
	FJsonSerializer::Serialize(Object, Writer);
	return Out;
}

static FString Bad(const FString& Why)
{
	TSharedRef<FJsonObject> R = MakeShared<FJsonObject>();
	R->SetStringField(TEXT("error"), Why);
	return ObjectText(R);
}

static FString Good(const FString& Value)
{
	TSharedRef<FJsonObject> R = MakeShared<FJsonObject>();
	R->SetStringField(TEXT("value"), Value);
	return ObjectText(R);
}

static FProperty* PropertyNamed(UStruct* Struct, const FString& Name)
{
	for (TFieldIterator<FProperty> It(Struct); It; ++It)
	{
		if (It->GetName().Equals(Name, ESearchCase::IgnoreCase) || It->GetAuthoredName().Equals(Name, ESearchCase::IgnoreCase)) { return *It; }
	}
	return nullptr;
}

struct FPlace
{
	UObject* Owner = nullptr;		// the object whose memory it is, after following object references
	FProperty* Member = nullptr;	// the owner's own property it lies in
	FProperty* Property = nullptr;
	void* Address = nullptr;
};

// "Mesh.RelativeLocation.X", "Items[2].Name"; follows structs, lists and object references
static bool Walk(UObject* Object, const FString& Path, FPlace& Out, FString& Error)
{
	TArray<FString> Parts;
	Path.ParseIntoArray(Parts, TEXT("."));
	UStruct* Struct = Object->GetClass();
	void* Base = Object;
	Out.Owner = Object;
	for (int32 i = 0; i < Parts.Num(); ++i)
	{
		FString Name = Parts[i], Index;
		const bool bIndexed = Name.Split(TEXT("["), &Name, &Index);
		FProperty* P = PropertyNamed(Struct, Name);
		if (P == nullptr) { Error = FString::Printf(TEXT("%s has no property %s"), *Struct->GetName(), *Name); return false; }
		if (Base == (void*)Out.Owner) { Out.Member = P; }
		void* Address = P->ContainerPtrToValuePtr<void>(Base);
		if (bIndexed)
		{
			FArrayProperty* A = CastField<FArrayProperty>(P);
			const int32 At = FCString::Atoi(*Index);
			if (A == nullptr) { Error = Name + TEXT(" is not a list"); return false; }
			FScriptArrayHelper List(A, Address);
			if (!List.IsValidIndex(At)) { Error = FString::Printf(TEXT("%s has %d entries"), *Name, List.Num()); return false; }
			Address = List.GetRawPtr(At);
			P = A->Inner;
		}
		Out.Property = P;
		Out.Address = Address;
		if (i + 1 == Parts.Num()) { return true; }
		if (FStructProperty* S = CastField<FStructProperty>(P)) { Struct = S->Struct; Base = Address; }
		else if (FObjectPropertyBase* O = CastField<FObjectPropertyBase>(P))
		{
			UObject* Next = O->GetObjectPropertyValue(Address);
			if (Next == nullptr) { Error = Name + TEXT(" is empty"); return false; }
			Out.Owner = Next; Struct = Next->GetClass(); Base = Next;
		}
		else { Error = Name + TEXT(" has nothing inside"); return false; }
	}
	Error = TEXT("no property named");
	return false;
}

static FString TextOf(FProperty* P, const void* Address, UObject* Owner)
{
	FString Text;
	P->ExportTextItem(Text, Address, nullptr, Owner, PPF_None);
	return Text;
}

FString UBRMKDev::Look(UObject* Object, const FString& Path, const FString& Filter, bool bAll, int32 Longest)
{
	if (Object == nullptr) { return Bad(TEXT("no such object")); }
	UStruct* Struct = Object->GetClass();
	const void* Base = Object;
	const void* Usual = Object->GetArchetype();
	if (Usual == Object || Usual == nullptr || ((UObject*)Usual)->GetClass() != Object->GetClass()) { Usual = nullptr; }
	UObject* Owner = Object;
	if (!Path.IsEmpty())
	{
		FPlace Place;
		FString Error;
		if (!Walk(Object, Path, Place, Error)) { return Bad(Error); }
		FObjectPropertyBase* O = CastField<FObjectPropertyBase>(Place.Property);
		UObject* Inner = O ? O->GetObjectPropertyValue(Place.Address) : nullptr;
		if (Inner == nullptr || (Filter.IsEmpty() && !bAll)) { return Good(TextOf(Place.Property, Place.Address, Place.Owner)); }
		return Look(Inner, TEXT(""), Filter, bAll, Longest);
	}
	TSharedRef<FJsonObject> R = MakeShared<FJsonObject>();
	for (TFieldIterator<FProperty> It(Struct); It; ++It)
	{
		if (!Filter.IsEmpty() && !It->GetName().Contains(Filter)) { continue; }
		if (It->HasAnyPropertyFlags(CPF_Deprecated)) { continue; }
		if (Filter.IsEmpty() && !bAll)
		{
			if (It->HasAnyPropertyFlags(CPF_Transient)) { continue; }
			if (Usual && It->Identical_InContainer(Base, Usual)) { continue; }		// only what differs from the default
		}
		FString Text = TextOf(*It, It->ContainerPtrToValuePtr<void>(Base), Owner);
		if (Text.Len() > Longest) { Text = Text.Left(Longest) + FString::Printf(TEXT("... (%d)"), Text.Len()); }
		R->SetStringField(It->GetAuthoredName(), Text);
	}
	return ObjectText(R);
}

FString UBRMKDev::Change(UObject* Object, const FString& Path, const FString& Value)
{
	if (Object == nullptr) { return Bad(TEXT("no such object")); }
	FPlace Place;
	FString Error;
	if (!Walk(Object, Path, Place, Error)) { return Bad(Error); }
	UWorld* World = Place.Owner->GetWorld();
	const bool bLive = World && World->IsGameWorld();
	if (!bLive && GEditor->IsPlaySessionInProgress()) { return Bad(TEXT("stop the play session first")); }
	// tried on a copy first: a value that cannot be read must not leave half of it behind
	void* Copy = FMemory::Malloc(Place.Property->GetSize(), Place.Property->GetMinAlignment());
	Place.Property->InitializeValue(Copy);
	Place.Property->CopyCompleteValue(Copy, Place.Address);
	const TCHAR* Rest = Place.Property->ImportText(*Value, Copy, PPF_None, Place.Owner);
	const bool bRead = Rest != nullptr && FString(Rest).TrimStartAndEnd().IsEmpty();
	if (bRead)
	{
		if (bLive) { Place.Property->CopyCompleteValue(Place.Address, Copy); }		// no editor events: they would rebuild a living actor
		else
		{
			const FScopedTransaction Step(FText::FromString(TEXT("BRMK Dev: change ") + Path));
			Place.Owner->SetFlags(RF_Transactional);
			Place.Owner->Modify();
			Place.Owner->PreEditChange(Place.Member);
			Place.Property->CopyCompleteValue(Place.Address, Copy);
			FPropertyChangedEvent Event(Place.Member, EPropertyChangeType::ValueSet);
			Place.Owner->PostEditChangeProperty(Event);
			Place.Owner->MarkPackageDirty();
		}
	}
	Place.Property->DestroyValue(Copy);
	FMemory::Free(Copy);
	if (!bRead) { return Bad(FString::Printf(TEXT("%s is a %s and cannot be '%s'; now: %s"), *Path, *Place.Property->GetCPPType(), *Value, *TextOf(Place.Property, Place.Address, Place.Owner).Left(300))); }
	if (!Walk(Object, Path, Place, Error)) { return Bad(TEXT("set, but gone afterwards: ") + Error); }		// the events may have rebuilt it
	return Good(TextOf(Place.Property, Place.Address, Place.Owner));
}

FString UBRMKDev::Invoke(UObject* Object, const FString& FunctionName, const FString& ArgsJson, UObject* WorldObject)
{
	if (Object == nullptr) { return Bad(TEXT("no such object")); }
	UFunction* Function = Object->FindFunction(*FunctionName);
	if (Function == nullptr) { return Bad(FString::Printf(TEXT("%s has no function %s"), *Object->GetClass()->GetName(), *FunctionName)); }
	TSharedPtr<FJsonObject> Args = MakeShared<FJsonObject>();
	if (!ArgsJson.IsEmpty() && !FJsonSerializer::Deserialize(TJsonReaderFactory<>::Create(ArgsJson), Args)) { return Bad(TEXT("args is not a JSON object")); }
	uint8* Memory = (uint8*)FMemory::Malloc(FMath::Max<int32>(Function->ParmsSize, 1), 16);
	FMemory::Memzero(Memory, FMath::Max<int32>(Function->ParmsSize, 1));
	FString Error;
	TSet<FString> Known;
	const FString WorldParam = Function->GetMetaData(TEXT("WorldContext"));
	for (TFieldIterator<FProperty> It(Function); It && It->HasAnyPropertyFlags(CPF_Parm); ++It)
	{
		It->InitializeValue_InContainer(Memory);
		if (It->HasAnyPropertyFlags(CPF_ReturnParm)) { continue; }
		Known.Add(It->GetName().ToLower());
		FString Text;
		if (!Args->TryGetStringField(It->GetName(), Text))
		{
			FObjectPropertyBase* O = CastField<FObjectPropertyBase>(*It);
			if (O && It->GetName() == WorldParam) { O->SetObjectPropertyValue_InContainer(Memory, WorldObject); continue; }
			if (!Function->HasMetaData(*(TEXT("CPP_Default_") + It->GetName()))) { continue; }
			Text = Function->GetMetaData(*(TEXT("CPP_Default_") + It->GetName()));
			if (Text.IsEmpty() || Text == TEXT("None")) { continue; }
			if (FStructProperty* S = CastField<FStructProperty>(*It)) { if (S->Struct->GetFName() == NAME_Vector || S->Struct->GetFName() == NAME_Rotator) { continue; } }
		}
		if (It->ImportText(*Text, It->ContainerPtrToValuePtr<void>(Memory), PPF_None, Object) == nullptr && Args->HasField(It->GetName())) { Error = FString::Printf(TEXT("%s is a %s and cannot be '%s'"), *It->GetName(), *It->GetCPPType(), *Text); }
	}
	for (const auto& Pair : Args->Values) { if (!Known.Contains(Pair.Key.ToLower())) { Error = FString::Printf(TEXT("%s takes no %s"), *FunctionName, *Pair.Key); } }
	TSharedRef<FJsonObject> R = MakeShared<FJsonObject>();
	if (Error.IsEmpty())
	{
		// in a running game network calls must travel (with the guard every RPC stays local)
		const UWorld* In = Object->GetWorld() ? Object->GetWorld() : WorldObject ? WorldObject->GetWorld() : nullptr;
		TGuardValue<bool> Guard(GAllowActorScriptExecutionInEditor, !(In && In->IsPlayInEditor()));
		Object->ProcessEvent(Function, Memory);
		for (TFieldIterator<FProperty> It(Function); It && It->HasAnyPropertyFlags(CPF_Parm); ++It)
		{
			if (!It->HasAnyPropertyFlags(CPF_OutParm) || It->HasAnyPropertyFlags(CPF_ConstParm)) { continue; }
			R->SetStringField(It->HasAnyPropertyFlags(CPF_ReturnParm) ? TEXT("value") : It->GetName(), TextOf(*It, It->ContainerPtrToValuePtr<void>(Memory), Object));
		}
	}
	for (TFieldIterator<FProperty> It(Function); It && It->HasAnyPropertyFlags(CPF_Parm); ++It) { It->DestroyValue_InContainer(Memory); }
	FMemory::Free(Memory);
	return Error.IsEmpty() ? ObjectText(R) : Bad(Error);
}

TArray<FString> UBRMKDev::ClassInfo(UClass* Class, const FString& Filter, bool bInherited)
{
	TArray<FString> Out;
	const EFieldIteratorFlags::SuperClassFlags Super = bInherited ? EFieldIteratorFlags::IncludeSuper : EFieldIteratorFlags::ExcludeSuper;
	for (TFieldIterator<UFunction> It(Class, Super); It; ++It)
	{
		if (!It->GetName().Contains(Filter)) { continue; }
		FString Line = It->GetName() + TEXT("("), Back;
		for (TFieldIterator<FProperty> P(*It); P && P->HasAnyPropertyFlags(CPF_Parm); ++P)
		{
			const FString One = P->GetCPPType() + TEXT(" ") + P->GetName();
			if (P->HasAnyPropertyFlags(CPF_ReturnParm)) { Back += TEXT(" -> ") + P->GetCPPType(); }
			else if (P->HasAnyPropertyFlags(CPF_OutParm) && !P->HasAnyPropertyFlags(CPF_ConstParm)) { Back += TEXT(" out ") + One; }
			else { Line += (Line.EndsWith(TEXT("(")) ? TEXT("") : TEXT(", ")) + One; }
		}
		Out.Add(Line + TEXT(")") + Back + (It->HasAnyFunctionFlags(FUNC_BlueprintPure) ? TEXT(" pure") : TEXT("")) + (It->HasAnyFunctionFlags(FUNC_BlueprintEvent) ? TEXT(" event") : TEXT("")) + TEXT("  @") + It->GetOuter()->GetName());
	}
	for (TFieldIterator<FProperty> It(Class, Super); It; ++It)
	{
		if (It->GetName().Contains(Filter)) { Out.Add(It->GetAuthoredName() + TEXT(": ") + It->GetCPPType() + TEXT("  @") + It->GetOwnerClass()->GetName()); }
	}
	return Out;
}

UClass* UBRMKDev::ClassNamed(const FString& Name)
{
	if (Name.Contains(TEXT("/"))) { return LoadObject<UClass>(nullptr, *Name); }
	UClass* C = FindObject<UClass>(ANY_PACKAGE, *Name);
	return C ? C : FindObject<UClass>(ANY_PACKAGE, *(Name + TEXT("_C")));
}

static UWidgetTree* TreeOf(UBlueprint* Blueprint)
{
	FObjectPropertyBase* P = Blueprint ? FindFProperty<FObjectPropertyBase>(Blueprint->GetClass(), TEXT("WidgetTree")) : nullptr;
	return P ? Cast<UWidgetTree>(P->GetObjectPropertyValue_InContainer(Blueprint)) : nullptr;
}

static UWidget* WidgetNamed(UWidgetTree* Tree, const FString& Name)
{
	return Tree ? FindObjectFast<UWidget>(Tree, *Name) : nullptr;
}

FString UBRMKDev::WidgetPut(UBlueprint* Blueprint, UClass* Class, const FString& Name, const FString& Parent, int32 Index)
{
	UWidgetTree* Tree = TreeOf(Blueprint);
	if (Tree == nullptr) { return Bad(TEXT("not a menu Blueprint")); }
	if (GEditor->IsPlaySessionInProgress()) { return Bad(TEXT("stop the play session first")); }
	UWidget* W = WidgetNamed(Tree, Name);
	UPanelWidget* To = Cast<UPanelWidget>(WidgetNamed(Tree, Parent));
	if (Parent.IsEmpty() ? Tree->RootWidget != nullptr : To == nullptr) { return Bad(TEXT("the parent must be a panel (canvas, box, overlay ...): ") + Parent); }
	if (W && Class) { return Bad(TEXT("that name is taken: ") + Name); }
	if (!W && (!Class || !Class->IsChildOf(UWidget::StaticClass()) || Class->HasAnyClassFlags(CLASS_Abstract))) { return Bad(TEXT("no such widget to move, and no widget class to make one")); }
	for (UPanelWidget* Up = To; Up; Up = Up->GetParent()) { if (Up == W) { return Bad(TEXT("cannot go into itself")); } }
	if (To && !To->CanHaveMultipleChildren() && To->GetChildrenCount() > 0 && To->GetChildAt(0) != W) { return Bad(Parent + TEXT(" holds only one part")); }
	const FScopedTransaction Step(FText::FromString(TEXT("BRMK Dev: menu part")));
	Blueprint->Modify();
	Tree->SetFlags(RF_Transactional);
	Tree->Modify();
	if (To) { To->SetFlags(RF_Transactional); To->Modify(); }
	if (W == nullptr) { W = NewObject<UWidget>(Tree, Class, *Name, RF_Transactional); }
	else { W->Modify(); if (W->GetParent()) { W->GetParent()->Modify(); W->GetParent()->RemoveChild(W); } }
	W->bIsVariable = true;
	if (To == nullptr) { Tree->RootWidget = W; }
	else if (Index >= 0 && Index < To->GetChildrenCount()) { To->InsertChildAt(Index, W); }
	else { To->AddChild(W); }
	FBlueprintEditorUtils::MarkBlueprintAsStructurallyModified(Blueprint);
	return Good(W->GetPathName());
}

FString UBRMKDev::WidgetDrop(UBlueprint* Blueprint, const FString& Name)
{
	if (USCS_Node* Node = Blueprint && Blueprint->SimpleConstructionScript ? Blueprint->SimpleConstructionScript->FindSCSNode(*Name) : nullptr)
	{
		if (GEditor->IsPlaySessionInProgress()) { return Bad(TEXT("stop the play session first")); }
		const FScopedTransaction Step(FText::FromString(TEXT("BRMK Dev: remove component")));
		Blueprint->Modify();
		Blueprint->SimpleConstructionScript->Modify();
		Node->Modify();
		Blueprint->SimpleConstructionScript->RemoveNodeAndPromoteChildren(Node);
		FBlueprintEditorUtils::MarkBlueprintAsStructurallyModified(Blueprint);
		return Good(TEXT("component removed"));
	}
	UWidgetTree* Tree = TreeOf(Blueprint);
	UWidget* W = WidgetNamed(Tree, Name);
	if (W == nullptr) { return Bad(TEXT("no such part: ") + Name); }
	if (GEditor->IsPlaySessionInProgress()) { return Bad(TEXT("stop the play session first")); }
	const FScopedTransaction Step(FText::FromString(TEXT("BRMK Dev: remove menu part")));
	Blueprint->Modify();
	Tree->SetFlags(RF_Transactional);
	Tree->Modify();
	TArray<UWidget*> Gone;
	UWidgetTree::GetChildWidgets(W, Gone);
	Gone.Add(W);
	if (W->GetParent()) { W->GetParent()->SetFlags(RF_Transactional); W->GetParent()->Modify(); W->GetParent()->RemoveChild(W); } else if (Tree->RootWidget == W) { Tree->RootWidget = nullptr; }
	for (UWidget* G : Gone) { G->Modify(); G->Rename(nullptr, GetTransientPackage(), REN_DontCreateRedirectors); }		// else the names stay taken
	FBlueprintEditorUtils::MarkBlueprintAsStructurallyModified(Blueprint);
	return Good(FString::Printf(TEXT("%d removed"), Gone.Num()));
}

// ------------------------------------------------------------------------------------------------ stock levels cannot be saved by accident
static bool GLevelLock = false;
static FCoreUObjectDelegates::FIsPackageOKToSaveDelegate GAskedBefore;

void UBRMKDev::LockStockLevels(bool bLock)
{
	if (GLevelLock == bLock) { return; }
	GLevelLock = bLock;
	if (!bLock) { FCoreUObjectDelegates::IsPackageOKToSaveDelegate = GAskedBefore; return; }
	GAskedBefore = FCoreUObjectDelegates::IsPackageOKToSaveDelegate;
	FCoreUObjectDelegates::IsPackageOKToSaveDelegate.BindLambda([](UPackage* Package, const FString& File, FOutputDevice* Out)
	{
		if (Package && File.EndsWith(TEXT(".umap")) && !File.Contains(TEXT("Autosaves")) && Package->GetName().StartsWith(TEXT("/Game/BrickRigs/")))
		{
			if (Out) { Out->Logf(ELogVerbosity::Error, TEXT("BRMK Dev keeps the game's own levels from being saved: %s. Save it as a new level, or have the lock taken off."), *Package->GetName()); }
			return false;
		}
		return !GAskedBefore.IsBound() || GAskedBefore.Execute(Package, File, Out);
	});
}

bool UBRMKDev::StockLevelsLocked() { return GLevelLock; }

bool UBRMKDev::TableText(UStringTable* Table, const FString& Key, const FString& Text)
{
	if (!Table || Key.IsEmpty()) return false;
	Table->Modify();
	Table->GetMutableStringTable()->SetSourceString(Key, Text);
	return true;
}
