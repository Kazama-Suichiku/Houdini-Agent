#pragma once

#include "CoreMinimal.h"
#include "Kismet/BlueprintFunctionLibrary.h"
#include "SceneTypes.h"
#include "HoudiniAgentMaterialLibrary.generated.h"

class UMaterial;
class UMaterialExpression;
class UMaterialInterface;

/**
 * Reading and editing material graphs where the UE Python API cannot (Python: unreal.HoudiniAgentMaterialLibrary).
 * The expression list of a material / material function is not visible to Python, and nothing in Python returns
 * shader compile errors. Calls return None / False / an empty value on failure;
 * unreal.HoudiniAgentLandscapeLibrary.get_last_error() tells why. Nothing here recompiles: after editing call
 * unreal.MaterialEditingLibrary.recompile_material(material) (update_material_function for a function), then
 * GetCompileErrors.
 */
UCLASS()
class HOUDINIAGENTUE_API UHoudiniAgentMaterialLibrary : public UBlueprintFunctionLibrary
{
	GENERATED_BODY()

public:
	/**
	 * The whole graph of a Material or MaterialFunction as JSON: settings (domain, blend mode, shading model, two
	 * sided ...), "outputs" (material property -> node / output pin), "nodes" (name, class, position, description,
	 * caption, editable properties as UE text (long values cut), every input with its source node / output pin when
	 * connected, output pin names; function calls also give "function"), and "comments" (with the nodes inside).
	 * Node names are what FindNode and the other calls take. Unconnected nodes are included.
	 */
	UFUNCTION(BlueprintCallable, Category = "Houdini Agent|Material")
	static FString DescribeGraph(UObject* MaterialOrFunction);

	/**
	 * One node in full as JSON: like a DescribeGraph node, plus every editable property with its C++ type, its
	 * current value as UE text (uncut, e.g. a Custom node's Code) and, for enums, the allowed values.
	 */
	UFUNCTION(BlueprintCallable, Category = "Houdini Agent|Material")
	static FString DescribeNode(UObject* MaterialOrFunction, const FString& Name);

	/** The expression (or comment) named Name in a Material / MaterialFunction, e.g. "MaterialExpressionMultiply_3". */
	UFUNCTION(BlueprintCallable, Category = "Houdini Agent|Material")
	static UMaterialExpression* FindNode(UObject* MaterialOrFunction, const FString& Name);

	/**
	 * Set an editable property of a node from UE text, the same form DescribeNode prints: "0.5", "(R=1,G=0,B=0,A=1)",
	 * "SAMPLERTYPE_Normal", "/Game/T/T_Rock.T_Rock", "True" ... Runs the node's edit hooks (a function call node
	 * rebuilds its pins when MaterialFunction changes).
	 */
	UFUNCTION(BlueprintCallable, Category = "Houdini Agent|Material")
	static bool SetNodeProperty(UMaterialExpression* Node, const FString& PropertyName, const FString& Value);

	/**
	 * Shader compile errors of a material or material instance for the editor's shader platform, waiting for a
	 * compile that is still running. Each entry is "message" or "message [node: <name>]" when the engine knows the
	 * failing node. Empty = compiles fine. Recompile first (MaterialEditingLibrary.recompile_material) after editing.
	 * Headless editors (-nullrhi) compile nothing and always return empty.
	 */
	UFUNCTION(BlueprintCallable, Category = "Houdini Agent|Material")
	static TArray<FString> GetCompileErrors(UMaterialInterface* Material);

	/** Disconnect input InputName ("A", "B", "UVs", "Alpha" ...; "" = first input) of a node. */
	UFUNCTION(BlueprintCallable, Category = "Houdini Agent|Material")
	static bool DisconnectInput(UMaterialExpression* Node, const FString& InputName);

	/** Disconnect a material output (BaseColor, Normal, EmissiveColor ...). */
	UFUNCTION(BlueprintCallable, Category = "Houdini Agent|Material")
	static bool DisconnectProperty(UMaterial* Material, EMaterialProperty Property);

	/** Move a node in the material editor graph. */
	UFUNCTION(BlueprintCallable, Category = "Houdini Agent|Material")
	static bool SetNodePosition(UMaterialExpression* Node, int32 X, int32 Y);

	/** Add a comment box (Text, top-left X / Y, size W / H) to a Material / MaterialFunction. */
	UFUNCTION(BlueprintCallable, Category = "Houdini Agent|Material")
	static UMaterialExpression* AddComment(UObject* MaterialOrFunction, const FString& Text, int32 X, int32 Y, int32 W, int32 H);

	/**
	 * Move a group of nodes into a new MaterialFunction asset (FunctionPath, e.g. /Game/Materials/Functions/MF_Snow,
	 * must not exist) and put a call to it in their place: every link coming in becomes a function input, every link
	 * going out (to other nodes or to material outputs) a function output, named after the node they come from and
	 * typed from it. The function is created but not saved. Returns the new function call node.
	 */
	UFUNCTION(BlueprintCallable, Category = "Houdini Agent|Material")
	static UMaterialExpression* CollapseToFunction(UObject* MaterialOrFunction, const TArray<FString>& NodeNames, const FString& FunctionPath);

	/** An in-memory copy of a Material / MaterialFunction (graph and settings) to roll back to with Restore. */
	UFUNCTION(BlueprintCallable, Category = "Houdini Agent|Material")
	static UObject* Snapshot(UObject* MaterialOrFunction);

	/**
	 * Overwrite a Material / MaterialFunction in place with a Snapshot of it (instances and meshes keep pointing at
	 * it). Returns the restored object; recompile / update it afterwards. The asset is left unsaved.
	 */
	UFUNCTION(BlueprintCallable, Category = "Houdini Agent|Material")
	static UObject* Restore(UObject* MaterialOrFunction, UObject* SnapshotObject);
};
