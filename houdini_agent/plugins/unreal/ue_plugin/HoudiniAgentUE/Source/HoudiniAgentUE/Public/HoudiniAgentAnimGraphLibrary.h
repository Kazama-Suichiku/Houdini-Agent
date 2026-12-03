#pragma once

#include "CoreMinimal.h"
#include "Kismet/BlueprintFunctionLibrary.h"
#include "HoudiniAgentAnimGraphLibrary.generated.h"

class UAnimBlueprint;
class UAnimationAsset;
class UEdGraph;
class UEdGraphNode;

/**
 * Animation Blueprint AnimGraph editing the UE Python API cannot do (Python: unreal.HoudiniAgentAnimGraphLibrary):
 * state machines, states, transitions with their rules, anim nodes. Nodes are wired with
 * HoudiniAgentBlueprintLibrary (connect_pins / set_pin_default / add_variable_node ...), which works in every graph of
 * an Animation Blueprint, including state and transition graphs. Compile with HoudiniAgentBlueprintLibrary.compile_blueprint.
 * Calls return None / False / empty on failure; HoudiniAgentLandscapeLibrary.get_last_error() tells why.
 */
UCLASS()
class HOUDINIAGENTUE_API UHoudiniAgentAnimGraphLibrary : public UBlueprintFunctionLibrary
{
	GENERATED_BODY()

public:
	/** The AnimGraph (the graph whose Output Pose drives the mesh) of an Animation Blueprint. */
	UFUNCTION(BlueprintCallable, Category = "Houdini Agent|AnimGraph")
	static UEdGraph* GetAnimGraph(UAnimBlueprint* AnimBlueprint);

	/**
	 * The pose result node of an anim graph: Output Pose in the AnimGraph, Output Animation Pose in a state, the
	 * Result node (pin bCanEnterTransition) in a transition graph.
	 */
	UFUNCTION(BlueprintCallable, Category = "Houdini Agent|AnimGraph")
	static UEdGraphNode* GetResultNode(UEdGraph* Graph);

	/** Add a state machine node to an anim graph; bConnectToResult wires its pose to the graph's result node. */
	UFUNCTION(BlueprintCallable, Category = "Houdini Agent|AnimGraph")
	static UEdGraphNode* AddStateMachine(UEdGraph* Graph, FName Name, FVector2D Position, bool bConnectToResult = true);

	/**
	 * Add a state to a state machine. Animation (optional): a sequence, blend space, ... played in the state (its
	 * player node is wired to the state's output). The machine's first state becomes its entry state.
	 */
	UFUNCTION(BlueprintCallable, Category = "Houdini Agent|AnimGraph")
	static UEdGraphNode* AddState(UEdGraphNode* StateMachine, FName Name, UAnimationAsset* Animation, FVector2D Position);

	/** A state of a state machine by name. */
	UFUNCTION(BlueprintCallable, Category = "Houdini Agent|AnimGraph")
	static UEdGraphNode* FindState(UEdGraphNode* StateMachine, FName Name);

	/** Make a state the one the machine starts in. */
	UFUNCTION(BlueprintCallable, Category = "Houdini Agent|AnimGraph")
	static bool SetEntryState(UEdGraphNode* StateMachine, UEdGraphNode* State);

	/**
	 * Add a transition From → To. Rule: "auto" (when the state's animation is about to finish), "true", "bIsFalling",
	 * "!bIsFalling", "Speed > 10" (also <, >=, <=; the variable must exist on the Blueprint, compiled), or "" to build
	 * the rule yourself in GetSubGraph(transition). CrossfadeDuration in seconds.
	 */
	UFUNCTION(BlueprintCallable, Category = "Houdini Agent|AnimGraph")
	static UEdGraphNode* AddTransition(UEdGraphNode* From, UEdGraphNode* To, const FString& Rule, float CrossfadeDuration = 0.2f);

	/** Replace a transition's rule (same forms as AddTransition). */
	UFUNCTION(BlueprintCallable, Category = "Houdini Agent|AnimGraph")
	static bool SetTransitionRule(UEdGraphNode* Transition, const FString& Rule);

	/** The graph inside a state machine, state or transition node. */
	UFUNCTION(BlueprintCallable, Category = "Houdini Agent|AnimGraph")
	static UEdGraph* GetSubGraph(UEdGraphNode* Node);

	/**
	 * Add an anim node to an anim graph (AnimGraph or a state's graph). NodeClass: an AnimGraphNode class
	 * (unreal.AnimGraphNode_BlendListByBool, AnimGraphNode_LayeredBoneBlend, AnimGraphNode_Slot ...), or None with an
	 * Animation to get its player node (sequence player, blend space player ...).
	 */
	UFUNCTION(BlueprintCallable, Category = "Houdini Agent|AnimGraph")
	static UEdGraphNode* AddAnimNode(UEdGraph* Graph, UClass* NodeClass, UAnimationAsset* Animation, FVector2D Position);

	/**
	 * "entry -> State", "state Name: <what feeds its pose>", "From -> To [rule]" lines describing a state machine.
	 */
	UFUNCTION(BlueprintCallable, Category = "Houdini Agent|AnimGraph")
	static TArray<FString> DescribeStateMachine(UEdGraphNode* StateMachine);
};
