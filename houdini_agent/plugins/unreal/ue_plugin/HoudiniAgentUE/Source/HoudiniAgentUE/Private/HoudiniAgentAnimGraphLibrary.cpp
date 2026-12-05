#include "HoudiniAgentAnimGraphLibrary.h"

#include "AnimGraphNode_AssetPlayerBase.h"
#include "AnimGraphNode_Base.h"
#include "AnimGraphNode_Root.h"
#include "AnimGraphNode_StateMachine.h"
#include "AnimGraphNode_StateMachineBase.h"
#include "AnimGraphNode_StateResult.h"
#include "AnimGraphNode_TransitionResult.h"
#include "AnimStateEntryNode.h"
#include "AnimStateNode.h"
#include "AnimStateTransitionNode.h"
#include "Animation/AnimBlueprint.h"
#include "Animation/AnimationAsset.h"
#include "Animation/AnimMontage.h"
#include "Animation/AnimSequence.h"
#include "Animation/BlendSpace.h"
#include "Animation/BlendSpace1D.h"
#include "Animation/Skeleton.h"
#include "Animation/AnimNodeBase.h"
#include "AnimationGraphSchema.h"
#include "AnimationStateMachineGraph.h"
#include "EdGraph/EdGraph.h"
#include "EdGraph/EdGraphPin.h"
#include "EdGraphSchema_K2.h"
#include "HoudiniAgentBlueprintLibrary.h"
#include "HoudiniAgentError.h"
#include "Kismet/KismetMathLibrary.h"
#include "Kismet2/BlueprintEditorUtils.h"
#include "Kismet2/Kismet2NameValidators.h"
#include "ScopedTransaction.h"

#define LOCTEXT_NAMESPACE "HoudiniAgentAnimGraph"

using HoudiniAgent::GLastError;

namespace
{
	UEdGraphNode* Spawn(UEdGraph* Graph, UClass* Class, FVector2D Position, TFunctionRef<void(UEdGraphNode*)> Setup)
	{
		Graph->Modify();
		UEdGraphNode* Node = NewObject<UEdGraphNode>(Graph, Class, NAME_None, RF_Transactional);
		Graph->AddNode(Node, false, false);
		Node->CreateNewGuid();
		Node->NodePosX = FMath::RoundToInt(Position.X);
		Node->NodePosY = FMath::RoundToInt(Position.Y);
		Setup(Node);
		Node->PostPlacedNewNode();
		if (Node->Pins.Num() == 0)
		{
			Node->AllocateDefaultPins();
		}
		return Node;
	}

	void Touch(UEdGraph* Graph)
	{
		if (UBlueprint* Blueprint = Graph ? FBlueprintEditorUtils::FindBlueprintForGraph(Graph) : nullptr)
		{
			FBlueprintEditorUtils::MarkBlueprintAsStructurallyModified(Blueprint);
		}
	}

	bool IsAnimGraph(const UEdGraph* Graph)
	{
		return Graph && Graph->GetSchema() && Graph->GetSchema()->IsA<UAnimationGraphSchema>();
	}

	bool IsPosePin(const UEdGraphPin* Pin)
	{
		const UObject* Struct = Pin ? Pin->PinType.PinSubCategoryObject.Get() : nullptr;
		return Struct == FPoseLink::StaticStruct() || Struct == FComponentSpacePoseLink::StaticStruct();
	}

	UEdGraphPin* PosePin(UEdGraphNode* Node, EEdGraphPinDirection Direction)
	{
		for (UEdGraphPin* Pin : Node ? Node->Pins : TArray<UEdGraphPin*>())
		{
			if (Pin && Pin->Direction == Direction && !Pin->bHidden && IsPosePin(Pin))
			{
				return Pin;
			}
		}
		return nullptr;
	}

	/** The entry node's output pin (UAnimStateEntryNode::GetOutputPin is 5.6+). */
	UEdGraphPin* EntryPin(UEdGraphNode* Entry)
	{
		for (UEdGraphPin* Pin : Entry->Pins)
		{
			if (Pin && Pin->Direction == EGPD_Output)
			{
				return Pin;
			}
		}
		return nullptr;
	}

