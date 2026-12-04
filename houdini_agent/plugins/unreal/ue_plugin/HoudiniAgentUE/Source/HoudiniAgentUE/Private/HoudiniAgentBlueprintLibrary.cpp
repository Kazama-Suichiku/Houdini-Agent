#include "HoudiniAgentBlueprintLibrary.h"

#include "EdGraph/EdGraph.h"
#include "EdGraph/EdGraphNode.h"
#include "EdGraph/EdGraphPin.h"
#include "EdGraph/EdGraphSchema.h"
#include "EdGraphSchema_K2.h"
#include "Engine/Blueprint.h"
#include "HoudiniAgentError.h"
#include "K2Node_CallFunction.h"
#include "K2Node_CustomEvent.h"
#include "K2Node_Event.h"
#include "K2Node_VariableGet.h"
#include "K2Node_VariableSet.h"
#include "Kismet2/BlueprintEditorUtils.h"
#include "Kismet2/CompilerResultsLog.h"
#include "Kismet2/KismetEditorUtilities.h"
#include "ScopedTransaction.h"
#include "Runtime/Launch/Resources/Version.h"
#if ENGINE_MINOR_VERSION >= 6
#include "Misc/StringOutputDevice.h"      // 5.5: in Containers/UnrealString.h
#endif

#define LOCTEXT_NAMESPACE "HoudiniAgentBlueprint"

using HoudiniAgent::GLastError;

namespace
{
	UBlueprint* BlueprintOf(UEdGraph* Graph)
	{
		return Graph ? FBlueprintEditorUtils::FindBlueprintForGraph(Graph) : nullptr;
	}

	UBlueprint* GraphBlueprintOrError(UEdGraph* Graph)
	{
		UBlueprint* Blueprint = BlueprintOf(Graph);
		if (!Blueprint)
		{
			GLastError = TEXT("need a Blueprint graph (BlueprintEditorLibrary.find_event_graph / find_graph)");
		}
		return Blueprint;
	}

	template <typename NodeType>
	NodeType* Place(UEdGraph* Graph, FVector2D Position, TFunctionRef<void(NodeType*)> Setup)
	{
		FGraphNodeCreator<NodeType> Creator(*Graph);
		NodeType* Node = Creator.CreateNode(false);
		Setup(Node);
		Node->NodePosX = FMath::RoundToInt(Position.X);
		Node->NodePosY = FMath::RoundToInt(Position.Y);
		Creator.Finalize();
		return Node;
	}

	/** Pin by internal name, then by displayed name (case-insensitive); visible pins only. */
	UEdGraphPin* FindPinNamed(UEdGraphNode* Node, const FString& Name)
	{
		if (!Node)
		{
			return nullptr;
		}
		for (UEdGraphPin* Pin : Node->Pins)
		{
			if (Pin && !Pin->bHidden && Pin->PinName.ToString().Equals(Name, ESearchCase::IgnoreCase))
			{
				return Pin;
			}
		}
		for (UEdGraphPin* Pin : Node->Pins)
		{
			if (Pin && !Pin->bHidden && Node->GetPinDisplayName(Pin).ToString().Equals(Name, ESearchCase::IgnoreCase))
			{
				return Pin;
			}
		}
		return nullptr;
	}

	FString PinNames(UEdGraphNode* Node)
	{
		TArray<FString> Names;
		for (UEdGraphPin* Pin : Node->Pins)
		{
			if (Pin && !Pin->bHidden)
			{
				Names.Add(Pin->PinName.ToString());
			}
		}
		return FString::Join(Names, TEXT(", "));
	}

	UEdGraphPin* PinOrError(UEdGraphNode* Node, const FString& Name)
	{
		UEdGraphPin* Pin = FindPinNamed(Node, Name);
		if (!Pin)
		{
			GLastError = Node ? FString::Printf(TEXT("node %s (%s) has no pin '%s' (pins: %s)"), *Node->GetName(),
				*Node->GetNodeTitle(ENodeTitleType::ListView).ToString(), *Name, *PinNames(Node))
				: TEXT("no node given");
		}
		return Pin;
	}

