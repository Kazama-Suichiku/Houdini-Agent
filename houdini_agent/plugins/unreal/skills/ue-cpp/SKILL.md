---
name: ue-cpp
description: Unreal C++ in the user's project with the ue_cpp_* tools — when to write C++ instead of Blueprint, creating classes (correct export macro, includes, Build.cs dependencies), the compile routes (Live Coding for .cpp-only changes, full UnrealBuildTool build with editor restart for headers / new files), reading compile errors, rules that keep C++ memory safe under Unreal's garbage collector, performance defaults, and recovering from a crash. Load before writing or changing any C++ in a UE project. Verified on UE 5.7 and 5.5.
license: Proprietary
metadata:
  author: houdini-agent
  version: "1.0"
  version_ue: "5.7"
---

# Unreal C++

Tools: `ue_cpp_info` (modules, classes, toolchain, what changed, next build route; `class=` gives module + include of any class), `ue_cpp_new_class`, `ue_cpp_build`, `ue_cpp_restore`. Write code with `write_file` / `edit_file`. Check the engine's real API with `ue_api_search` / `ue_api_describe` (Python names map to C++: `get_actor_location` → `GetActorLocation`) and, for exact signatures, the engine headers (`ue_status` → `debug.engine_source`, `grep_files`).

## C++ or Blueprint
- C++: logic, algorithms, anything per-frame or over many objects, systems that need review / diff. Expose to Blueprint with `UFUNCTION(BlueprintCallable)` and `UPROPERTY(EditAnywhere, BlueprintReadWrite)`.
- Blueprint: a thin subclass of the C++ class that picks meshes / materials / sounds and tunes values; Animation Blueprints, Widget Blueprints; projects whose owners only use Blueprint (ask before turning a Blueprint-only project into a C++ project: it then needs Visual Studio to open).
- Pattern: `AWeapon` (C++, all behaviour) → `BP_Rifle` (Blueprint child, assets and numbers).

## Workflow
1. `ue_cpp_info` — modules, existing classes, `msvc` (Visual Studio C++ toolchain present?), `next_build`.
2. `ue_cpp_new_class(name, parent)` for each new class; it writes the boilerplate and adds the parent's module to Build.cs. In a Blueprint-only project it first creates the game module and targets.
3. Write the code. Unknown class? `ue_cpp_info(class="UNiagaraComponent")` → `include` for `#include`, `module` for Build.cs (`edit_file` on the module's `.Build.cs`, `PublicDependencyModuleNames`).
4. `ue_cpp_build` — picks the route itself:
   - only `.cpp` changed → Live Coding, seconds, editor keeps running. Objects already in the level keep their old state; reopen the level or respawn to run new BeginPlay code.
   - header, new / deleted file, Build.cs, new module → full build: saves everything, closes the editor, builds, reopens. On failure the editor stays closed; fix and call `ue_cpp_build` again.
5. Errors come as file / line / code / snippet / hint. Fix the first ones first (later errors are often caused by them). LNK2019 / LNK2001 = missing Build.cs module or a declared-but-not-implemented function; C2065 / C3861 / C2027 / C1083 = missing include.
6. `checks` in the result: memory-safety and performance findings in the files you changed — fix them before moving on.
7. Test in the editor: spawn the class (`ue_spawn_actor` with `class_name="/Script/<Module>.<Class>"`), call its functions from `ue_execute_python`, look with `ue_capture_viewport`.
8. Wrong direction → `ue_cpp_restore` (source checkpoints from every successful build), then `ue_cpp_build`.

## Memory safety (Unreal's garbage collector)
- Every `UObject*` / `AActor*` member (and containers of them) needs `UPROPERTY()`; use `TObjectPtr<T>`. Without it the GC does not see the reference: the object is freed and the pointer dangles → crash later, somewhere else.
- References you must not keep alive: `TWeakObjectPtr<T>`, check `IsValid()` / `.Get()` before use. Assets by path: `TSoftObjectPtr<T>`.
- Never `new` / `delete` UObjects: `NewObject<T>(Outer)`, `GetWorld()->SpawnActor<T>()`, `CreateDefaultSubobject<T>()` (constructor only), `Destroy()`.
- `IsValid(Ptr)` before using anything that can be destroyed (actors, components, results of `Cast<>`, `GetOwner()`, `FindComponentByClass`).
- Unbind what you bind: timers (`GetWorldTimerManager().ClearAllTimersForObject(this)`), delegates (`RemoveDynamic` / `RemoveAll(this)`) in `EndPlay`. Lambdas capturing `this`: capture a `TWeakObjectPtr` instead.
- Plain C++ objects (non-UObject): `TUniquePtr` / `TSharedPtr`, not raw `new`.
- No UObject access from other threads (async tasks): copy the data you need on the game thread, send results back with `AsyncTask(ENamedThreads::GameThread, …)`.

## Performance defaults
- Actors and components are generated with ticking off. Turn it on only for real per-frame work; otherwise timers (`FTimerHandle`) or events.
- Never in Tick: `GetAllActorsOfClass`, `FindObject`, `LoadObject`, `Cast` chains over many actors, string building. Cache in BeginPlay.
- Many identical meshes → `UInstancedStaticMeshComponent` / `UHierarchicalInstancedStaticMeshComponent`, not one actor each.
- Containers: `Reserve()` before filling, iterate by reference (`for (const FFoo& X : Array)`).
- Measure instead of guessing: frame time / GPU / draw calls through the helper plugin (`ue-lighting-render`).

## Boilerplate reference
```text
UCLASS(Blueprintable)                    // ue_cpp_new_class writes this part
class MYGAME_API ADoor : public AActor
{
	GENERATED_BODY()
public:
	ADoor();
	UFUNCTION(BlueprintCallable, Category = "Door")
	void Open();
	UPROPERTY(EditAnywhere, BlueprintReadWrite, Category = "Door")
	float OpenAngle = 90.f;
protected:
	virtual void BeginPlay() override;
	virtual void EndPlay(const EEndPlayReason::Type Reason) override;
private:
	UPROPERTY(VisibleAnywhere)
	TObjectPtr<UStaticMeshComponent> Mesh;
	FTimerHandle CloseTimer;
};
```
Components in the constructor: `Mesh = CreateDefaultSubobject<UStaticMeshComponent>(TEXT("Mesh")); SetRootComponent(Mesh);`. `BlueprintNativeEvent` needs `Foo_Implementation` in the .cpp; `BlueprintImplementableEvent` has no C++ body.

## Crashes
- Editor crashed while running new code (Live Coding or after reopening): `ue_status` → `debug.recent_crashes` → newest folder's log / callstack → the frame in the project's module names the function; usually a null or dangling pointer. Fix, then `ue_setup(action="launch")` (it rebuilds first when the last build was Live Coding).
- A Live Coding patch lives only in that editor process. The Agent rebuilds before it reopens the project; a user who reopens it themselves must run `ue_cpp_build(mode="full")` first, otherwise the editor runs the old code.
- Full builds limit parallel compiles to the free commit memory and stop when the system runs low; close other heavy programs if `ue_cpp_build` reports that.
