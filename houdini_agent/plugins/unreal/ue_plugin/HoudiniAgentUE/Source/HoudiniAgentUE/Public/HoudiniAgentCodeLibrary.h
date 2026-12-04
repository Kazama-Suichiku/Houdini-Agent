#pragma once

#include "CoreMinimal.h"
#include "Kismet/BlueprintFunctionLibrary.h"
#include "HoudiniAgentCodeLibrary.generated.h"

/**
 * C++ work on the open project (Python: unreal.HoudiniAgentCodeLibrary): what to include / depend on for an engine or
 * project class, and Live Coding. On failure calls return "" ; unreal.HoudiniAgentLandscapeLibrary.get_last_error()
 * tells why.
 */
UCLASS()
class HOUDINIAGENTUE_API UHoudiniAgentCodeLibrary : public UBlueprintFunctionLibrary
{
	GENERATED_BODY()

public:
	/**
	 * A native class by name ("Actor", "AActor", "UActorComponent", "/Script/Engine.Actor") as JSON: name with prefix,
	 * C++ name, module (what goes into Build.cs), include path (what goes into #include), header file on disk,
	 * parent chain, abstract / blueprintable / deprecated flags. "" when there is no such native class.
	 */
	UFUNCTION(BlueprintCallable, Category = "Houdini Agent|Code")
	static FString DescribeClass(const FString& ClassName);

	/**
	 * Live Coding state as JSON: available (Windows editor with the module), enabled for this session, can_enable and
	 * why not, started, compiling, and the project's code modules that are loaded right now.
	 */
	UFUNCTION(BlueprintCallable, Category = "Houdini Agent|Code")
	static FString LiveCodingStatus();

	/**
	 * Compile changed .cpp files with Live Coding and patch them into the running editor, waiting until it is done
	 * (the editor does not respond meanwhile). Returns Success, NoChanges, Failure, Cancelled, CompileStillActive or
	 * NotStarted. Compiler output goes to the UnrealBuildTool log (%LOCALAPPDATA%/UnrealBuildTool/Log.txt).
	 */
	UFUNCTION(BlueprintCallable, Category = "Houdini Agent|Code")
	static FString LiveCodingCompile();
};