	FString PinTypeText(const UEdGraphPin* Pin)
	{
		FString Type = Pin->PinType.PinCategory.ToString();
		if (const UObject* Sub = Pin->PinType.PinSubCategoryObject.Get())
		{
			Type += TEXT(":") + Sub->GetName();
		}
		if (Pin->PinType.IsArray())
		{
			Type = TEXT("array of ") + Type;
		}
		return Type;
	}

	void Touch(UEdGraphNode* Node)
	{
		if (UBlueprint* Blueprint = Node ? BlueprintOf(Node->GetGraph()) : nullptr)
		{
			FBlueprintEditorUtils::MarkBlueprintAsModified(Blueprint);
		}
	}
}

UEdGraphNode* UHoudiniAgentBlueprintLibrary::AddEventNode(UBlueprint* Blueprint, UEdGraph* Graph, FName EventName, FVector2D Position)
{
	GLastError.Reset();
	if (!Blueprint || !Graph || EventName.IsNone())
	{
		GLastError = TEXT("need a Blueprint, its event graph and an event name");
		return nullptr;
	}
	FScopedTransaction Transaction(LOCTEXT("AddEvent", "Houdini Agent: Add Event Node"));
	Graph->Modify();
	UFunction* Function = Blueprint->ParentClass ? Blueprint->ParentClass->FindFunctionByName(EventName) : nullptr;
	if (Function && Function->HasAnyFunctionFlags(FUNC_BlueprintEvent))
	{
		while (UFunction* Super = Function->GetSuperFunction())
		{
			Function = Super;
		}
		UClass* Owner = Function->GetOwnerClass();
		if (UK2Node_Event* Existing = FBlueprintEditorUtils::FindOverrideForFunction(Blueprint, Owner, EventName))
		{
			if (Existing->IsAutomaticallyPlacedGhostNode())       // the greyed-out BeginPlay / Tick of a new Blueprint
			{
				Existing->Modify();
				Existing->SetEnabledState(ENodeEnabledState::Enabled, false);
				Existing->NodeComment.Empty();
				Existing->bCommentBubbleVisible = false;
			}
			return Existing;
		}
		UK2Node_Event* Node = Place<UK2Node_Event>(Graph, Position, [&](UK2Node_Event* N)
		{
			N->EventReference.SetExternalMember(EventName, Owner);
			N->bOverrideFunction = true;
		});
		Touch(Node);
		return Node;
	}
	for (UEdGraphNode* Node : Graph->Nodes)
	{
		UK2Node_CustomEvent* Custom = Cast<UK2Node_CustomEvent>(Node);
		if (Custom && Custom->CustomFunctionName == EventName)
		{
			return Custom;
		}
	}
	UK2Node_CustomEvent* Node = Place<UK2Node_CustomEvent>(Graph, Position, [&](UK2Node_CustomEvent* N)
	{
		N->CustomFunctionName = EventName;
		N->bIsEditable = true;
	});
	Touch(Node);
	return Node;
}

UEdGraphNode* UHoudiniAgentBlueprintLibrary::AddFunctionCallNode(UEdGraph* Graph, UClass* FunctionOwner, FName FunctionName, FVector2D Position)
{
	GLastError.Reset();
	UBlueprint* Blueprint = GraphBlueprintOrError(Graph);
	if (!Blueprint)
	{
		return nullptr;
	}
	UFunction* Function = nullptr;
	if (FunctionOwner)
	{
		Function = FunctionOwner->FindFunctionByName(FunctionName);
	}
	else
	{
		for (UClass* Class : {Blueprint->SkeletonGeneratedClass.Get(), Blueprint->GeneratedClass.Get(), Blueprint->ParentClass.Get()})
		{
			if (Class && (Function = Class->FindFunctionByName(FunctionName)) != nullptr)
			{
				break;
			}
		}
	}
	if (!Function)
	{
		GLastError = FString::Printf(TEXT("no function %s on %s"), *FunctionName.ToString(),
			FunctionOwner ? *FunctionOwner->GetName() : TEXT("the Blueprint (pass the class that has it as FunctionOwner)"));
		return nullptr;
	}
	FScopedTransaction Transaction(LOCTEXT("AddCall", "Houdini Agent: Add Function Call"));
	Graph->Modify();
	UK2Node_CallFunction* Node = Place<UK2Node_CallFunction>(Graph, Position, [&](UK2Node_CallFunction* N) { N->SetFromFunction(Function); });
	Touch(Node);
	return Node;
}

