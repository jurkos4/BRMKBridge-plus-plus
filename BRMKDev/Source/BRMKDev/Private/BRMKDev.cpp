#include "BRMKDev.h"

#include "Editor.h"
#include "EdGraph/EdGraph.h"
#include "EdGraph/EdGraphNode.h"
#include "EdGraph/EdGraphPin.h"
#include "EdGraphSchema_K2.h"
#include "K2Node_CustomEvent.h"
#include "K2Node_CallFunction.h"
#include "K2Node_EditablePinBase.h"
#include "K2Node_AddPinInterface.h"
#include "Engine/Blueprint.h"
#include "Engine/BlueprintGeneratedClass.h"
#include "Engine/Engine.h"
#include "Engine/World.h"
#include "Engine/NetDriver.h"
#include "Engine/GameViewportClient.h"
#include "Engine/TextureRenderTarget2D.h"
#include "Kismet2/BlueprintEditorUtils.h"
#include "Kismet2/KismetEditorUtilities.h"
#include "Kismet2/CompilerResultsLog.h"
#include "Logging/TokenizedMessage.h"
#include "Settings/LevelEditorPlaySettings.h"
#include "PlayInEditorDataTypes.h"
#include "Framework/Application/SlateApplication.h"
#include "Widgets/SViewport.h"
#include "Widgets/SWindow.h"
#include "Framework/Application/SlateUser.h"
#include "Input/HittestGrid.h"
#include "Layout/WidgetPath.h"
#include "Slate/SObjectWidget.h"
#include "Blueprint/UserWidget.h"
#include "UObject/Script.h"
#include "UObject/Stack.h"
#include "UObject/UObjectGlobals.h"
#include "Kismet/GameplayStatics.h"
#include "ImageUtils.h"
#include "Misc/FileHelper.h"
#include "Dom/JsonObject.h"
#include "Policies/CondensedJsonPrintPolicy.h"
#include "Serialization/JsonReader.h"
#include "Serialization/JsonSerializer.h"

#include "Windows/AllowWindowsPlatformTypes.h"
#include "Windows/WindowsHWrapper.h"
#include "Windows/HideWindowsPlatformTypes.h"

typedef TSharedPtr<FJsonObject> FObj;
typedef TArray<TSharedPtr<FJsonValue>> FArr;

static FString ToText(const TSharedRef<FJsonObject>& Object)
{
	FString Out;
	TSharedRef<TJsonWriter<TCHAR, TCondensedJsonPrintPolicy<TCHAR>>> Writer = TJsonWriterFactory<TCHAR, TCondensedJsonPrintPolicy<TCHAR>>::Create(&Out);
	FJsonSerializer::Serialize(Object, Writer);
	return Out;
}

static FString Failure(const FString& Why)
{
	TSharedRef<FJsonObject> R = MakeShared<FJsonObject>();
	R->SetBoolField(TEXT("ok"), false);
	R->SetStringField(TEXT("error"), Why);
	return ToText(R);
}

static UEdGraph* FindGraphNamed(UBlueprint* BP, const FString& Name)
{
	TArray<UEdGraph*> Graphs;
	if (BP) { BP->GetAllGraphs(Graphs); }
	for (UEdGraph* G : Graphs) { if (G && G->GetName() == Name) { return G; } }
	return nullptr;
}

// a name given in this edit, a whole guid, or any start of one that only one node has
static UEdGraphNode* NodeNamed(const TMap<FString, UEdGraphNode*>& ByName, const FString& Id)
{
	if (UEdGraphNode* const* Exact = ByName.Find(Id)) { return *Exact; }
	UEdGraphNode* Hit = nullptr;
	if (Id.Len() >= 4) for (const auto& Pair : ByName)
	{
		if (Pair.Key.Len() == 32 && Pair.Key.StartsWith(Id)) { if (Hit) { return nullptr; } Hit = Pair.Value; }
	}
	return Hit;
}

static UEdGraphPin* FindPinNamed(UEdGraphNode* Node, const FString& Name, int32 Direction = -1)
{
	if (Node == nullptr) { return nullptr; }
	for (UEdGraphPin* P : Node->Pins)
	{
		if (P && P->PinName.ToString().Equals(Name, ESearchCase::IgnoreCase) && (Direction < 0 || P->Direction == Direction)) { return P; }
	}
	// "*" = the node's result; "then" / "execute" = its first run pin, whatever that one is called (loops, macros)
	const bool bRun = Name == TEXT("then") || Name == TEXT("execute");
	if (bRun || Name == TEXT("*")) for (UEdGraphPin* P : Node->Pins)
	{
		if (P && !P->bHidden && P->Direction == (Name == TEXT("execute") ? EGPD_Input : EGPD_Output) && (P->PinType.PinCategory == UEdGraphSchema_K2::PC_Exec) == bRun && P->PinType.PinCategory != UEdGraphSchema_K2::PC_Delegate) { return P; }
	}
	return nullptr;
}