	UAnimGraphNode_StateMachineBase* MachineOrError(UEdGraphNode* Node)
	{
		UAnimGraphNode_StateMachineBase* Machine = Cast<UAnimGraphNode_StateMachineBase>(Node);
		if (!Machine || !Machine->EditorStateMachineGraph)
		{
			GLastError = TEXT("need a state machine node (from add_state_machine)");
			return nullptr;
		}
		return Machine;
	}

	UAnimStateNodeBase* StateOrError(UEdGraphNode* Node)
	{
		UAnimStateNodeBase* State = Cast<UAnimStateNodeBase>(Node);
		if (!State || Cast<UAnimStateTransitionNode>(Node))
		{
			GLastError = TEXT("need a state node (from add_state / find_state)");
			return nullptr;
		}
		return State;
	}

	bool NameFree(UEdGraphNode* Node, FName Name)
	{
		TSharedPtr<INameValidatorInterface> Validator = Node->MakeNameValidator();
		const EValidatorResult Result = Validator.IsValid() ? Validator->IsValid(Name.ToString()) : EValidatorResult::Ok;
		if (Result != EValidatorResult::Ok && Result != EValidatorResult::ExistingName)
		{
			GLastError = FString::Printf(TEXT("name '%s' is taken or invalid here"), *Name.ToString());
			return false;
		}
		return true;
	}

	FString Title(const UEdGraphNode* Node)
	{
		return Node ? Node->GetNodeTitle(ENodeTitleType::ListView).ToString().Replace(TEXT("\n"), TEXT(" ")) : FString(TEXT("?"));
	}

	UEdGraphNode* TransitionResult(UAnimStateTransitionNode* Transition)
	{
		for (UEdGraphNode* Node : Transition->BoundGraph ? Transition->BoundGraph->Nodes : TArray<UEdGraphNode*>())
		{
			if (Cast<UAnimGraphNode_TransitionResult>(Node))
			{
				return Node;
			}
		}
		return nullptr;
	}

