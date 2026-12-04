#pragma once

#include "CoreMinimal.h"
#include "Kismet/BlueprintFunctionLibrary.h"
#include "HoudiniAgentBlueprintGraphLibrary.generated.h"

class UBlueprint;
class UEdGraph;
class UEdGraphNode;

/**
 * Reading and batch-editing Blueprint graphs as a whole (Python: unreal.HoudiniAgentBlueprintGraphLibrary), on top of the
 * single-node calls in HoudiniAgentBlueprintLibrary. Graphs are addressed by path: a top-level graph name (EventGraph,
 * a function, a macro) followed by "/<collapsed graph>" segments. Nodes are addressed by object name
 * (K2Node_CallFunction_3), unique inside their graph. Calls return None / False / empty on failure;
 * unreal.HoudiniAgentLandscapeLibrary.get_last_error() tells why.
 */
UCLASS()
class HOUDINIAGENTUE_API UHoudiniAgentBlueprintGraphLibrary : public UBlueprintFunctionLibrary
{
	GENERATED_BODY()

public:
	/**
	 * Blueprint overview as JSON: parent class, status, "graphs" (path, kind: event / function / macro / collapsed /
	 * dispatcher / interface, node count, nested graphs), "variables" (name, type, category, default, instance editable,
	 * expose on spawn), "components" (name, class, parent), "interfaces".
	 */
	UFUNCTION(BlueprintCallable, Category = "Houdini Agent|Blueprint Graph")
	static FString DescribeBlueprint(UBlueprint* Blueprint);

	/** The graph at Path ("EventGraph", "MyFunction", "EventGraph/Collapsed Graph"); case-insensitive. */
	UFUNCTION(BlueprintCallable, Category = "Houdini Agent|Blueprint Graph")
	static UEdGraph* FindGraph(UBlueprint* Blueprint, const FString& Path);

	/** Path of a graph inside its Blueprint (inverse of FindGraph). */
	UFUNCTION(BlueprintCallable, Category = "Houdini Agent|Blueprint Graph")
	static FString GraphPath(UEdGraph* Graph);

	/**
	 * Every node of a graph as JSON: name, class, title, position, comment, what it refers to (function "Class.Func",
	 * variable, event, macro, struct, cast target, collapsed graph path), compiler message, and its visible pins
	 * (name, direction, type, default, links "Node.pin"). Comment boxes list the nodes inside them.
	 */
	UFUNCTION(BlueprintCallable, Category = "Houdini Agent|Blueprint Graph")
	static FString DescribeGraph(UEdGraph* Graph);

	/** One node in full as JSON: like DescribeGraph, plus hidden / advanced pins, tooltip and the node's editable properties. */
	UFUNCTION(BlueprintCallable, Category = "Houdini Agent|Blueprint Graph")
	static FString DescribeNode(UEdGraphNode* Node);

	/** Node named Name in Graph. */
	UFUNCTION(BlueprintCallable, Category = "Houdini Agent|Blueprint Graph")
	static UEdGraphNode* FindNode(UEdGraph* Graph, const FString& Name);

	/** Nodes selected in the open Blueprint editor of this Blueprint, as "graph path\tnode name"; empty when it is not open. */
	UFUNCTION(BlueprintCallable, Category = "Houdini Agent|Blueprint Graph")
	static TArray<FString> GetSelectedNodes(UBlueprint* Blueprint);

	/**
	 * Node types the graph's context menu offers whose title / category / keywords contain every word of Query, as
	 * JSON [{id, title, category, node_class, call?, variable?}], best matches first. Pass id to AddNodeByTypeId.
	 */
	UFUNCTION(BlueprintCallable, Category = "Houdini Agent|Blueprint Graph")
	static FString SearchNodeTypes(UEdGraph* Graph, const FString& Query, int32 MaxResults);

	/** Place the node type with this id (from SearchNodeTypes) the way the context menu does. */
	UFUNCTION(BlueprintCallable, Category = "Houdini Agent|Blueprint Graph")
	static UEdGraphNode* AddNodeByTypeId(UEdGraph* Graph, const FString& Id, FVector2D Position);