static TSharedRef<FJsonObject> NodeJson(UEdGraphNode* N)
{
	TSharedRef<FJsonObject> J = MakeShared<FJsonObject>();
	J->SetStringField(TEXT("id"), N->NodeGuid.ToString());
	J->SetStringField(TEXT("class"), N->GetClass()->GetName());
	J->SetStringField(TEXT("title"), N->GetNodeTitle(ENodeTitleType::ListView).ToString());
	J->SetNumberField(TEXT("x"), N->NodePosX);
	J->SetNumberField(TEXT("y"), N->NodePosY);
	if (!N->ErrorMsg.IsEmpty()) { J->SetStringField(TEXT("error"), N->ErrorMsg); }
	FArr Pins;
	for (UEdGraphPin* P : N->Pins)
	{
		if (P == nullptr || P->ParentPin != nullptr) { continue; }
		TSharedRef<FJsonObject> Q = MakeShared<FJsonObject>();
		Q->SetStringField(TEXT("name"), P->PinName.ToString());
		Q->SetStringField(TEXT("dir"), P->Direction == EGPD_Input ? TEXT("in") : TEXT("out"));
		Q->SetStringField(TEXT("type"), UEdGraphSchema_K2::TypeToText(P->PinType).ToString());
		const FString Value = P->DefaultObject ? P->DefaultObject->GetPathName() : (P->DefaultValue.IsEmpty() ? P->DefaultTextValue.ToString() : P->DefaultValue);
		if (!Value.IsEmpty()) { Q->SetStringField(TEXT("value"), Value); }
		if (P->bHidden) { Q->SetBoolField(TEXT("hidden"), true); }
		if (P->bOrphanedPin) { Q->SetBoolField(TEXT("orphaned"), true); }
		FArr Links;
		for (UEdGraphPin* L : P->LinkedTo)
		{
			if (L && L->GetOwningNodeUnchecked()) { Links.Add(MakeShared<FJsonValueString>(L->GetOwningNode()->NodeGuid.ToString() + TEXT(".") + L->PinName.ToString())); }
		}
		if (Links.Num()) { Q->SetArrayField(TEXT("links"), Links); }
		Pins.Add(MakeShared<FJsonValueObject>(Q));
	}
	J->SetArrayField(TEXT("pins"), Pins);
	return J;
}

FString UBRMKDev::ReadGraph(UBlueprint* Blueprint, const FString& GraphName, const FString& Filter, const FString& Near, int32 Depth)
{
	UEdGraph* Graph = FindGraphNamed(Blueprint, GraphName);
	if (Graph == nullptr) { return Failure(TEXT("no such graph: ") + GraphName); }
	TSet<UEdGraphNode*> Keep;
	if (!Near.IsEmpty())
	{
		TArray<UEdGraphNode*> Edge;
		for (UEdGraphNode* N : Graph->Nodes) { if (N && N->NodeGuid.ToString().StartsWith(Near)) { Edge.Add(N); Keep.Add(N); } }
		if (!Edge.Num()) { return Failure(TEXT("no such node: ") + Near); }
		for (int32 i = 0; i < Depth; ++i)
		{
			TArray<UEdGraphNode*> Next;
			for (UEdGraphNode* N : Edge) for (UEdGraphPin* P : N->Pins) for (UEdGraphPin* L : P->LinkedTo)
			{
				UEdGraphNode* O = L ? L->GetOwningNodeUnchecked() : nullptr;
				if (O && !Keep.Contains(O)) { Keep.Add(O); Next.Add(O); }
			}
			Edge = Next;
		}
	}
	FArr Nodes;
	for (UEdGraphNode* N : Graph->Nodes)
	{
		if (N == nullptr || (!Near.IsEmpty() && !Keep.Contains(N))) { continue; }
		if (!Filter.IsEmpty() && !N->GetNodeTitle(ENodeTitleType::ListView).ToString().Contains(Filter) && !N->GetClass()->GetName().Contains(Filter)) { continue; }
		Nodes.Add(MakeShared<FJsonValueObject>(NodeJson(N)));
	}
	TSharedRef<FJsonObject> R = MakeShared<FJsonObject>();
	R->SetBoolField(TEXT("ok"), true);
	R->SetNumberField(TEXT("nodes_in_graph"), Graph->Nodes.Num());
	R->SetArrayField(TEXT("nodes"), Nodes);
	return ToText(R);
}

// ------------------------------------------------------------------------------------------------ edits