	/** "Var" / "!Var" / "Var op number" → nodes feeding the transition result. */
	bool BuildRule(UAnimStateTransitionNode* Transition, const FString& InRule)
	{
		UEdGraph* Graph = Transition->BoundGraph;
		UEdGraphNode* Result = TransitionResult(Transition);
		UBlueprint* Blueprint = Graph ? FBlueprintEditorUtils::FindBlueprintForGraph(Graph) : nullptr;
		if (!Result || !Blueprint)
		{
			GLastError = TEXT("the transition has no rule graph");
			return false;
		}
		Transition->Modify();
		// Clear the old rule
		TArray<UEdGraphNode*> Old;
		for (UEdGraphNode* Node : Graph->Nodes)
		{
			if (Node != Result)
			{
				Old.Add(Node);
			}
		}
		for (UEdGraphNode* Node : Old)
		{
			FBlueprintEditorUtils::RemoveNode(Blueprint, Node, true);
		}
		Transition->bAutomaticRuleBasedOnSequencePlayerInState = false;
		UEdGraphPin* Enter = Result->FindPin(TEXT("bCanEnterTransition"));
		if (!Enter)
		{
			GLastError = TEXT("transition result has no bCanEnterTransition pin");
			return false;
		}
		Graph->GetSchema()->BreakPinLinks(*Enter, false);
		Graph->GetSchema()->TrySetDefaultValue(*Enter, TEXT("false"));

		const FString Rule = InRule.TrimStartAndEnd();
		if (Rule.IsEmpty())
		{
			return true;
		}
		if (Rule.Equals(TEXT("auto"), ESearchCase::IgnoreCase))
		{
			Transition->bAutomaticRuleBasedOnSequencePlayerInState = true;
			return true;
		}
		if (Rule.Equals(TEXT("true"), ESearchCase::IgnoreCase) || Rule.Equals(TEXT("false"), ESearchCase::IgnoreCase))
		{
			Graph->GetSchema()->TrySetDefaultValue(*Enter, Rule.ToLower());
			return true;
		}
		const FVector2D At(Result->NodePosX - 520.0, Result->NodePosY);
		static const TCHAR* Ops[] = {TEXT(">="), TEXT("<="), TEXT("=="), TEXT("!="), TEXT(">"), TEXT("<")};
		for (const TCHAR* Op : Ops)
		{
			const int32 Index = Rule.Find(Op);
			if (Index == INDEX_NONE)
			{
				continue;
			}
			const FName Var(*Rule.Left(Index).TrimStartAndEnd());
			const FString Number = Rule.Mid(Index + FCString::Strlen(Op)).TrimStartAndEnd();
			if (!Number.IsNumeric())
			{
				GLastError = FString::Printf(TEXT("rule '%s': compare a variable with a number, e.g. Speed > 10"), *Rule);
				return false;
			}
			UClass* Class = Blueprint->SkeletonGeneratedClass ? Blueprint->SkeletonGeneratedClass.Get() : Blueprint->GeneratedClass.Get();
			const FProperty* Property = Class ? FindFProperty<FProperty>(Class, Var) : nullptr;
			const bool bInt = Property && (Property->IsA<FIntProperty>() || Property->IsA<FInt64Property>() || Property->IsA<FByteProperty>());
			static const TMap<FString, FString> Names = {{TEXT(">="), TEXT("GreaterEqual")}, {TEXT("<="), TEXT("LessEqual")}, {TEXT("=="), TEXT("EqualEqual")},
				{TEXT("!="), TEXT("NotEqual")}, {TEXT(">"), TEXT("Greater")}, {TEXT("<"), TEXT("Less")}};
			const FName Function(*(Names.FindChecked(Op) + (bInt ? TEXT("_IntInt") : TEXT("_DoubleDouble"))));
			UEdGraphNode* Get = UHoudiniAgentBlueprintLibrary::AddVariableNode(Graph, Var, false, At);
			UEdGraphNode* Compare = Get ? UHoudiniAgentBlueprintLibrary::AddFunctionCallNode(Graph, UKismetMathLibrary::StaticClass(), Function, At + FVector2D(260, 0)) : nullptr;
			return Compare
				&& UHoudiniAgentBlueprintLibrary::ConnectPins(Get, Var.ToString(), Compare, TEXT("A"))
				&& UHoudiniAgentBlueprintLibrary::SetPinDefault(Compare, TEXT("B"), Number)
				&& UHoudiniAgentBlueprintLibrary::ConnectPins(Compare, TEXT("ReturnValue"), Result, TEXT("bCanEnterTransition"));
		}
		const bool bNot = Rule.StartsWith(TEXT("!"));
		const FName Var(*(bNot ? Rule.Mid(1) : Rule).TrimStartAndEnd());
		UEdGraphNode* Get = UHoudiniAgentBlueprintLibrary::AddVariableNode(Graph, Var, false, At);
		if (!Get)
		{
			return false;
		}
		if (!bNot)
		{
			return UHoudiniAgentBlueprintLibrary::ConnectPins(Get, Var.ToString(), Result, TEXT("bCanEnterTransition"));
		}
		UEdGraphNode* Not = UHoudiniAgentBlueprintLibrary::AddFunctionCallNode(Graph, UKismetMathLibrary::StaticClass(), TEXT("Not_PreBool"), At + FVector2D(260, 0));
		return Not
			&& UHoudiniAgentBlueprintLibrary::ConnectPins(Get, Var.ToString(), Not, TEXT("A"))
			&& UHoudiniAgentBlueprintLibrary::ConnectPins(Not, TEXT("ReturnValue"), Result, TEXT("bCanEnterTransition"));
	}

	FString RuleText(UAnimStateTransitionNode* Transition)
	{
		if (Transition->bAutomaticRuleBasedOnSequencePlayerInState)
		{
			return TEXT("auto");
		}
		UEdGraphNode* Result = TransitionResult(Transition);
		const UEdGraphPin* Enter = Result ? Result->FindPin(TEXT("bCanEnterTransition")) : nullptr;
		if (!Enter)
		{
			return TEXT("?");
		}
		if (Enter->LinkedTo.Num() == 0)
		{
			return Enter->GetDefaultAsString();
		}
		// Walk back one or two nodes for a readable summary: "Speed > 10" style when it is a compare of a variable.
		const UEdGraphNode* Source = Enter->LinkedTo[0]->GetOwningNode();
		TArray<FString> Parts;
		for (const UEdGraphPin* Pin : Source->Pins)
		{
			if (Pin->Direction != EGPD_Input || Pin->bHidden || Pin->PinType.PinCategory == UEdGraphSchema_K2::PC_Exec)
			{
				continue;
			}
			Parts.Add(Pin->LinkedTo.Num() ? Title(Pin->LinkedTo[0]->GetOwningNode()) : Pin->GetDefaultAsString());
		}
		return Parts.Num() ? Title(Source) + TEXT("(") + FString::Join(Parts, TEXT(", ")) + TEXT(")") : Title(Source);
	}
}