	/**
	 * Place a node of NodeClass (e.g. K2Node_IfThenElse, K2Node_ExecutionSequence, K2Node_DynamicCast, K2Node_MakeStruct,
	 * K2Node_BreakStruct, K2Node_Select, K2Node_SwitchEnum, K2Node_SwitchInteger), with Properties set before its pins are
	 * made, as UE text: TargetType=/Script/Engine.Character, StructType=/Script/CoreUObject.Vector, Enum=/Script/Engine.ECollisionChannel.
	 */
	UFUNCTION(BlueprintCallable, Category = "Houdini Agent|Blueprint Graph")
	static UEdGraphNode* AddNodeOfClass(UEdGraph* Graph, UClass* NodeClass, const TMap<FString, FString>& Properties, FVector2D Position);

	/**
	 * Place a macro: MacroName from LibraryPath (a Blueprint macro library; "" = the engine StandardMacros: ForEachLoop,
	 * ForLoop, ForEachLoopWithBreak, WhileLoop, DoOnce, DoN, FlipFlop, Gate, IsValid ...), or one of the Blueprint's own macros.
	 */
	UFUNCTION(BlueprintCallable, Category = "Houdini Agent|Blueprint Graph")
	static UEdGraphNode* AddMacroNode(UEdGraph* Graph, const FString& MacroName, const FString& LibraryPath, FVector2D Position);

	/** Break the one link FromNode.FromPin – ToNode.ToPin. */
	UFUNCTION(BlueprintCallable, Category = "Houdini Agent|Blueprint Graph")
	static bool BreakLink(UEdGraphNode* FromNode, const FString& FromPin, UEdGraphNode* ToNode, const FString& ToPin);

	/** Move a node. */
	UFUNCTION(BlueprintCallable, Category = "Houdini Agent|Blueprint Graph")
	static bool MoveNode(UEdGraphNode* Node, int32 X, int32 Y);

	/** Comment box with Text around the given nodes (none: at X / Y with size W x H). */
	UFUNCTION(BlueprintCallable, Category = "Houdini Agent|Blueprint Graph")
	static UEdGraphNode* AddComment(UEdGraph* Graph, const FString& Text, const TArray<UEdGraphNode*>& Nodes, int32 X, int32 Y, int32 W, int32 H);

	/**
	 * Add a member variable. Type: bool, byte, int, int64, float, double, string, name, text, vector, rotator, transform,
	 * linearcolor, a struct / enum path (/Script/CoreUObject.Vector2D), object:<class path>, class:<class path>,
	 * softobject:<class path>; prefix "array:" / "set:" for containers. Default is UE text ("" = type default).
	 */
	UFUNCTION(BlueprintCallable, Category = "Houdini Agent|Blueprint Graph")
	static bool AddVariable(UBlueprint* Blueprint, const FString& Name, const FString& Type, const FString& DefaultValue,
		bool bInstanceEditable, const FString& Category);

	/**
	 * Move nodes of Graph into a new function (bToFunction) or a collapsed graph, wired the way the editor's
	 * "Collapse to Function" / "Collapse Nodes" do, and rename it NewName. Opens the Blueprint editor if needed.
	 * Returns the node that now stands in their place (function call or collapsed node).
	 */
	UFUNCTION(BlueprintCallable, Category = "Houdini Agent|Blueprint Graph")
	static UEdGraphNode* CollapseNodes(UBlueprint* Blueprint, UEdGraph* Graph, const TArray<UEdGraphNode*>& Nodes, const FString& NewName, bool bToFunction);

	/**
	 * Text snapshot of the Blueprint's graphs (every node of every event graph / function / macro as T3D, the way copy
	 * and paste does) and member variables, for RestoreGraphs. Components and class settings are not included.
	 */
	UFUNCTION(BlueprintCallable, Category = "Houdini Agent|Blueprint Graph")
	static FString SnapshotGraphs(UBlueprint* Blueprint);

	/**
	 * Put the Blueprint's graphs and variables back to a SnapshotGraphs text: graphs added since are removed, graphs
	 * removed since are recreated, every graph's nodes are replaced by the snapshot's (same node names). Not compiled.
	 */
	UFUNCTION(BlueprintCallable, Category = "Houdini Agent|Blueprint Graph")
	static bool RestoreGraphs(UBlueprint* Blueprint, const FString& Snapshot);

	/**
	 * Compile and report as JSON: status, "messages" (severity, text) and "nodes" (graph path, node, title, severity,
	 * message) for every node the compiler flagged.
	 */
	UFUNCTION(BlueprintCallable, Category = "Houdini Agent|Blueprint Graph")
	static FString CompileReport(UBlueprint* Blueprint);
};
