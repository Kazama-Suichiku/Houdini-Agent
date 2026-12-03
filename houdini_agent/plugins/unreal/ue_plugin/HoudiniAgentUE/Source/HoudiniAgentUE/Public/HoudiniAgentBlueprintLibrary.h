#pragma once

#include "CoreMinimal.h"
#include "Kismet/BlueprintFunctionLibrary.h"
#include "HoudiniAgentBlueprintLibrary.generated.h"

class UBlueprint;
class UEdGraph;
class UEdGraphNode;

/**
 * Blueprint graph editing the UE Python API cannot do (Python: unreal.HoudiniAgentBlueprintLibrary): add event,
 * function call and variable nodes, wire pins, set pin defaults, list nodes / pins.
 * Graphs come from unreal.BlueprintEditorLibrary (find_event_graph / find_graph / add_function_graph).
 * Calls return None / False / empty on failure; HoudiniAgentLandscapeLibrary.get_last_error() tells why.
 * Compile afterwards with unreal.BlueprintEditorLibrary.compile_blueprint.
 */
UCLASS()
class HOUDINIAGENTUE_API UHoudiniAgentBlueprintLibrary : public UBlueprintFunctionLibrary
{
	GENERATED_BODY()

public:
	/**
	 * Event node for an event the parent class declares (ReceiveBeginPlay, ReceiveTick, ReceiveActorBeginOverlap ...;
	 * the C++ name, as in the Blueprint "Event BeginPlay" = ReceiveBeginPlay). Returns the existing node if the graph
	 * already has it. Names the parent class does not declare make a Custom Event of that name.
	 */
	UFUNCTION(BlueprintCallable, Category = "Houdini Agent|Blueprint")
	static UEdGraphNode* AddEventNode(UBlueprint* Blueprint, UEdGraph* Graph, FName EventName, FVector2D Position);

	/**
	 * Function call node. FunctionOwner is the class that has the function (e.g. unreal.KismetSystemLibrary for
	 * PrintString, unreal.SceneComponent for SetRelativeLocation); None = the Blueprint's own class (its functions
	 * and inherited ones). FunctionName is the C++ / Blueprint function name (PrintString, K2_SetActorLocation ...).
	 */
	UFUNCTION(BlueprintCallable, Category = "Houdini Agent|Blueprint")
	static UEdGraphNode* AddFunctionCallNode(UEdGraph* Graph, UClass* FunctionOwner, FName FunctionName, FVector2D Position);

	/** Get (bSet = false) or Set (bSet = true) node for a member variable or component of the Blueprint. */
	UFUNCTION(BlueprintCallable, Category = "Houdini Agent|Blueprint")
	static UEdGraphNode* AddVariableNode(UEdGraph* Graph, FName VariableName, bool bSet, FVector2D Position);

	/**
	 * Connect FromNode.FromPin → ToNode.ToPin with the graph schema's rules (exec: "then" → "execute"; data: an output
	 * → an input; conversions are inserted like in the editor). Pin names are the internal or displayed names,
	 * case-insensitive (see GetNodePins).
	 */
	UFUNCTION(BlueprintCallable, Category = "Houdini Agent|Blueprint")
	static bool ConnectPins(UEdGraphNode* FromNode, const FString& FromPin, UEdGraphNode* ToNode, const FString& ToPin);

	/** Break every link of a pin. */
	UFUNCTION(BlueprintCallable, Category = "Houdini Agent|Blueprint")
	static bool BreakPinLinks(UEdGraphNode* Node, const FString& Pin);

	/**
	 * Default value of an unconnected input pin, in Blueprint text form ("Hello", "1.5", "true", "(X=1,Y=2,Z=3)",
	 * an enum entry name); object / class pins take an asset or class path ("/Game/M/SM_Rock.SM_Rock").
	 */
	UFUNCTION(BlueprintCallable, Category = "Houdini Agent|Blueprint")
	static bool SetPinDefault(UEdGraphNode* Node, const FString& Pin, const FString& Value);

	/** "name: direction type [= default] [-> linked node.pin, ...]" for every visible pin of a node. */
	UFUNCTION(BlueprintCallable, Category = "Houdini Agent|Blueprint")
	static TArray<FString> GetNodePins(UEdGraphNode* Node);

	/** All nodes of a graph. */
	UFUNCTION(BlueprintCallable, Category = "Houdini Agent|Blueprint")
	static TArray<UEdGraphNode*> GetGraphNodes(UEdGraph* Graph);

	/** The node's title as the graph editor shows it (e.g. "Print String", "Event BeginPlay"). */
	UFUNCTION(BlueprintCallable, Category = "Houdini Agent|Blueprint")
	static FString GetNodeTitle(UEdGraphNode* Node);

	/** Delete a node (and its links). */
	UFUNCTION(BlueprintCallable, Category = "Houdini Agent|Blueprint")
	static bool RemoveNode(UEdGraphNode* Node);

	/**
	 * A node property in Unreal text form; dotted paths reach into structs: "Node.PlayRate" / "Node.bLoopAnimation" on
	 * an anim sequence player, "CrossfadeDuration" / "BlendMode" on a state transition, "bCommentBubbleVisible" ...
	 */
	UFUNCTION(BlueprintCallable, Category = "Houdini Agent|Blueprint")
	static bool SetNodeProperty(UEdGraphNode* Node, const FString& Path, const FString& Value);

	UFUNCTION(BlueprintCallable, Category = "Houdini Agent|Blueprint")
	static FString GetNodeProperty(UEdGraphNode* Node, const FString& Path);

	/**
	 * Compile a Blueprint (Animation Blueprints too) and report: False when it has errors, get_last_error() then lists
	 * them; on success get_last_error() lists the warnings, if any.
	 */
	UFUNCTION(BlueprintCallable, Category = "Houdini Agent|Blueprint")
	static bool CompileBlueprint(UBlueprint* Blueprint);
};