UEdGraph* UHoudiniAgentAnimGraphLibrary::GetAnimGraph(UAnimBlueprint* AnimBlueprint)
{
	GLastError.Reset();
	if (!AnimBlueprint)
	{
		GLastError = TEXT("no Animation Blueprint given");
		return nullptr;
	}
	for (UEdGraph* Graph : AnimBlueprint->FunctionGraphs)
	{
		if (Graph && Graph->GetFName() == TEXT("AnimGraph"))
		{
			return Graph;
		}
	}
	GLastError = TEXT("the Blueprint has no AnimGraph (an Animation Layer Interface / template?)");
	return nullptr;
}

UEdGraphNode* UHoudiniAgentAnimGraphLibrary::GetResultNode(UEdGraph* Graph)
{
	GLastError.Reset();
	for (UEdGraphNode* Node : Graph ? Graph->Nodes : TArray<UEdGraphNode*>())
	{
		if (Cast<UAnimGraphNode_Root>(Node) || Cast<UAnimGraphNode_StateResult>(Node) || Cast<UAnimGraphNode_TransitionResult>(Node))
		{
			return Node;
		}
	}
	GLastError = TEXT("no result node in this graph (need an AnimGraph, state or transition graph)");
	return nullptr;
}

UEdGraphNode* UHoudiniAgentAnimGraphLibrary::AddStateMachine(UEdGraph* Graph, FName Name, FVector2D Position, bool bConnectToResult)
{
	GLastError.Reset();
	if (!IsAnimGraph(Graph))
	{
		GLastError = TEXT("need an anim graph (get_anim_graph, or a state's graph from get_sub_graph)");
		return nullptr;
	}
	FScopedTransaction Transaction(LOCTEXT("AddStateMachine", "Houdini Agent: Add State Machine"));
	UEdGraphNode* Node = Spawn(Graph, UAnimGraphNode_StateMachine::StaticClass(), Position, [](UEdGraphNode*) {});
	if (!Name.IsNone() && NameFree(Node, Name))
	{
		Node->OnRenameNode(Name.ToString());
	}
	if (bConnectToResult)
	{
		UEdGraphPin* Out = PosePin(Node, EGPD_Output);
		UEdGraphPin* In = PosePin(GetResultNode(Graph), EGPD_Input);
		if (Out && In)
		{
			Graph->GetSchema()->BreakPinLinks(*In, false);
			Graph->GetSchema()->TryCreateConnection(Out, In);
		}
	}
	GLastError.Reset();
	Touch(Graph);
	return Node;
}

UEdGraphNode* UHoudiniAgentAnimGraphLibrary::AddState(UEdGraphNode* StateMachine, FName Name, UAnimationAsset* Animation, FVector2D Position)
{
	GLastError.Reset();
	UAnimGraphNode_StateMachineBase* Machine = MachineOrError(StateMachine);
	if (!Machine)
	{
		return nullptr;
	}
	UAnimationStateMachineGraph* Graph = Machine->EditorStateMachineGraph;
	FScopedTransaction Transaction(LOCTEXT("AddState", "Houdini Agent: Add State"));
	UAnimStateNode* State = Cast<UAnimStateNode>(Spawn(Graph, UAnimStateNode::StaticClass(), Position, [](UEdGraphNode*) {}));
	if (!Name.IsNone())
	{
		if (!NameFree(State, Name))
		{
			FBlueprintEditorUtils::RemoveNode(FBlueprintEditorUtils::FindBlueprintForGraph(Graph), State, true);
			return nullptr;
		}
		State->OnRenameNode(Name.ToString());
	}
	if (Animation && State->BoundGraph)
	{
		UEdGraphNode* Player = AddAnimNode(State->BoundGraph, nullptr, Animation, FVector2D(-300, 0));
		UEdGraphPin* Sink = State->GetPoseSinkPinInsideState();
		UEdGraphPin* Out = PosePin(Player, EGPD_Output);
		if (!Player || !Sink || !Out || !State->BoundGraph->GetSchema()->TryCreateConnection(Out, Sink))
		{
			GLastError = GLastError.IsEmpty() ? FString::Printf(TEXT("could not wire %s into state %s"), *Animation->GetName(), *State->GetStateName()) : GLastError;
			return State;
		}
	}
	if (Graph->EntryNode && !Graph->EntryNode->GetOutputNode())
	{
		Graph->GetSchema()->TryCreateConnection(EntryPin(Graph->EntryNode), State->GetInputPin());
	}
	Touch(Graph);
	return State;
}

