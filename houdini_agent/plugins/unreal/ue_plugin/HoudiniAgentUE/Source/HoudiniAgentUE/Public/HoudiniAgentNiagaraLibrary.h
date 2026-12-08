#pragma once

#include "CoreMinimal.h"
#include "Kismet/BlueprintFunctionLibrary.h"
#include "HoudiniAgentNiagaraLibrary.generated.h"

class UNiagaraComponent;
class UNiagaraEmitter;
class UNiagaraScript;
class UNiagaraSystem;

/**
 * Niagara editing the UE Python API cannot do (Python: unreal.HoudiniAgentNiagaraLibrary): user parameters, and the
 * system editor's stack — emitters, modules and their inputs, renderers, compiling.
 * Parameter names are given without the "User." prefix. Values use text form: numbers ("1.5", "7"), "true" /
 * "false", structs ("(X=1,Y=2,Z=3)", "(R=1,G=0,B=0,A=1)"), enum entry names, asset paths for object parameters.
 * Data interface parameters (arrays, static mesh, texture ...) are listed but not edited here.
 * Failures return False / empty; HoudiniAgentLandscapeLibrary.get_last_error() tells why.
 */
UCLASS()
class HOUDINIAGENTUE_API UHoudiniAgentNiagaraLibrary : public UBlueprintFunctionLibrary
{
	GENERATED_BODY()

public:
	/** "Name: Type = value" for every user parameter of a Niagara system asset. */
	UFUNCTION(BlueprintCallable, Category = "Houdini Agent|Niagara")
	static TArray<FString> GetUserParameters(UNiagaraSystem* System);

	/** Change a user parameter's default on the system asset (what the asset's User Parameters panel edits). */
	UFUNCTION(BlueprintCallable, Category = "Houdini Agent|Niagara")
	static bool SetUserParameterDefault(UNiagaraSystem* System, FName Name, const FString& Value);

	/**
	 * Add a user parameter to a system asset. Type: float, int, bool, vector2, vector, vector4, color, position,
	 * quat, object, or "enum:/Script/Module.EnumName" / "enum:/Game/.../MyEnum.MyEnum". Value optional.
	 */
	UFUNCTION(BlueprintCallable, Category = "Houdini Agent|Niagara")
	static bool AddUserParameter(UNiagaraSystem* System, FName Name, const FString& Type, const FString& Value);

	/** Remove a user parameter from a system asset. */
	UFUNCTION(BlueprintCallable, Category = "Houdini Agent|Niagara")
	static bool RemoveUserParameter(UNiagaraSystem* System, FName Name);

	/**
	 * Override a user parameter on a placed component with the parameter's own type (works for enum and object
	 * parameters, unlike the set_variable_* setters), saved with the level like an override in the Details panel.
	 */
	UFUNCTION(BlueprintCallable, Category = "Houdini Agent|Niagara")
	static bool SetComponentParameter(UNiagaraComponent* Component, FName Name, const FString& Value);

	/** The component's current value of a user parameter (its override, else the system default), as text. */
	UFUNCTION(BlueprintCallable, Category = "Houdini Agent|Niagara")
	static FString GetComponentParameter(UNiagaraComponent* Component, FName Name);

	// ---- Emitters, modules, renderers (the system editor's stack) ----
	// Emitter = the emitter's name in the system; None / "" = the system's own stack (System Spawn / Update).
	// Module = the module's name in the stack ("CurlNoiseForce", "ScaleColor001") or its display name ("Curl Noise Force").
	// Stage = SystemSpawn, SystemUpdate, EmitterSpawn, EmitterUpdate, ParticleSpawn, ParticleUpdate.
	// Edits leave the system uncompiled: call CompileSystem at the end, then save the asset.

	/** Emitter names of the system ("Name (disabled)" for disabled ones). */
	UFUNCTION(BlueprintCallable, Category = "Houdini Agent|Niagara")
	static TArray<FString> GetEmitters(UNiagaraSystem* System);

	/**
	 * Add a copy of an emitter asset, e.g. /Niagara/DefaultAssets/Templates/Emitters/Fountain.Fountain or one of your own.
	 * Name is optional (default: the asset's name, made unique). Returns the emitter's name in the system.
	 */
	UFUNCTION(BlueprintCallable, Category = "Houdini Agent|Niagara")
	static FString AddEmitter(UNiagaraSystem* System, UNiagaraEmitter* Emitter, FName Name);

	/** Remove an emitter from the system. */
	UFUNCTION(BlueprintCallable, Category = "Houdini Agent|Niagara")
	static bool RemoveEmitter(UNiagaraSystem* System, FName Emitter);

	/** Enable / disable an emitter. */
	UFUNCTION(BlueprintCallable, Category = "Houdini Agent|Niagara")
	static bool SetEmitterEnabled(UNiagaraSystem* System, FName Emitter, bool bEnabled);

	/** Rename an emitter (the name is made unique in the system). */
	UFUNCTION(BlueprintCallable, Category = "Houdini Agent|Niagara")
	static bool RenameEmitter(UNiagaraSystem* System, FName Emitter, FName NewName);

	/** "Stage: Module" for every module of an emitter's stack (or the system stack), in stack order; " (disabled)" if off. */
	UFUNCTION(BlueprintCallable, Category = "Houdini Agent|Niagara")
	static TArray<FString> GetModules(UNiagaraSystem* System, FName Emitter);