static UEdGraphNode* AddNode(UBlueprint* BP, UEdGraph* Graph, const FObj& Op, FString& Error)
{
	const FString ClassName = Op->GetStringField(TEXT("node"));
	UClass* Class = ClassName.Contains(TEXT("/")) ? LoadObject<UClass>(nullptr, *ClassName) : FindObject<UClass>(ANY_PACKAGE, *ClassName);
	if (Class == nullptr || !Class->IsChildOf(UEdGraphNode::StaticClass()) || Class->HasAnyClassFlags(CLASS_Abstract)) { Error = TEXT("no such node class: ") + ClassName; return nullptr; }
	UEdGraphNode* N = NewObject<UEdGraphNode>(Graph, Class, NAME_None, RF_Transactional);
	const FObj* Props = nullptr;
	if (Op->TryGetObjectField(TEXT("props"), Props))
	{
		for (const auto& Pair : (*Props)->Values)
		{
			FProperty* Prop = FindFProperty<FProperty>(Class, *Pair.Key);
			if (Prop == nullptr) { Error = ClassName + TEXT(" has no property ") + Pair.Key; return nullptr; }
			if (Prop->ImportText(*Pair.Value->AsString(), Prop->ContainerPtrToValuePtr<void>(N), 0, N) == nullptr) { Error = TEXT("cannot read the value of ") + Pair.Key; return nullptr; }
		}
	}
	N->CreateNewGuid();
	double X = 0, Y = 0;
	Op->TryGetNumberField(TEXT("x"), X);
	Op->TryGetNumberField(TEXT("y"), Y);
	N->NodePosX = X;
	N->NodePosY = Y;
	if (UK2Node_CallFunction* Call = Cast<UK2Node_CallFunction>(N))
	{
		UFunction* Function = Call->GetTargetFunction();
		if (Function == nullptr && Call->FunctionReference.IsSelfContext())
		{
			FBlueprintEditorUtils::MarkBlueprintAsStructurallyModified(FBlueprintEditorUtils::FindBlueprintForGraph(Graph));		// an event added earlier in this same edit
			Function = Call->GetTargetFunction();
		}
		if (Function == nullptr) { Error = TEXT("no such function: ") + Call->FunctionReference.GetMemberName().ToString(); return nullptr; }
		Call->SetFromFunction(Function);		// pure / const flags come from here
	}
	if (Cast<UK2Node_CustomEvent>(N) && !N->CanPasteHere(Graph))
	{
		FBlueprintEditorUtils::MarkBlueprintAsStructurallyModified(BP);		// the class still knows the name of an event deleted in this same edit
	}
	if (!N->CanPasteHere(Graph)) { Error = ClassName + TEXT(" is not allowed in this graph (or this event is already there)"); return nullptr; }
	Graph->Modify();
	Graph->AddNode(N, false, false);
	N->PostPlacedNewNode();
	N->AllocateDefaultPins();
	const FArr* UserPins = nullptr;
	if (Op->TryGetArrayField(TEXT("params"), UserPins))
	{
		UK2Node_EditablePinBase* Editable = Cast<UK2Node_EditablePinBase>(N);
		if (Editable == nullptr) { Error = ClassName + TEXT(" takes no params"); return nullptr; }
		for (const TSharedPtr<FJsonValue>& V : *UserPins)
		{
			const FObj P = V->AsObject();
			FEdGraphPinType Type;
			FString Sub, Container;
			Type.PinCategory = *P->GetStringField(TEXT("type"));
			if (P->TryGetStringField(TEXT("of"), Sub)) { Type.PinSubCategoryObject = LoadObject<UObject>(nullptr, *Sub); if (!Type.PinSubCategoryObject.IsValid()) { Error = TEXT("not found: ") + Sub; return nullptr; } }
			bool bArray = false;
			if (P->TryGetBoolField(TEXT("array"), bArray) && bArray) { Type.ContainerType = EPinContainerType::Array; }
			Editable->CreateUserDefinedPin(*P->GetStringField(TEXT("name")), Type, EGPD_Output);
		}
	}
	return N;
}