UEdGraphNode* UHoudiniAgentAnimGraphLibrary::FindState(UEdGraphNode* StateMachine, FName Name)
{
	GLastError.Reset();
	UAnimGraphNode_StateMachineBase* Machine = MachineOrError(StateMachine);
	if (!Machine)
	{
		return nullptr;
	}
	TArray<FString> Names;
	for (UEdGraphNode* Node : Machine->EditorStateMachineGraph->Nodes)
	{
		UAnimStateNodeBase* State = Cast<UAnimStateNodeBase>(Node);
		if (State && !Cast<UAnimStateTransitionNode>(Node))
		{
			if (State->GetStateName().Equals(Name.ToString(), ESearchCase::IgnoreCase))
			{
				return State;
			}
			Names.Add(State->GetStateName());
		}
	}
	GLastError = FString::Printf(TEXT("no state %s (states: %s)"), *Name.ToString(), *FString::Join(Names, TEXT(", ")));
	return nullptr;
}

bool UHoudiniAgentAnimGraphLibrary::SetEntryState(UEdGraphNode* StateMachine, UEdGraphNode* State)
{
	GLastError.Reset();
	UAnimGraphNode_StateMachineBase* Machine = MachineOrError(StateMachine);
	UAnimStateNodeBase* Target = Machine ? StateOrError(State) : nullptr;
	if (!Target)
	{
		return false;
	}
	UAnimationStateMachineGraph* Graph = Machine->EditorStateMachineGraph;
	if (Target->GetGraph() != Graph || !Graph->EntryNode)
	{
		GLastError = TEXT("the state is not in this state machine");
		return false;
	}
	FScopedTransaction Transaction(LOCTEXT("Entry", "Houdini Agent: Set Entry State"));
	Graph->EntryNode->Modify();
	UEdGraphPin* Out = EntryPin(Graph->EntryNode);
	Graph->GetSchema()->BreakPinLinks(*Out, false);
	if (!Graph->GetSchema()->TryCreateConnection(Out, Target->GetInputPin()))
	{
		GLastError = TEXT("connecting the entry failed");
		return false;
	}
	Touch(Graph);
	return true;
}

UEdGraphNode* UHoudiniAgentAnimGraphLibrary::AddTransition(UEdGraphNode* From, UEdGraphNode* To, const FString& Rule, float CrossfadeDuration)
{
	GLastError.Reset();
	UAnimStateNodeBase* A = StateOrError(From);
	UAnimStateNodeBase* B = A ? StateOrError(To) : nullptr;
	if (!B)
	{
		return nullptr;
	}
	if (A->GetGraph() != B->GetGraph() || A == B)
	{
		GLastError = TEXT("need two different states of the same state machine");
		return nullptr;
	}
	UEdGraph* Graph = A->GetGraph();
	FScopedTransaction Transaction(LOCTEXT("AddTransition", "Houdini Agent: Add Transition"));
	const FVector2D Mid((A->NodePosX + B->NodePosX) * 0.5, (A->NodePosY + B->NodePosY) * 0.5);
	UAnimStateTransitionNode* Transition = Cast<UAnimStateTransitionNode>(Spawn(Graph, UAnimStateTransitionNode::StaticClass(), Mid, [](UEdGraphNode*) {}));
	Transition->CreateConnections(A, B);
	Transition->CrossfadeDuration = CrossfadeDuration;
	if (!BuildRule(Transition, Rule))
	{
		const FString Why = GLastError;
		FBlueprintEditorUtils::RemoveNode(FBlueprintEditorUtils::FindBlueprintForGraph(Graph), Transition, true);
		GLastError = Why;
		return nullptr;
	}
	Touch(Graph);
	return Transition;
}

bool UHoudiniAgentAnimGraphLibrary::SetTransitionRule(UEdGraphNode* Transition, const FString& Rule)
{
	GLastError.Reset();
	UAnimStateTransitionNode* Node = Cast<UAnimStateTransitionNode>(Transition);
	if (!Node)
	{
		GLastError = TEXT("need a transition node (from add_transition)");
		return false;
	}
	FScopedTransaction Transaction(LOCTEXT("Rule", "Houdini Agent: Set Transition Rule"));
	if (!BuildRule(Node, Rule))
	{
		return false;
	}
	Touch(Node->GetGraph());
	return true;
}