	/**
	 * Add a module script (e.g. /Niagara/Modules/Update/Forces/CurlNoiseForce.CurlNoiseForce) to a stage.
	 * Index: position among the stage's modules, -1 = last. Returns the module's name in the stack.
	 */
	UFUNCTION(BlueprintCallable, Category = "Houdini Agent|Niagara")
	static FString AddModule(UNiagaraSystem* System, FName Emitter, const FString& Stage, UNiagaraScript* Module, int32 Index = -1);

	/** Remove a module from the stack (with its input overrides). */
	UFUNCTION(BlueprintCallable, Category = "Houdini Agent|Niagara")
	static bool RemoveModule(UNiagaraSystem* System, FName Emitter, const FString& Module);

	/** Enable / disable a module. */
	UFUNCTION(BlueprintCallable, Category = "Houdini Agent|Niagara")
	static bool SetModuleEnabled(UNiagaraSystem* System, FName Emitter, const FString& Module, bool bEnabled);

	/**
	 * "Input: Type = value" for every input of a module. Values: a constant, "=Namespace.Param" when linked to a
	 * parameter, "dynamic <name>" for a dynamic input, an asset path for object inputs.
	 */
	UFUNCTION(BlueprintCallable, Category = "Houdini Agent|Niagara")
	static TArray<FString> GetModuleInputs(UNiagaraSystem* System, FName Emitter, const FString& Module);

	/**
	 * Set a module input (name as in GetModuleInputs). Value: a constant in text form ("2.5", "true", "(X=0,Y=0,Z=-980)",
	 * "(R=1,G=0.5,B=0,A=1)", an enum entry); "=User.Speed" / "=Particles.Age" ... links it to a parameter of the same
	 * type; "dynamic:/Niagara/.../SomeDynamicInput.SomeDynamicInput" sets a dynamic input; an asset path for object
	 * inputs; "" resets the input to the module's default.
	 */
	UFUNCTION(BlueprintCallable, Category = "Houdini Agent|Niagara")
	static bool SetModuleInput(UNiagaraSystem* System, FName Emitter, const FString& Module, const FString& Input, const FString& Value);

	/** "index: RendererClass" for every renderer of an emitter (" (disabled)" if off). */
	UFUNCTION(BlueprintCallable, Category = "Houdini Agent|Niagara")
	static TArray<FString> GetRenderers(UNiagaraSystem* System, FName Emitter);

	/**
	 * Add a renderer: "sprite", "mesh", "ribbon", "light", "component", "decal", "volume", or a renderer class name /
	 * path (most renderer classes are not exposed to Python as unreal.* types). Returns its index, -1 on failure.
	 */
	UFUNCTION(BlueprintCallable, Category = "Houdini Agent|Niagara")
	static int32 AddRenderer(UNiagaraSystem* System, FName Emitter, const FString& RendererType);

	/** Remove the renderer at Index. */
	UFUNCTION(BlueprintCallable, Category = "Houdini Agent|Niagara")
	static bool RemoveRenderer(UNiagaraSystem* System, FName Emitter, int32 Index);

	/**
	 * A renderer property in Unreal text form, e.g. Material = "/Game/M/M_Spark.M_Spark", bIsEnabled = "false",
	 * Meshes = "((Mesh=\"/Game/SM/SM_Rock.SM_Rock\"))", SortMode = "ViewDistance". Get returns the same form.
	 */
	UFUNCTION(BlueprintCallable, Category = "Houdini Agent|Niagara")
	static bool SetRendererProperty(UNiagaraSystem* System, FName Emitter, int32 Index, const FString& Property, const FString& Value);

	UFUNCTION(BlueprintCallable, Category = "Houdini Agent|Niagara")
	static FString GetRendererProperty(UNiagaraSystem* System, FName Emitter, int32 Index, const FString& Property);

	/** Compile the system and wait. False if a script failed; get_last_error() then lists the compile errors. */
	UFUNCTION(BlueprintCallable, Category = "Houdini Agent|Niagara")
	static bool CompileSystem(UNiagaraSystem* System);

	// ---- Stack issues (the warnings / errors and their one-click fixes the system editor's stack shows) ----

	/**
	 * Every issue of the system stack and all emitter stacks (modules, inputs, renderers, emitter / system properties,
	 * validation rules), one line each: "<id> | Error|Warning|Info | <where> | <description> | fixes: 0: <fix>; 1: ...".
	 * <id> = "<System or emitter name>:<hash>", stable while the system is unchanged. Fixes marked "[link]" only
	 * navigate the editor UI and cannot be applied here. Empty = no issues (check get_last_error() for failures).
	 */
	UFUNCTION(BlueprintCallable, Category = "Houdini Agent|Niagara")
	static TArray<FString> GetStackIssues(UNiagaraSystem* System);

	/**
	 * Run fix FixIndex of the issue IssueId (from GetStackIssues), then compile the system and wait. False if the
	 * issue / fix is unknown, the fix is a [link], or the system fails to compile afterwards (the fix was applied).
	 */
	UFUNCTION(BlueprintCallable, Category = "Houdini Agent|Niagara")
	static bool ApplyStackIssueFix(UNiagaraSystem* System, const FString& IssueId, int32 FixIndex);
};