UEdGraphNode* UHoudiniAgentBlueprintLibrary::AddVariableNode(UEdGraph* Graph, FName VariableName, bool bSet, FVector2D Position)
{
	GLastError.Reset();
	UBlueprint* Blueprint = GraphBlueprintOrError(Graph);
	if (!Blueprint)
	{
		return nullptr;
	}
	UClass* Class = Blueprint->SkeletonGeneratedClass ? Blueprint->SkeletonGeneratedClass.Get() : Blueprint->GeneratedClass.Get();
	if (!Class || !FindFProperty<FProperty>(Class, VariableName))
	{
		GLastError = FString::Printf(TEXT("the Blueprint has no variable / component %s (compile after adding it)"), *VariableName.ToString());
		return nullptr;
	}
	FScopedTransaction Transaction(LOCTEXT("AddVariable", "Houdini Agent: Add Variable Node"));
	Graph->Modify();
	UEdGraphNode* Node = nullptr;
	if (bSet)
	{
		Node = Place<UK2Node_VariableSet>(Graph, Position, [&](UK2Node_VariableSet* N) { N->VariableReference.SetSelfMember(VariableName); });
	}
	else
	{
		Node = Place<UK2Node_VariableGet>(Graph, Position, [&](UK2Node_VariableGet* N) { N->VariableReference.SetSelfMember(VariableName); });
	}
	Touch(Node);
	return Node;
}

bool UHoudiniAgentBlueprintLibrary::ConnectPins(UEdGraphNode* FromNode, const FString& FromPin, UEdGraphNode* ToNode, const FString& ToPin)
{
	GLastError.Reset();
	UEdGraphPin* A = PinOrError(FromNode, FromPin);
	UEdGraphPin* B = A ? PinOrError(ToNode, ToPin) : nullptr;
	if (!A || !B)
	{
		return false;
	}
	const UEdGraphSchema* Schema = FromNode->GetGraph()->GetSchema();
	const FPinConnectionResponse Response = Schema->CanCreateConnection(A, B);
	if (Response.Response == CONNECT_RESPONSE_DISALLOW)
	{
		GLastError = FString::Printf(TEXT("cannot connect %s → %s: %s"), *FromPin, *ToPin, *Response.Message.ToString());
		return false;
	}
	FScopedTransaction Transaction(LOCTEXT("Connect", "Houdini Agent: Connect Pins"));
	FromNode->Modify();
	ToNode->Modify();
	if (!Schema->TryCreateConnection(A, B))
	{
		GLastError = FString::Printf(TEXT("connecting %s → %s failed"), *FromPin, *ToPin);
		return false;
	}
	Touch(FromNode);
	return true;
}

bool UHoudiniAgentBlueprintLibrary::BreakPinLinks(UEdGraphNode* Node, const FString& Pin)
{
	GLastError.Reset();
	UEdGraphPin* P = PinOrError(Node, Pin);
	if (!P)
	{
		return false;
	}
	FScopedTransaction Transaction(LOCTEXT("Break", "Houdini Agent: Break Pin Links"));
	Node->Modify();
	Node->GetGraph()->GetSchema()->BreakPinLinks(*P, true);
	Touch(Node);
	return true;
}