FString UBRMKDev::EditGraph(UBlueprint* Blueprint, const FString& GraphName, const FString& OpsJson)
{
	UEdGraph* Graph = FindGraphNamed(Blueprint, GraphName);
	if (Graph == nullptr) { return Failure(TEXT("no such graph: ") + GraphName); }
	if (GEditor->IsPlaySessionInProgress()) { return Failure(TEXT("stop the play session first")); }
	FArr Ops;
	if (!FJsonSerializer::Deserialize(TJsonReaderFactory<>::Create(OpsJson), Ops)) { return Failure(TEXT("ops is not a JSON list")); }

	const UEdGraphSchema* Schema = Graph->GetSchema();
	TMap<FString, UEdGraphNode*> ByName;
	for (UEdGraphNode* N : Graph->Nodes) { if (N) { ByName.Add(N->NodeGuid.ToString(), N); } }
	TSharedRef<FJsonObject> Made = MakeShared<FJsonObject>();
	FString Error;
	int32 Step = 0;
	int32 Current = 0;

	GEditor->BeginTransaction(FText::FromString(TEXT("BRMK Dev: edit graph")));
	Blueprint->Modify();
	Graph->Modify();
	for (; Step < Ops.Num() && Error.IsEmpty(); ++Step)
	{
		Current = Step;
		const FObj* Got = nullptr;
		if (!Ops[Step]->TryGetObject(Got)) { Error = TEXT("not an object"); break; }
		const FObj Op = *Got;
		FString Kind, Id, PinName;
		Op->TryGetStringField(TEXT("op"), Kind);
		Op->TryGetStringField(TEXT("id"), Id);
		Op->TryGetStringField(TEXT("pin"), PinName);
		if (Kind == TEXT("add"))
		{
			UEdGraphNode* N = AddNode(Blueprint, Graph, Op, Error);
			if (N && Error.IsEmpty()) { ByName.Add(Id.IsEmpty() ? N->NodeGuid.ToString() : Id, N); Made->SetStringField(Id.IsEmpty() ? N->NodeGuid.ToString() : Id, N->NodeGuid.ToString()); }
			continue;
		}
		if (Kind == TEXT("connect"))
		{
			FString From, To, ANode, APin, BNode, BPin;
			Op->TryGetStringField(TEXT("from"), From);
			Op->TryGetStringField(TEXT("to"), To);
			if (!From.Split(TEXT("."), &ANode, &APin) || !To.Split(TEXT("."), &BNode, &BPin)) { Error = TEXT("from and to are 'node.pin'"); break; }
			UEdGraphPin* A = FindPinNamed(NodeNamed(ByName, ANode), APin, EGPD_Output);
			UEdGraphPin* B = FindPinNamed(NodeNamed(ByName, BNode), BPin, EGPD_Input);
			if (A == nullptr || B == nullptr) { Error = FString::Printf(TEXT("no %s pin %s"), A ? TEXT("input") : TEXT("output"), A ? *To : *From); break; }
			const FPinConnectionResponse Answer = Schema->CanCreateConnection(A, B);
			A->GetOwningNode()->Modify();
			B->GetOwningNode()->Modify();
			if (!Schema->TryCreateConnection(A, B)) { Error = Answer.Message.ToString(); }
			continue;
		}
		UEdGraphNode* N = NodeNamed(ByName, Id);
		if (N == nullptr) { Error = TEXT("no such node: ") + Id; break; }
		N->Modify();
		if (Kind == TEXT("delete")) { FBlueprintEditorUtils::RemoveNode(Blueprint, N, true); ByName.Remove(ByName.Contains(Id) ? Id : N->NodeGuid.ToString()); }
		else if (Kind == TEXT("move")) { N->NodePosX = Op->GetNumberField(TEXT("x")); N->NodePosY = Op->GetNumberField(TEXT("y")); }
		else if (Kind == TEXT("refresh")) { N->ReconstructNode(); }
		else if (Kind == TEXT("add_pin"))
		{
			IK2Node_AddPinInterface* Adder = Cast<IK2Node_AddPinInterface>(N);
			if (Adder == nullptr) { Error = TEXT("this node takes no more pins"); } else { Adder->AddInputPin(); }
		}
		else if (Kind == TEXT("break") || Kind == TEXT("set"))
		{
			UEdGraphPin* P = FindPinNamed(N, PinName);
			if (P == nullptr) { Error = TEXT("no such pin: ") + PinName; break; }
			if (Kind == TEXT("break")) { Schema->BreakPinLinks(*P, true); continue; }
			const FString Value = Op->GetStringField(TEXT("value"));
			const FName Cat = P->PinType.PinCategory;
			if (Cat == UEdGraphSchema_K2::PC_Object || Cat == UEdGraphSchema_K2::PC_Class || Cat == UEdGraphSchema_K2::PC_Interface)
			{
				UObject* Object = Value.IsEmpty() ? nullptr : LoadObject<UObject>(nullptr, *Value);
				if (Object == nullptr && !Value.IsEmpty()) { Error = TEXT("not found: ") + Value; break; }
				Schema->TrySetDefaultObject(*P, Object);
				if (P->DefaultObject != Object) { Error = Value + TEXT(" does not fit this pin"); }
			}
			else if (Cat == UEdGraphSchema_K2::PC_Text) { Schema->TrySetDefaultText(*P, FText::FromString(Value)); }
			else
			{
				const UEdGraphSchema_K2* K2 = GetDefault<UEdGraphSchema_K2>();
				Error = K2->IsPinDefaultValid(P, Value, nullptr, FText::GetEmpty());
				if (Error.IsEmpty()) { Schema->TrySetDefaultValue(*P, Value); }
			}
		}
		else { Error = TEXT("unknown op: ") + Kind; }
	}
	GEditor->EndTransaction();
	if (!Error.IsEmpty())
	{
		GEditor->UndoTransaction(false);
		TSharedRef<FJsonObject> R = MakeShared<FJsonObject>();
		R->SetBoolField(TEXT("ok"), false);
		R->SetStringField(TEXT("error"), Error);
		R->SetNumberField(TEXT("failed_op"), Current);
		R->SetStringField(TEXT("note"), TEXT("nothing was changed"));
		return ToText(R);
	}
	FBlueprintEditorUtils::MarkBlueprintAsStructurallyModified(Blueprint);
	TSharedRef<FJsonObject> R = MakeShared<FJsonObject>();
	R->SetBoolField(TEXT("ok"), true);
	R->SetNumberField(TEXT("applied"), Ops.Num());
	R->SetObjectField(TEXT("made"), Made);
	return ToText(R);
}