UEdGraph* UHoudiniAgentAnimGraphLibrary::GetSubGraph(UEdGraphNode* Node)
{
	GLastError.Reset();
	if (UAnimGraphNode_StateMachineBase* Machine = Cast<UAnimGraphNode_StateMachineBase>(Node))
	{
		return Machine->EditorStateMachineGraph;
	}
	if (UAnimStateNodeBase* State = Cast<UAnimStateNodeBase>(Node))
	{
		if (UEdGraph* Graph = State->GetBoundGraph())
		{
			return Graph;
		}
	}
	GLastError = TEXT("need a state machine, state or transition node");
	return nullptr;
}

UEdGraphNode* UHoudiniAgentAnimGraphLibrary::AddAnimNode(UEdGraph* Graph, UClass* NodeClass, UAnimationAsset* Animation, FVector2D Position)
{
	GLastError.Reset();
	if (!IsAnimGraph(Graph))
	{
		GLastError = TEXT("need an anim graph (the AnimGraph or a state's graph)");
		return nullptr;
	}
	if (!NodeClass && Animation)
	{
		NodeClass = GetNodeClassForAsset(Animation->GetClass());
		if (!NodeClass)
		{
			GLastError = FString::Printf(TEXT("no player node for a %s"), *Animation->GetClass()->GetName());
			return nullptr;
		}
	}
	if (!NodeClass || !NodeClass->IsChildOf(UAnimGraphNode_Base::StaticClass()) || NodeClass->HasAnyClassFlags(CLASS_Abstract)
		|| NodeClass->IsChildOf(UAnimGraphNode_Root::StaticClass()))
	{
		GLastError = TEXT("need an AnimGraphNode class (unreal.AnimGraphNode_BlendListByBool ...) or an animation asset");
		return nullptr;
	}
	if (Animation && !NodeClass->IsChildOf(UAnimGraphNode_AssetPlayerBase::StaticClass()))
	{
		GLastError = FString::Printf(TEXT("%s does not play an animation asset"), *NodeClass->GetName());
		return nullptr;
	}
	FScopedTransaction Transaction(LOCTEXT("AddAnimNode", "Houdini Agent: Add Anim Node"));
	UEdGraphNode* Node = Spawn(Graph, NodeClass, Position, [Animation](UEdGraphNode* N)
	{
		if (Animation)
		{
			CastChecked<UAnimGraphNode_AssetPlayerBase>(N)->SetAnimationAsset(Animation);
		}
	});
	Touch(Graph);
	return Node;
}

TArray<FString> UHoudiniAgentAnimGraphLibrary::DescribeStateMachine(UEdGraphNode* StateMachine)
{
	GLastError.Reset();
	TArray<FString> Out;
	UAnimGraphNode_StateMachineBase* Machine = MachineOrError(StateMachine);
	if (!Machine)
	{
		return Out;
	}
	UAnimationStateMachineGraph* Graph = Machine->EditorStateMachineGraph;
	const UAnimStateNodeBase* Entry = Graph->EntryNode ? Cast<UAnimStateNodeBase>(Graph->EntryNode->GetOutputNode()) : nullptr;
	Out.Add(TEXT("entry -> ") + (Entry ? Entry->GetStateName() : FString(TEXT("(none)"))));
	for (UEdGraphNode* Node : Graph->Nodes)
	{
		if (UAnimStateNode* State = Cast<UAnimStateNode>(Node))
		{
			const UEdGraphPin* Sink = State->GetPoseSinkPinInsideState();
			const FString Source = Sink && Sink->LinkedTo.Num() ? Title(Sink->LinkedTo[0]->GetOwningNode()) : FString(TEXT("(no pose)"));
			Out.Add(FString::Printf(TEXT("state %s: %s"), *State->GetStateName(), *Source));
		}
	}
	for (UEdGraphNode* Node : Graph->Nodes)
	{
		if (UAnimStateTransitionNode* Transition = Cast<UAnimStateTransitionNode>(Node))
		{
			const UAnimStateNodeBase* A = Transition->GetPreviousState();
			const UAnimStateNodeBase* B = Transition->GetNextState();
			Out.Add(FString::Printf(TEXT("%s -> %s [%s] %.2fs"), A ? *A->GetStateName() : TEXT("?"), B ? *B->GetStateName() : TEXT("?"),
				*RuleText(Transition), Transition->CrossfadeDuration));
		}
	}
	return Out;
}