bool UHoudiniAgentBlueprintLibrary::SetPinDefault(UEdGraphNode* Node, const FString& Pin, const FString& Value)
{
	GLastError.Reset();
	UEdGraphPin* P = PinOrError(Node, Pin);
	if (!P)
	{
		return false;
	}
	if (P->Direction != EGPD_Input || P->LinkedTo.Num() > 0)
	{
		GLastError = FString::Printf(TEXT("pin %s is not an unconnected input"), *Pin);
		return false;
	}
	const UEdGraphSchema* Schema = Node->GetGraph()->GetSchema();
	FScopedTransaction Transaction(LOCTEXT("Default", "Houdini Agent: Set Pin Default"));
	Node->Modify();
	const FName Category = P->PinType.PinCategory;
	if (Category == UEdGraphSchema_K2::PC_Object || Category == UEdGraphSchema_K2::PC_Class
		|| Category == UEdGraphSchema_K2::PC_Interface)
	{
		UObject* Object = Value.IsEmpty() ? nullptr : LoadObject<UObject>(nullptr, *Value);
		if (!Value.IsEmpty() && !Object)
		{
			GLastError = FString::Printf(TEXT("cannot load %s"), *Value);
			return false;
		}
		Schema->TrySetDefaultObject(*P, Object);
	}
	else
	{
		Schema->TrySetDefaultValue(*P, Value);
	}
	const FString Problem = Schema->IsCurrentPinDefaultValid(P);
	if (!Problem.IsEmpty())
	{
		GLastError = FString::Printf(TEXT("'%s' is not a valid default for %s: %s"), *Value, *Pin, *Problem);
		return false;
	}
	Touch(Node);
	return true;
}

TArray<FString> UHoudiniAgentBlueprintLibrary::GetNodePins(UEdGraphNode* Node)
{
	GLastError.Reset();
	TArray<FString> Out;
	if (!Node)
	{
		GLastError = TEXT("no node given");
		return Out;
	}
	for (UEdGraphPin* Pin : Node->Pins)
	{
		if (!Pin || Pin->bHidden)
		{
			continue;
		}
		FString Line = FString::Printf(TEXT("%s: %s %s"), *Pin->PinName.ToString(), Pin->Direction == EGPD_Input ? TEXT("in") : TEXT("out"),
			*PinTypeText(Pin));
		const FString Default = Pin->GetDefaultAsString();
		if (Pin->Direction == EGPD_Input && Pin->LinkedTo.Num() == 0 && !Default.IsEmpty())
		{
			Line += TEXT(" = ") + Default;
		}
		TArray<FString> Links;
		for (const UEdGraphPin* Linked : Pin->LinkedTo)
		{
			if (Linked && Linked->GetOwningNode())
			{
				Links.Add(Linked->GetOwningNode()->GetNodeTitle(ENodeTitleType::ListView).ToString() + TEXT(".") + Linked->PinName.ToString());
			}
		}
		if (Links.Num() > 0)
		{
			Line += TEXT(" -> ") + FString::Join(Links, TEXT(", "));
		}
		Out.Add(Line);
	}
	return Out;
}

TArray<UEdGraphNode*> UHoudiniAgentBlueprintLibrary::GetGraphNodes(UEdGraph* Graph)
{
	GLastError.Reset();
	TArray<UEdGraphNode*> Out;
	if (!Graph)
	{
		GLastError = TEXT("no graph given");
		return Out;
	}
	for (UEdGraphNode* Node : Graph->Nodes)
	{
		if (Node)
		{
			Out.Add(Node);
		}
	}
	return Out;
}

FString UHoudiniAgentBlueprintLibrary::GetNodeTitle(UEdGraphNode* Node)
{
	return Node ? Node->GetNodeTitle(ENodeTitleType::ListView).ToString() : FString();
}

bool UHoudiniAgentBlueprintLibrary::RemoveNode(UEdGraphNode* Node)
{
	GLastError.Reset();
	UBlueprint* Blueprint = Node ? BlueprintOf(Node->GetGraph()) : nullptr;
	if (!Blueprint || !Node->CanUserDeleteNode())
	{
		GLastError = TEXT("not a deletable Blueprint graph node");
		return false;
	}
	FScopedTransaction Transaction(LOCTEXT("Remove", "Houdini Agent: Remove Node"));
	FBlueprintEditorUtils::RemoveNode(Blueprint, Node, true);
	return true;
}