FString UBRMKDev::Compile(UBlueprint* Blueprint)
{
	if (Blueprint == nullptr) { return Failure(TEXT("no blueprint")); }
	if (GEditor->IsPlaySessionInProgress()) { return Failure(TEXT("stop the play session first")); }
	FCompilerResultsLog Log;
	FKismetEditorUtilities::CompileBlueprint(Blueprint, EBlueprintCompileOptions::None, &Log);
	FArr Messages;
	TSet<FString> Seen;
	for (const TSharedRef<FTokenizedMessage>& M : Log.Messages) 
	{
		const FString Text = M->ToText().ToString();
		if (M->GetSeverity() <= EMessageSeverity::Warning && !Seen.Contains(Text)) { Seen.Add(Text); Messages.Add(MakeShared<FJsonValueString>(Text)); }
	}
	FArr Bad;
	TArray<UEdGraph*> Graphs;
	Blueprint->GetAllGraphs(Graphs);
	for (UEdGraph* G : Graphs) for (UEdGraphNode* N : G->Nodes)
	{
		if (N && N->bHasCompilerMessage && !N->ErrorMsg.IsEmpty())
		{
			TSharedRef<FJsonObject> B = MakeShared<FJsonObject>();
			B->SetStringField(TEXT("graph"), G->GetName());
			B->SetStringField(TEXT("id"), N->NodeGuid.ToString());
			B->SetStringField(TEXT("title"), N->GetNodeTitle(ENodeTitleType::ListView).ToString());
			B->SetStringField(TEXT("message"), N->ErrorMsg);
			Bad.Add(MakeShared<FJsonValueObject>(B));
		}
	}
	TSharedRef<FJsonObject> R = MakeShared<FJsonObject>();
	R->SetBoolField(TEXT("ok"), Blueprint->Status != EBlueprintStatus::BS_Error);
	R->SetNumberField(TEXT("status"), (int32)Blueprint->Status);
	R->SetArrayField(TEXT("messages"), Messages);
	R->SetArrayField(TEXT("nodes"), Bad);
	return ToText(R);
}

// ------------------------------------------------------------------------------------------------ trace

struct FTraceKey
{
	UFunction* Function;
	int32 Offset;
	bool operator==(const FTraceKey& O) const { return Function == O.Function && Offset == O.Offset; }
	friend uint32 GetTypeHash(const FTraceKey& K) { return HashCombine(::GetTypeHash(K.Function), ::GetTypeHash(K.Offset)); }
};
static TWeakObjectPtr<UBlueprint> TraceBP;
static TSet<FGuid> TraceWatch;
static int32 TraceSamples = 0;
static TMap<FTraceKey, TMap<FString, int32>> TraceHits;		// per object, so each player's copy is counted apart
static TArray<TSharedPtr<FJsonValue>> TraceValues;
static FDelegateHandle TraceHandle;
static bool bInTrace = false;

static void OnTrace(const UObject* Object, const FFrame& Stack, const FBlueprintExceptionInfo& Info)
{
	if (Info.GetType() != EBlueprintExceptionType::Tracepoint || bInTrace || !IsInGameThread() || Object == nullptr || !TraceBP.IsValid()) { return; }
	UBlueprintGeneratedClass* Class = Cast<UBlueprintGeneratedClass>(TraceBP->GeneratedClass);
	if (Class == nullptr || Stack.Node == nullptr || Stack.Node->GetOuter() != Class) { return; }
	TGuardValue<bool> Guard(bInTrace, true);
	const int32 Offset = (int32)(Stack.Code - Stack.Node->Script.GetData()) - 1;
	const UWorld* World = Object->GetWorld();
	const FString Who = (World ? FString::FromInt(World->GetOutermost()->PIEInstanceID) : FString(TEXT("-"))) + TEXT(":") + Object->GetName();
	TraceHits.FindOrAdd(FTraceKey{Stack.Node, Offset}).FindOrAdd(Who)++;
	if (TraceWatch.Num() == 0) { return; }
	UEdGraphNode* Node = Class->GetDebugData().FindSourceNodeFromCodeLocation(Stack.Node, Offset, true);
	if (Node == nullptr || !TraceWatch.Contains(Node->NodeGuid)) { return; }
	TSharedRef<FJsonObject> S = MakeShared<FJsonObject>();
	S->SetStringField(TEXT("id"), Node->NodeGuid.ToString());
	S->SetStringField(TEXT("who"), Who);
	S->SetNumberField(TEXT("time"), World ? World->GetTimeSeconds() : 0.f);
	for (UEdGraphPin* P : Node->Pins)
	{
		if (P == nullptr || P->PinType.PinCategory == UEdGraphSchema_K2::PC_Exec) { continue; }
		if (P->Direction == EGPD_Input && P->LinkedTo.Num() == 0) { continue; }
		FProperty* Prop = Class->GetDebugData().FindClassPropertyForPin(P->Direction == EGPD_Input ? P->LinkedTo[0] : P);
		if (Prop == nullptr) { continue; }
		const void* Base = Prop->GetOwnerStruct() == Stack.Node ? (const void*)Stack.Locals : (Prop->GetOwnerClass() && Object->IsA(Prop->GetOwnerClass()) ? (const void*)Object : nullptr);
		if (Base == nullptr) { continue; }
		FString Text;
		Prop->ExportText_InContainer(0, Text, Base, Base, nullptr, PPF_None);
		S->SetStringField(P->PinName.ToString(), Text.Left(200));
	}
	TraceValues.Add(MakeShared<FJsonValueObject>(S));
	if (TraceValues.Num() > TraceSamples) { TraceValues.RemoveAt(0); }
}