bool UHoudiniAgentAnimGraphLibrary::SetBlendSpaceSamples(UBlendSpace* BlendSpace, const TArray<UAnimSequence*>& Animations, const TArray<FVector>& Values)
{
	GLastError.Reset();
	if (!BlendSpace || Animations.Num() != Values.Num() || Animations.Num() == 0)
	{
		GLastError = TEXT("need a Blend Space and as many animations as values (at least one)");
		return false;
	}
	const USkeleton* Skeleton = BlendSpace->GetSkeleton();
	for (int32 i = 0; i < Animations.Num(); ++i)
	{
		if (!Animations[i])
		{
			GLastError = FString::Printf(TEXT("animation %d is None"), i);
			return false;
		}
		if (Skeleton && Animations[i]->GetSkeleton() != Skeleton)
		{
			GLastError = FString::Printf(TEXT("%s uses another skeleton than the Blend Space"), *Animations[i]->GetName());
			return false;
		}
		for (int32 j = 0; j < i; ++j)
		{
			if (Values[j].Equals(Values[i], 1e-3))
			{
				GLastError = FString::Printf(TEXT("samples %d and %d share the position %s"), j, i, *Values[i].ToString());
				return false;
			}
		}
	}
	FScopedTransaction Transaction(LOCTEXT("SetBlendSpaceSamples", "Houdini Agent: Set Blend Space Samples"));
	BlendSpace->Modify();
	for (int32 i = BlendSpace->GetBlendSamples().Num() - 1; i >= 0; --i)
	{
		BlendSpace->DeleteSample(i);
	}
	TArray<FString> Rejected;
	for (int32 i = 0; i < Animations.Num(); ++i)
	{
		if (BlendSpace->AddSample(Animations[i], Values[i]) == INDEX_NONE)
		{
			Rejected.Add(FString::Printf(TEXT("%s at %s"), *Animations[i]->GetName(), *Values[i].ToString()));
		}
	}
	BlendSpace->ResampleData();
	BlendSpace->PostEditChange();
	BlendSpace->MarkPackageDirty();
	if (Rejected.Num())
	{
		GLastError = TEXT("the Blend Space rejected: ") + FString::Join(Rejected, TEXT("; "));
		return false;
	}
	return true;
}

TArray<FString> UHoudiniAgentAnimGraphLibrary::DescribeBlendSpace(UBlendSpace* BlendSpace)
{
	GLastError.Reset();
	TArray<FString> Out;
	if (!BlendSpace)
	{
		GLastError = TEXT("no Blend Space given");
		return Out;
	}
	const int32 Axes = BlendSpace->IsA<UBlendSpace1D>() ? 1 : 2;
	for (int32 a = 0; a < Axes; ++a)
	{
		const FBlendParameter& P = BlendSpace->GetBlendParameter(a);
		Out.Add(FString::Printf(TEXT("axis %d %s [%g, %g] grid %d"), a, *P.DisplayName, P.Min, P.Max, P.GridNum));
	}
	for (const FBlendSample& S : BlendSpace->GetBlendSamples())
	{
		Out.Add(FString::Printf(TEXT("sample %s at (%g, %g) %s"), S.Animation ? *S.Animation->GetName() : TEXT("(none)"),
			S.SampleValue.X, S.SampleValue.Y, S.bIsValid ? TEXT("ok") : TEXT("invalid")));
	}
	return Out;
}

