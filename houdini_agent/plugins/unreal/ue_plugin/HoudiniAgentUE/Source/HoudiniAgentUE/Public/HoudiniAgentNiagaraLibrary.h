#pragma once

#include "CoreMinimal.h"
#include "Kismet/BlueprintFunctionLibrary.h"
#include "HoudiniAgentNiagaraLibrary.generated.h"

class UNiagaraComponent;
class UNiagaraSystem;

/**
 * Niagara user parameters the UE Python API cannot list or edit (Python: unreal.HoudiniAgentNiagaraLibrary).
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
};