bool UBRMKDev::TraceStart(UBlueprint* Blueprint, const TArray<FString>& Watch, int32 Samples)
{
	if (Blueprint == nullptr) { return false; }
	TraceRead(true);
	TraceHits.Empty();
	TraceValues.Empty();
	TraceWatch.Empty();
	for (const FString& W : Watch) { FGuid G; if (!FGuid::Parse(W, G)) { return false; } TraceWatch.Add(G); }
	TraceSamples = FMath::Clamp(Samples, 1, 500);
	TraceBP = Blueprint;
	TraceHandle = FBlueprintCoreDelegates::OnScriptException.AddStatic(&OnTrace);
	return true;
}

FString UBRMKDev::TraceRead(bool bStop)
{
	if (bStop && TraceHandle.IsValid()) { FBlueprintCoreDelegates::OnScriptException.Remove(TraceHandle); TraceHandle.Reset(); }
	UBlueprintGeneratedClass* Class = TraceBP.IsValid() ? Cast<UBlueprintGeneratedClass>(TraceBP->GeneratedClass) : nullptr;
	if (Class == nullptr) { return Failure(TEXT("no trace")); }
	TMap<UEdGraphNode*, TMap<FString, int32>> ByNode;
	for (const auto& Hit : TraceHits)
	{
		UEdGraphNode* N = Class->GetDebugData().FindSourceNodeFromCodeLocation(Hit.Key.Function, Hit.Key.Offset, true);
		if (N) for (const auto& Who : Hit.Value) { int32& C = ByNode.FindOrAdd(N).FindOrAdd(Who.Key); C = FMath::Max(C, Who.Value); }
	}
	FArr Nodes;
	for (const auto& It : ByNode)
	{
		TSharedRef<FJsonObject> J = MakeShared<FJsonObject>();
		J->SetStringField(TEXT("id"), It.Key->NodeGuid.ToString());
		J->SetStringField(TEXT("graph"), It.Key->GetGraph()->GetName());
		J->SetStringField(TEXT("title"), It.Key->GetNodeTitle(ENodeTitleType::ListView).ToString());
		TSharedRef<FJsonObject> Runs = MakeShared<FJsonObject>();
		for (const auto& Who : It.Value) { Runs->SetNumberField(Who.Key, Who.Value); }
		J->SetObjectField(TEXT("runs"), Runs);
		Nodes.Add(MakeShared<FJsonValueObject>(J));
	}
	TSharedRef<FJsonObject> R = MakeShared<FJsonObject>();
	R->SetBoolField(TEXT("ok"), true);
	R->SetBoolField(TEXT("running"), TraceHandle.IsValid());
	R->SetArrayField(TEXT("nodes"), Nodes);
	R->SetArrayField(TEXT("values"), TraceValues);
	return ToText(R);
}

// ------------------------------------------------------------------------------------------------ play sessions

// A play session "restores" a mouse position it never had (-1,-1) and so throws the real mouse into the top left corner, even while the user is in
// another program. While this editor is not the active program Slate gets a stand-in; Slate itself takes the real one back as soon as it moves over our windows.
// Slate's own IsActive() is wrong until this editor has been in front once
static bool InFront()
{
	::DWORD Process = 0;
	::GetWindowThreadProcessId(::GetForegroundWindow(), &Process);
	return Process == FPlatformProcess::GetCurrentProcessId();
}

static void SpareMouse()
{
	if (FSlateApplication::IsInitialized() && !InFront())
	{
		FSlateApplication::Get().UsePlatformCursorForCursorUser(false);
	}
}

static void WatchMouse()
{
	static bool bWatching = false;
	if (bWatching || !FSlateApplication::IsInitialized()) { return; }
	bWatching = true;
	FSlateApplication::Get().OnPreTick().AddLambda([](float) { if (GEditor && GEditor->IsPlaySessionInProgress()) { SpareMouse(); } });
	FEditorDelegates::PreBeginPIE.AddLambda([](bool) { SpareMouse(); });
}

bool UBRMKDev::PlayStart(int32 Players, int32 Mode, int32 Width, int32 Height)
{
	if (GEditor == nullptr || GEditor->IsPlaySessionInProgress()) { return false; }
	// a copy: the user's own settings (and the ini the cooker compares) stay as they are
	ULevelEditorPlaySettings* Settings = DuplicateObject<ULevelEditorPlaySettings>(GetDefault<ULevelEditorPlaySettings>(), GetTransientPackage());
	auto Put = [Settings](const TCHAR* Name, const FString& Value)
	{
		FProperty* P = FindFProperty<FProperty>(Settings->GetClass(), Name);
		return P && P->ImportText(*Value, P->ContainerPtrToValuePtr<void>(Settings), 0, Settings) != nullptr;
	};
	const TCHAR* Modes[] = { TEXT("PIE_Standalone"), TEXT("PIE_ListenServer"), TEXT("PIE_Client") };
	const bool bOk = Put(TEXT("PlayNetMode"), Modes[FMath::Clamp(Mode, 0, 2)]) && Put(TEXT("PlayNumberOfClients"), FString::FromInt(FMath::Clamp(Players, 1, 8)))
		&& Put(TEXT("RunUnderOneProcess"), TEXT("True")) && Put(TEXT("bLaunchSeparateServer"), TEXT("False"))
		&& Put(TEXT("NewWindowWidth"), FString::FromInt(Width)) && Put(TEXT("NewWindowHeight"), FString::FromInt(Height));
	if (!bOk) { return false; }
	FRequestPlaySessionParams Params;
	Params.EditorPlaySettings = Settings;
	WatchMouse();
	SpareMouse();
	GEditor->RequestPlaySession(Params);
	return true;
}

