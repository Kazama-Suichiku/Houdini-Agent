#pragma once

#include "CoreMinimal.h"
#include "Kismet/BlueprintFunctionLibrary.h"
#include "HoudiniAgentEditorLibrary.generated.h"

/** One frame of `stat unit` style timings (Python: unreal.HoudiniAgentFrameStats). */
USTRUCT(BlueprintType)
struct HOUDINIAGENTUE_API FHoudiniAgentFrameStats
{
	GENERATED_BODY()

	/** Average frame time and FPS (smoothed over the last frames). */
	UPROPERTY(BlueprintReadOnly, Category = "Houdini Agent")
	float FrameMs = 0.f;

	UPROPERTY(BlueprintReadOnly, Category = "Houdini Agent")
	float AverageFPS = 0.f;

	UPROPERTY(BlueprintReadOnly, Category = "Houdini Agent")
	float GameThreadMs = 0.f;

	UPROPERTY(BlueprintReadOnly, Category = "Houdini Agent")
	float RenderThreadMs = 0.f;

	UPROPERTY(BlueprintReadOnly, Category = "Houdini Agent")
	float RHIThreadMs = 0.f;

	/** 0 when the editor runs without a GPU (-nullrhi). */
	UPROPERTY(BlueprintReadOnly, Category = "Houdini Agent")
	float GPUMs = 0.f;

	/** Draw calls and primitives (triangles) drawn in the last rendered frame. */
	UPROPERTY(BlueprintReadOnly, Category = "Houdini Agent")
	int32 DrawCalls = 0;

	UPROPERTY(BlueprintReadOnly, Category = "Houdini Agent")
	int32 PrimitivesDrawn = 0;
};

/**
 * Editor operations the UE Python API cannot do (Python: unreal.HoudiniAgentEditorLibrary).
 * Calls return None / False / an empty value on failure; unreal.HoudiniAgentLandscapeLibrary.get_last_error() tells why.
 */
UCLASS()
class HOUDINIAGENTUE_API UHoudiniAgentEditorLibrary : public UBlueprintFunctionLibrary
{
	GENERATED_BODY()

public:
	/**
	 * Turn actors of the current level into a Level Instance (bPacked = false) or a Packed Level Actor (bPacked = true,
	 * instanced static meshes + a BP_<level> Blueprint next to the level), like Level > Create Level Instance / Packed
	 * Level Actor, without the Save As dialog. The actors move into a new level asset LevelPackageName (e.g.
	 * /Game/Levels/LI_House, must not exist), which is saved; the current level is left dirty (save it). The pivot is
	 * the bottom centre of the actors' bounds, or PivotActor's location when given. Clears the undo history. In World
	 * Partition levels the instance's contents load on the next editor tick. Returns the new level instance actor.
	 */
	UFUNCTION(BlueprintCallable, Category = "Houdini Agent|Editor")
	static AActor* CreateLevelInstance(const TArray<AActor*>& Actors, const FString& LevelPackageName, bool bPacked,
		AActor* PivotActor);

	/**
	 * Current frame timings and draw stats (what `stat unit` / `stat rhi` show). Thread / GPU times and draw counts are
	 * updated when the level viewport draws: switch it to realtime (LevelEditorSubsystem.editor_set_viewport_realtime)
	 * and read again a few frames later. Without a visible viewport they keep the last drawn frame's values.
	 */
	UFUNCTION(BlueprintCallable, Category = "Houdini Agent|Editor")
	static FHoudiniAgentFrameStats GetFrameStats();

	/**
	 * Turn the level viewports' Realtime option on / off (the viewport menu toggle; LevelEditorSubsystem's
	 * editor_set_viewport_realtime only removes a temporary override). Returns how many viewports were set.
	 */
	UFUNCTION(BlueprintCallable, Category = "Houdini Agent|Editor")
	static int32 SetViewportRealtime(bool bRealtime);

	/**
	 * The editor's "Use Less CPU when in Background": while another application has keyboard focus (even with the UE
	 * window visible), the editor drops to ~3 fps and stops viewport rendering, so frame stats are meaningless.
	 * False keeps it running at full speed. Session only (the user's saved preference is not changed). Returns the
	 * previous value, to restore afterwards.
	 */
	UFUNCTION(BlueprintCallable, Category = "Houdini Agent|Editor")
	static bool SetThrottleInBackground(bool bThrottle);

	/** Whether the editor currently has keyboard focus (what UE counts as "foreground"). */
	UFUNCTION(BlueprintCallable, Category = "Houdini Agent|Editor")
	static bool IsEditorFocused();

	/**
	 * Add a user parameter to a PCG graph (Graph Settings > User Parameters). Type: bool, int32, int64, float, double,
	 * string, name, text, vector, vector2d, rotator, transform, color, object, soft_object, class, soft_class; object
	 * types may name a class: "soft_object:/Script/Engine.StaticMesh". DefaultValue (optional) is UE text form
	 * ("1.5", "(X=1,Y=2,Z=3)", "/Game/Meshes/SM_Rock.SM_Rock"). Set values later with unreal.PCGGraphParametersHelpers.
	 */
	UFUNCTION(BlueprintCallable, Category = "Houdini Agent|Editor")
	static bool AddPCGGraphParameter(UObject* Graph, FName Name, const FString& Type, const FString& DefaultValue);

	/**
	 * Serialize level actors (with their components and property values) to the same text the editor puts on the
	 * clipboard for Copy, without touching the clipboard. Used to bring deleted actors back. Empty on failure.
	 */
	UFUNCTION(BlueprintCallable, Category = "Houdini Agent|Editor")
	static FString ExportActorsText(const TArray<AActor*>& Actors);

	/**
	 * Recreate actors from ExportActorsText output in the editor world, at their original transforms (like Paste,
	 * without the clipboard and without an offset). Returns the new actors; the previous selection is kept.
	 */
	UFUNCTION(BlueprintCallable, Category = "Houdini Agent|Editor")
	static TArray<AActor*> ImportActorsText(const FString& Text);

	/** Start recording actors spawned in the editor world (SpawnActor only: loading a map or streaming in actors does not count). */
	UFUNCTION(BlueprintCallable, Category = "Houdini Agent|Editor")
	static void BeginTrackingSpawnedActors();

	/** Stop recording; the editor-world actors spawned since BeginTrackingSpawnedActors that still exist. */
	UFUNCTION(BlueprintCallable, Category = "Houdini Agent|Editor")
	static TArray<AActor*> EndTrackingSpawnedActors();

	/** The editor world, also while Play-In-Editor runs (UnrealEditorSubsystem.get_editor_world logs an error then and returns null). */
	UFUNCTION(BlueprintCallable, Category = "Houdini Agent|Editor")
	static UWorld* GetEditorWorld();

	/** Spawn an actor of Class into World (e.g. the PIE world, which the editor actor subsystem does not spawn into). */
	UFUNCTION(BlueprintCallable, Category = "Houdini Agent|Editor")
	static AActor* SpawnActorInWorld(UWorld* World, TSubclassOf<AActor> Class, FVector Location, FRotator Rotation);
};