namespace
{
	/** Walk "A.B.C" from a node: the leaf property, its value address, and the node's top-level property. */
	bool ResolvePath(UEdGraphNode* Node, const FString& Path, FProperty*& OutLeaf, void*& OutAddress, FProperty*& OutTop)
	{
		TArray<FString> Parts;
		Path.ParseIntoArray(Parts, TEXT("."));
		const UStruct* Struct = Node->GetClass();
		void* Container = Node;
		OutTop = nullptr;
		for (int32 i = 0; i < Parts.Num(); ++i)
		{
			FProperty* Property = FindFProperty<FProperty>(Struct, *Parts[i]);
			if (!Property)
			{
				GLastError = FString::Printf(TEXT("%s has no property %s"), *Struct->GetName(), *Parts[i]);
				return false;
			}
			if (!OutTop)
			{
				OutTop = Property;
			}
			void* Address = Property->ContainerPtrToValuePtr<void>(Container);
			if (i == Parts.Num() - 1)
			{
				OutLeaf = Property;
				OutAddress = Address;
				return true;
			}
			const FStructProperty* StructProperty = CastField<FStructProperty>(Property);
			if (!StructProperty)
			{
				GLastError = FString::Printf(TEXT("%s is not a struct"), *Parts[i]);
				return false;
			}
			Struct = StructProperty->Struct;
			Container = Address;
		}
		GLastError = TEXT("empty property path");
		return false;
	}
}

bool UHoudiniAgentBlueprintLibrary::SetNodeProperty(UEdGraphNode* Node, const FString& Path, const FString& Value)
{
	GLastError.Reset();
	FProperty* Leaf = nullptr;
	FProperty* Top = nullptr;
	void* Address = nullptr;
	if (!Node)
	{
		GLastError = TEXT("no node given");
		return false;
	}
	if (!ResolvePath(Node, Path, Leaf, Address, Top))
	{
		return false;
	}
	FScopedTransaction Transaction(LOCTEXT("NodeProperty", "Houdini Agent: Set Node Property"));
	Node->Modify();
	Node->PreEditChange(Top);
	FStringOutputDevice Errors;
	const TCHAR* End = Leaf->ImportText_Direct(*Value, Address, Node, PPF_None, &Errors);
	FPropertyChangedEvent Event(Leaf, EPropertyChangeType::ValueSet);
	Event.SetActiveMemberProperty(Top);
	Node->PostEditChangeProperty(Event);
	if (!End || !Errors.IsEmpty())
	{
		GLastError = FString::Printf(TEXT("'%s' is not a valid %s: %s"), *Value, *Path, *Errors);
		return false;
	}
	Touch(Node);
	return true;
}

FString UHoudiniAgentBlueprintLibrary::GetNodeProperty(UEdGraphNode* Node, const FString& Path)
{
	GLastError.Reset();
	FProperty* Leaf = nullptr;
	FProperty* Top = nullptr;
	void* Address = nullptr;
	FString Out;
	if (!Node)
	{
		GLastError = TEXT("no node given");
	}
	else if (ResolvePath(Node, Path, Leaf, Address, Top))
	{
		Leaf->ExportTextItem_Direct(Out, Address, nullptr, Node, PPF_None);
	}
	return Out;
}

bool UHoudiniAgentBlueprintLibrary::CompileBlueprint(UBlueprint* Blueprint)
{
	GLastError.Reset();
	if (!Blueprint)
	{
		GLastError = TEXT("no Blueprint given");
		return false;
	}
	FCompilerResultsLog Results;
	Results.bSilentMode = true;
	Results.bLogInfoOnly = false;
	FKismetEditorUtilities::CompileBlueprint(Blueprint, EBlueprintCompileOptions::SkipGarbageCollection, &Results);
	TArray<FString> Errors;
	TArray<FString> Warnings;
	for (const TSharedRef<FTokenizedMessage>& Message : Results.Messages)
	{
		if (Message->GetSeverity() == EMessageSeverity::Error)
		{
			Errors.Add(Message->ToText().ToString());
		}
		else if (Message->GetSeverity() == EMessageSeverity::Warning || Message->GetSeverity() == EMessageSeverity::PerformanceWarning)
		{
			Warnings.Add(Message->ToText().ToString());
		}
	}
	if (Errors.Num() > 0 || Blueprint->Status == BS_Error)
	{
		GLastError = Errors.Num() ? FString::Join(Errors, TEXT("\n")) : TEXT("compile failed");
		return false;
	}
	GLastError = FString::Join(Warnings, TEXT("\n"));
	return true;
}

#undef LOCTEXT_NAMESPACE