void UBRMKDev::PlayLateJoin() { if (GEditor && GEditor->PlayWorld) { GEditor->RequestLateJoin(); } }

// Through FViewportClient: its vtable is stock in this kit, that of APlayerController is not.
static FViewportClient* ClientOf(UWorld* World, FViewport*& OutViewport)
{
	UGameViewportClient* Game = World && World->IsPlayInEditor() ? World->GetGameViewport() : nullptr;
	OutViewport = Game ? Game->Viewport : nullptr;
	return OutViewport ? static_cast<FViewportClient*>(Game) : nullptr;
}

bool UBRMKDev::Key(UWorld* World, FName KeyName, int32 Event, float Amount)
{
	TGuardValue<bool> AsGame(GAllowActorScriptExecutionInEditor, false); // Python runs with this on: every RPC then stays local, and a client's "ask the server" calls itself forever
	FViewport* Viewport = nullptr;
	FViewportClient* Client = ClientOf(World, Viewport);
	const FKey K(KeyName);
	if (Client == nullptr || !K.IsValid()) { return false; }
	Client->InputKey(FInputKeyEventArgs(Viewport, 0, K, (EInputEvent)FMath::Clamp(Event, 0, 3), Amount, false));
	return true;
}

bool UBRMKDev::Axis(UWorld* World, FName KeyName, float Delta, float DeltaTime)
{
	TGuardValue<bool> AsGame(GAllowActorScriptExecutionInEditor, false);
	FViewport* Viewport = nullptr;
	FViewportClient* Client = ClientOf(World, Viewport);
	const FKey K(KeyName);
	if (Client == nullptr || !K.IsValid()) { return false; }
	Client->InputAxis(Viewport, 0, K, Delta, DeltaTime, 1, K.IsGamepadKey());
	return true;
}

// Slate uses a stand-in mouse while the swarm clicks: the real one is not touched
static bool bOwnCursor = false;
static TSet<FKey> OwnButtons;

TArray<FString> UBRMKDev::Pointer(UWorld* World, float X, float Y, int32 Event, FName Button, float Wheel)
{
	TGuardValue<bool> AsGame(GAllowActorScriptExecutionInEditor, false);
	TArray<FString> Out;
	UGameViewportClient* Game = World && World->IsPlayInEditor() ? World->GetGameViewport() : nullptr;
	TSharedPtr<SViewport> View = Game ? Game->GetGameViewportWidget() : nullptr;
	TSharedPtr<SWindow> Window = Game ? Game->GetWindow() : nullptr;
	if (!View.IsValid() || !Window.IsValid() || !FSlateApplication::IsInitialized()) { return Out; }
	FSlateApplication& App = FSlateApplication::Get();
	TSharedPtr<FSlateUser> User = App.GetCursorUser();
	const FGeometry& G = View->GetCachedGeometry();
	const FVector2D P = G.LocalToAbsolute(G.GetLocalSize() * FVector2D(FMath::Clamp(X, 0.001f, 0.999f), FMath::Clamp(Y, 0.001f, 0.999f)));
	const FWidgetPath Path(Window->GetHittestGrid().GetBubblePath(P, 0.f, false, User->GetUserIndex()));
	for (int32 i = Path.IsValid() ? Path.Widgets.Num() - 1 : -1; i >= 0; --i)
	{
		const TSharedRef<SWidget> W = Path.Widgets[i].Widget;
		const FString Type = W->GetTypeAsString();
		UUserWidget* U = Type == TEXT("SObjectWidget") ? StaticCastSharedRef<SObjectWidget>(W)->GetWidgetObject() : nullptr;
		Out.Add(U ? U->GetClass()->GetPathName() : Type);
	}
	if (Event < 0 || Out.Num() == 0) { return Out; }
	bOwnCursor = true;
	App.UsePlatformCursorForCursorUser(false);      // every time: Slate goes back to the real one by itself when that moves over our windows
	const FVector2D Last = User->GetCursorPosition();
	User->SetCursorPosition(P);
	const FKey K(Button);
	if (Event == 1) { OwnButtons.Add(K); }
	if (Event == 2) { OwnButtons.Remove(K); }
	const FPointerEvent E(User->GetUserIndex(), FSlateApplication::CursorPointerIndex, P, Last, OwnButtons, Event == 1 || Event == 2 ? K : FKey(), Event == 3 ? Wheel : 0.f, FModifierKeysState());
	switch (Event)
	{
	case 1: App.RoutePointerDownEvent(Path, E); break;
	case 2: App.RoutePointerUpEvent(Path, E); break;
	case 3: App.RouteMouseWheelOrGestureEvent(Path, E); break;
	default: App.RoutePointerMoveEvent(Path, E, false); break;
	}
	return Out;
}