TArray<FString> UHoudiniAgentAnimGraphLibrary::EvaluateBlendSpace(UBlendSpace* BlendSpace, FVector Input)
{
	GLastError.Reset();
	TArray<FString> Out;
	if (!BlendSpace)
	{
		GLastError = TEXT("no Blend Space given");
		return Out;
	}
	TArray<FBlendSampleData> Samples;
	int32 Cached = INDEX_NONE;
	if (!BlendSpace->GetSamplesFromBlendInput(Input, Samples, Cached, true))
	{
		GLastError = TEXT("the Blend Space has no runtime data (no valid samples?)");
		return Out;
	}
	Samples.Sort([](const FBlendSampleData& A, const FBlendSampleData& B) { return A.TotalWeight > B.TotalWeight; });
	const TArray<FBlendSample>& All = BlendSpace->GetBlendSamples();
	for (const FBlendSampleData& D : Samples)
	{
		const UAnimSequence* Anim = All.IsValidIndex(D.SampleDataIndex) ? All[D.SampleDataIndex].Animation.Get() : nullptr;
		Out.Add(FString::Printf(TEXT("%s %.2f"), Anim ? *Anim->GetName() : TEXT("(none)"), D.TotalWeight));
	}
	return Out;
}

bool UHoudiniAgentAnimGraphLibrary::SetMontageSections(UAnimMontage* Montage, const TArray<FName>& Names, const TArray<float>& StartTimes, bool bLinkInOrder)
{
	GLastError.Reset();
	if (!Montage || Names.Num() == 0 || Names.Num() != StartTimes.Num())
	{
		GLastError = TEXT("need a montage and as many section names as start times (at least one)");
		return false;
	}
	const float Length = Montage->GetPlayLength();
	for (int32 i = 0; i < Names.Num(); ++i)
	{
		if (Names[i].IsNone() || Names.IndexOfByKey(Names[i]) != i)
		{
			GLastError = FString::Printf(TEXT("section %d: names must be set and unique"), i);
			return false;
		}
		if (StartTimes[i] < 0.f || StartTimes[i] >= Length || (i == 0 && StartTimes[i] != 0.f) || (i && StartTimes[i] <= StartTimes[i - 1]))
		{
			GLastError = FString::Printf(TEXT("section %s: start times must begin at 0, increase, and stay inside the montage (%.3fs)"),
				*Names[i].ToString(), Length);
			return false;
		}
	}
	FScopedTransaction Transaction(LOCTEXT("SetMontageSections", "Houdini Agent: Set Montage Sections"));
	Montage->Modify();
	Montage->CompositeSections.Reset();
	for (int32 i = 0; i < Names.Num(); ++i)
	{
		Montage->AddAnimCompositeSection(Names[i], StartTimes[i]);
	}
	for (FCompositeSection& Section : Montage->CompositeSections)
	{
		const int32 i = Names.IndexOfByKey(Section.SectionName);
		Section.NextSectionName = bLinkInOrder && i + 1 < Names.Num() ? Names[i + 1] : FName(NAME_None);
	}
	Montage->PostEditChange();
	Montage->MarkPackageDirty();
	return true;
}

bool UHoudiniAgentAnimGraphLibrary::SetMontageSlot(UAnimMontage* Montage, FName SlotName)
{
	GLastError.Reset();
	if (!Montage || SlotName.IsNone() || Montage->SlotAnimTracks.Num() == 0)
	{
		GLastError = TEXT("need a montage with a slot track and a slot name");
		return false;
	}
	FScopedTransaction Transaction(LOCTEXT("SetMontageSlot", "Houdini Agent: Set Montage Slot"));
	if (USkeleton* Skeleton = Montage->GetSkeleton())
	{
		if (!Skeleton->ContainsSlotName(SlotName))
		{
			Skeleton->Modify();
			Skeleton->RegisterSlotNode(SlotName);
			Skeleton->MarkPackageDirty();
		}
	}
	Montage->Modify();
	Montage->SlotAnimTracks[0].SlotName = SlotName;
	Montage->PostEditChange();
	Montage->MarkPackageDirty();
	return true;
}

TArray<FString> UHoudiniAgentAnimGraphLibrary::DescribeMontage(UAnimMontage* Montage)
{
	GLastError.Reset();
	TArray<FString> Out;
	if (!Montage)
	{
		GLastError = TEXT("no montage given");
		return Out;
	}
	for (const FSlotAnimationTrack& Track : Montage->SlotAnimTracks)
	{
		Out.Add(TEXT("slot ") + Track.SlotName.ToString());
	}
	for (const FCompositeSection& S : Montage->CompositeSections)
	{
		Out.Add(FString::Printf(TEXT("section %s at %.2fs -> %s"), *S.SectionName.ToString(), S.GetTime(),
			S.NextSectionName.IsNone() ? TEXT("(end)") : *S.NextSectionName.ToString()));
	}
	return Out;
}

#undef LOCTEXT_NAMESPACE