void UBRMKDev::PointerEnd()
{
	OwnButtons.Empty();
	if (!bOwnCursor || !FSlateApplication::IsInitialized()) { return; }
	FSlateApplication& App = FSlateApplication::Get();
	App.ReleaseAllPointerCapture();
	App.UsePlatformCursorForCursorUser(true);
	bOwnCursor = false;
}

bool UBRMKDev::UiKey(UWorld* World, FName KeyName, bool bDown, const FString& Text)
{
	TGuardValue<bool> AsGame(GAllowActorScriptExecutionInEditor, false);
	UGameViewportClient* Game = World && World->IsPlayInEditor() ? World->GetGameViewport() : nullptr;
	TSharedPtr<SViewport> View = Game ? Game->GetGameViewportWidget() : nullptr;
	TSharedPtr<SWindow> Window = Game ? Game->GetWindow() : nullptr;
	if (!View.IsValid() || !Window.IsValid() || !FSlateApplication::IsInitialized()) { return false; }
	FSlateApplication& App = FSlateApplication::Get();
	// another player's window may have the focus: all of them share it
	TSharedPtr<SWidget> Has = App.GetUserFocusedWidget(0);
	if (!Has.IsValid() || App.FindWidgetWindow(Has.ToSharedRef()) != Window) { App.SetUserFocus(0, View); }
	for (TCHAR Letter : Text) { App.ProcessKeyCharEvent(FCharacterEvent(Letter, FModifierKeysState(), 0, false)); }
	const FKey K(KeyName);
	if (!K.IsValid()) { return Text.Len() > 0; }
	const FKeyEvent E(K, FModifierKeysState(), 0, false, 0, 0);
	return bDown ? App.ProcessKeyDownEvent(E) : App.ProcessKeyUpEvent(E);
}

bool UBRMKDev::NetConditions(UWorld* World, int32 LagMs, int32 JitterMs, int32 LossPercent, int32 DupPercent)
{
#if DO_ENABLE_NET_TEST
	UNetDriver* Driver = World ? GEngine->FindNamedNetDriver(World, NAME_GameNetDriver) : nullptr;
	if (Driver == nullptr) { return false; }
	FPacketSimulationSettings S;
	S.PktLag = FMath::Clamp(LagMs, 0, 5000);
	S.PktLagVariance = FMath::Clamp(JitterMs, 0, 5000);
	S.PktLoss = FMath::Clamp(LossPercent, 0, 100);
	S.PktDup = FMath::Clamp(DupPercent, 0, 100);
	Driver->SetPacketSimulationSettings(S);
	return true;
#else
	return false;
#endif
}

// ------------------------------------------------------------------------------------------------ pictures

static bool SavePng(TArray<FColor>& Pixels, int32 W, int32 H, const FString& Path)
{
	if (W <= 0 || H <= 0 || Pixels.Num() < W * H) { return false; }
	for (FColor& C : Pixels) { C.A = 255; }
	TArray<uint8> Png;
	FImageUtils::CompressImageArray(W, H, Pixels, Png);
	return FFileHelper::SaveArrayToFile(Png, *Path);
}

bool UBRMKDev::SaveView(UWorld* World, const FString& PngPath, bool bUI)
{
	FViewport* Viewport = nullptr;
	if (ClientOf(World, Viewport) == nullptr) { return false; }
	TArray<FColor> Pixels;
	if (bUI)
	{
		TSharedPtr<SViewport> Widget = World->GetGameViewport()->GetGameViewportWidget();
		FIntVector Size;
		return Widget.IsValid() && FSlateApplication::Get().TakeScreenshot(Widget.ToSharedRef(), Pixels, Size) && SavePng(Pixels, Size.X, Size.Y, PngPath);
	}
	const FIntPoint Size = Viewport->GetSizeXY();
	return Viewport->ReadPixels(Pixels) && SavePng(Pixels, Size.X, Size.Y, PngPath);
}

bool UBRMKDev::SaveRenderTarget(UTextureRenderTarget2D* Target, const FString& PngPath)
{
	FTextureRenderTargetResource* Resource = Target ? Target->GameThread_GetRenderTargetResource() : nullptr;
	TArray<FColor> Pixels;
	return Resource && Resource->ReadPixels(Pixels) && SavePng(Pixels, Resource->GetSizeXY().X, Resource->GetSizeXY().Y, PngPath);
}

AActor* UBRMKDev::SpawnIn(UWorld* World, TSubclassOf<AActor> Class, const FTransform& Where)
{
	if (World == nullptr || Class == nullptr) { return nullptr; }
	AActor* A = UGameplayStatics::BeginDeferredActorSpawnFromClass(World, Class, Where, ESpawnActorCollisionHandlingMethod::AlwaysSpawn, nullptr);
	return A ? UGameplayStatics::FinishSpawningActor(A, Where) : nullptr;
}
