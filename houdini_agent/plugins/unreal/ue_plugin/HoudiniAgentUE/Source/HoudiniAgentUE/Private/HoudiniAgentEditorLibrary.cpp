#include "HoudiniAgentEditorLibrary.h"

#include "DynamicRHI.h"
#include "Editor.h"
#include "Editor/UnrealEdEngine.h"
#include "Engine/Selection.h"
#include "UnrealEdGlobals.h"
#include "Editor/EditorPerformanceSettings.h"
#include "Misc/App.h"
#include "EditorLevelUtils.h"
#include "LevelEditorViewport.h"
#include "Engine/Blueprint.h"
#include "Engine/LevelStreamingAlwaysLoaded.h"
#include "FileHelpers.h"
#include "HoudiniAgentError.h"
#include "LevelInstance/LevelInstanceActor.h"
#include "LevelInstance/LevelInstanceSubsystem.h"
#include "Misc/PackageName.h"
#include "PackedLevelActor/PackedLevelActorBuilder.h"
#include "RenderTimer.h"
#include "RHIStats.h"
#include "StructUtils/PropertyBag.h"
#include "UObject/UnrealType.h"

extern ENGINE_API float GAverageFPS;
extern ENGINE_API float GAverageMS;

namespace
{
	/** PCG parameter type names → property bag types (object types may carry a class path after ':'). */
	bool ParsePropertyBagType(const FString& InType, EPropertyBagPropertyType& OutType, const UObject*& OutTypeObject, FString& Error)
	{
		const FString Trimmed = InType.TrimStartAndEnd();
		FString Kind = Trimmed;
		FString ClassPath;
		int32 Colon = INDEX_NONE;
		if (Trimmed.FindChar(TEXT(':'), Colon))
		{
			Kind = Trimmed.Left(Colon);
			ClassPath = Trimmed.Mid(Colon + 1).TrimStartAndEnd();
		}
		Kind = Kind.ToLower();
		OutTypeObject = nullptr;

		static const TMap<FString, EPropertyBagPropertyType> Simple = {
			{TEXT("bool"), EPropertyBagPropertyType::Bool},     {TEXT("int"), EPropertyBagPropertyType::Int32},
			{TEXT("int32"), EPropertyBagPropertyType::Int32},   {TEXT("int64"), EPropertyBagPropertyType::Int64},
			{TEXT("float"), EPropertyBagPropertyType::Float},   {TEXT("double"), EPropertyBagPropertyType::Double},
			{TEXT("string"), EPropertyBagPropertyType::String}, {TEXT("name"), EPropertyBagPropertyType::Name},
			{TEXT("text"), EPropertyBagPropertyType::Text}};
		if (const EPropertyBagPropertyType* Found = Simple.Find(Kind))
		{
			OutType = *Found;
			return true;
		}
		static const TMap<FString, UScriptStruct*> Structs = {
			{TEXT("vector"), TBaseStructure<FVector>::Get()},      {TEXT("vector2d"), TBaseStructure<FVector2D>::Get()},
			{TEXT("vector4"), TBaseStructure<FVector4>::Get()},    {TEXT("rotator"), TBaseStructure<FRotator>::Get()},
			{TEXT("transform"), TBaseStructure<FTransform>::Get()}, {TEXT("color"), TBaseStructure<FLinearColor>::Get()},
			{TEXT("soft_object_path"), TBaseStructure<FSoftObjectPath>::Get()}};
		if (UScriptStruct* const* Found = Structs.Find(Kind))
		{
			OutType = EPropertyBagPropertyType::Struct;
			OutTypeObject = *Found;
			return true;
		}
		static const TMap<FString, EPropertyBagPropertyType> Objects = {
			{TEXT("object"), EPropertyBagPropertyType::Object},         {TEXT("soft_object"), EPropertyBagPropertyType::SoftObject},
			{TEXT("class"), EPropertyBagPropertyType::Class},           {TEXT("soft_class"), EPropertyBagPropertyType::SoftClass}};
		if (const EPropertyBagPropertyType* Found = Objects.Find(Kind))
		{
			OutType = *Found;
			UClass* Class = UObject::StaticClass();
			if (!ClassPath.IsEmpty())
			{
				Class = LoadObject<UClass>(nullptr, *ClassPath);
				if (!Class)
				{
					Error = FString::Printf(TEXT("unknown class %s (use a path like /Script/Engine.StaticMesh)"), *ClassPath);
					return false;
				}
			}
			OutTypeObject = Class;
			return true;
		}
		Error = FString::Printf(TEXT("unknown parameter type '%s'"), *InType);
		return false;
	}
}

AActor* UHoudiniAgentEditorLibrary::CreateLevelInstance(const TArray<AActor*>& Actors, const FString& LevelPackageName, bool bPacked,
	AActor* PivotActor)
{
	FString& Error = HoudiniAgent::GLastError;
	Error.Reset();
	UWorld* World = GEditor ? GEditor->GetEditorWorldContext().World() : nullptr;
	ULevelInstanceSubsystem* Subsystem = World ? World->GetSubsystem<ULevelInstanceSubsystem>() : nullptr;
	if (!Subsystem)
	{
		Error = TEXT("no editor world / level instance subsystem");
		return nullptr;
	}
	TArray<AActor*> ToMove;
	for (AActor* Actor : Actors)
	{
		if (IsValid(Actor))
		{
			ToMove.AddUnique(Actor);
		}
	}
	if (ToMove.Num() == 0)
	{
		Error = TEXT("no valid actors given");
		return nullptr;
	}
	FText Reason;
	if (!FPackageName::IsValidLongPackageName(LevelPackageName, false, &Reason))
	{
		Error = FString::Printf(TEXT("bad LevelPackageName %s: %s"), *LevelPackageName, *Reason.ToString());
		return nullptr;
	}
	if (FPackageName::DoesPackageExist(LevelPackageName))
	{
		Error = FString::Printf(TEXT("%s already exists; pick a new level path"), *LevelPackageName);
		return nullptr;
	}
	if (!Subsystem->CanCreateLevelInstanceFrom(ToMove, &Reason))
	{
		Error = FString::Printf(TEXT("cannot create a level instance from these actors: %s"), *Reason.ToString());
		return nullptr;
	}

	const FString AssetName = FPackageName::GetShortName(LevelPackageName);
	const FString BPName = FPackedLevelActorBuilder::GetPackedBPPrefix() + AssetName;
	const TSoftObjectPtr<UBlueprint> BPAsset(FSoftObjectPath(FString::Printf(TEXT("%s/%s.%s"),
		*FPackageName::GetLongPackagePath(LevelPackageName), *BPName, *BPName)));
	if (bPacked && FPackageName::DoesPackageExist(BPAsset.GetLongPackageName()))
	{
		Error = FString::Printf(TEXT("%s already exists; pick a new level path"), *BPAsset.GetLongPackageName());
		return nullptr;
	}

	// ULevelInstanceSubsystem::CreateLevelInstanceFrom always goes through the modal "Save Level As" dialog (and loops
	// forever when the editor is unattended), so do the same steps with a plain save:
	// 1. pivot = bottom centre of the actors' bounds (or PivotActor); shift the actors so the pivot sits at the origin
	FBox Bounds(ForceInit);
	for (AActor* Actor : ToMove)
	{
		FBox Box = Actor->GetComponentsBoundingBox(true, true);
		Bounds += Box.IsValid ? Box : FBox(TArray<FVector>{Actor->GetActorLocation()});
	}
	FVector Pivot = Bounds.GetCenter();
	Pivot.Z = Bounds.Min.Z;
	if (PivotActor)
	{
		Pivot = PivotActor->GetActorLocation();
	}
	for (AActor* Actor : ToMove)
	{
		if (!Actor->GetAttachParentActor())
		{
			Actor->Modify();
			Actor->SetActorLocation(Actor->GetActorLocation() - Pivot);
		}
	}

	// 2. move them into a new level saved at LevelPackageName (no dialog), then take that level out of the world again
	const FString LevelFilename = FPackageName::LongPackageNameToFilename(LevelPackageName, FPackageName::GetMapPackageExtension());
	UEditorLevelUtils::FCreateNewStreamingLevelForWorldParams Params(ULevelStreamingAlwaysLoaded::StaticClass(), LevelFilename);
	Params.ActorsToMove = &ToMove;
	Params.bUseSaveAs = false;
	Params.bUseExternalActors = true;                       // what Create Level Instance does (needed to embed in WP)
	Params.bCreateWorldPartition = World->IsPartitionedWorld();
	Params.bEnableWorldPartitionStreaming = false;
	ULevelStreaming* Streaming = UEditorLevelUtils::CreateNewStreamingLevelForWorld(*World, Params);
	ULevel* NewLevel = Streaming ? Streaming->GetLoadedLevel() : nullptr;
	if (!NewLevel)
	{
		for (AActor* Actor : ToMove)
		{
			if (IsValid(Actor) && !Actor->GetAttachParentActor())
			{
				Actor->SetActorLocation(Actor->GetActorLocation() + Pivot);
			}
		}
		Error = FString::Printf(TEXT("could not create the level %s"), *LevelPackageName);
		return nullptr;
	}
	const TSoftObjectPtr<UWorld> WorldAsset(FSoftObjectPath(LevelPackageName + TEXT(".") + AssetName));
	FEditorFileUtils::SaveLevel(NewLevel);
	World->SetCurrentLevel(World->PersistentLevel);
	UEditorLevelUtils::RemoveLevelFromWorld(NewLevel, true, true);   // resets undo: the old level must not stay referenced

	// 3. place the level instance (or a packed level actor Blueprint BP_<level>) at the pivot
	AActor* Created = nullptr;
	FActorSpawnParameters Spawn;
	Spawn.OverrideLevel = World->PersistentLevel;
	if (bPacked)
	{
		UBlueprint* BP = FPackedLevelActorBuilder::CreatePackedLevelActorBlueprint(BPAsset, WorldAsset, false);
		TSharedPtr<FPackedLevelActorBuilder> Builder = FPackedLevelActorBuilder::CreateDefaultBuilder();
		if (!BP || !Builder->CreateOrUpdateBlueprint(WorldAsset, TSoftObjectPtr<UBlueprint>(BP), true, false))
		{
			Error = FString::Printf(TEXT("level %s saved, but packing it into a Blueprint failed (Output Log, LogLevelInstance)"),
				*LevelPackageName);
			return nullptr;
		}
		Created = World->SpawnActor<AActor>(BP->GeneratedClass, Pivot, FRotator::ZeroRotator, Spawn);
	}
	else if (ALevelInstance* Instance = World->SpawnActor<ALevelInstance>(Pivot, FRotator::ZeroRotator, Spawn))
	{
		Instance->SetWorldAsset(WorldAsset);
		Instance->LoadLevelInstance();
		Created = Instance;
	}
	if (!Created)
	{
		Error = FString::Printf(TEXT("level %s saved, but the level instance actor could not be spawned"), *LevelPackageName);
		return nullptr;
	}
	Created->SetActorLabel(bPacked ? BPName : AssetName);
	return Created;
}

int32 UHoudiniAgentEditorLibrary::SetViewportRealtime(bool bRealtime)
{
	HoudiniAgent::GLastError.Reset();
	int32 Count = 0;
	if (GEditor)
	{
		for (FLevelEditorViewportClient* Client : GEditor->GetLevelViewportClients())
		{
			if (Client)
			{
				Client->SetRealtime(bRealtime);
				Client->Invalidate();
				++Count;
			}
		}
	}
	if (Count == 0)
	{
		HoudiniAgent::GLastError = TEXT("no level viewport");
	}
	return Count;
}

bool UHoudiniAgentEditorLibrary::SetThrottleInBackground(bool bThrottle)
{
	HoudiniAgent::GLastError.Reset();
	UEditorPerformanceSettings* Settings = GetMutableDefault<UEditorPerformanceSettings>();
	const bool bPrevious = Settings->bThrottleCPUWhenNotForeground;
	Settings->bThrottleCPUWhenNotForeground = bThrottle;      // read every editor tick; not saved to the user's config
	return bPrevious;
}

bool UHoudiniAgentEditorLibrary::IsEditorFocused()
{
	return FApp::HasFocus();
}

FHoudiniAgentFrameStats UHoudiniAgentEditorLibrary::GetFrameStats()
{
	HoudiniAgent::GLastError.Reset();
	FHoudiniAgentFrameStats Stats;
	Stats.FrameMs = GAverageMS;
	Stats.AverageFPS = GAverageFPS;
	Stats.GameThreadMs = static_cast<float>(FPlatformTime::ToMilliseconds(GGameThreadTime));
	Stats.RenderThreadMs = static_cast<float>(FPlatformTime::ToMilliseconds(GRenderThreadTime));
	Stats.RHIThreadMs = static_cast<float>(FPlatformTime::ToMilliseconds(GRHIThreadTime));
	Stats.GPUMs = GDynamicRHI ? static_cast<float>(FPlatformTime::ToMilliseconds(RHIGetGPUFrameCycles(0))) : 0.f;
	Stats.DrawCalls = GNumDrawCallsRHI[0];
	Stats.PrimitivesDrawn = GNumPrimitivesDrawnRHI[0];
	return Stats;
}

bool UHoudiniAgentEditorLibrary::AddPCGGraphParameter(UObject* Graph, FName Name, const FString& Type, const FString& DefaultValue)
{
	FString& Error = HoudiniAgent::GLastError;
	Error.Reset();
	// Through reflection (UPCGGraph::UserParameters) so the helper does not need the PCG plugin to load.
	FStructProperty* Property = Graph ? FindFProperty<FStructProperty>(Graph->GetClass(), TEXT("UserParameters")) : nullptr;
	if (!Property || Property->Struct != FInstancedPropertyBag::StaticStruct())
	{
		Error = TEXT("not a PCG graph (no UserParameters property bag)");
		return false;
	}
	if (Name.IsNone())
	{
		Error = TEXT("need a parameter name");
		return false;
	}
	FInstancedPropertyBag* Bag = Property->ContainerPtrToValuePtr<FInstancedPropertyBag>(Graph);
	if (Bag->FindPropertyDescByName(Name))
	{
		Error = FString::Printf(TEXT("the graph already has a parameter %s"), *Name.ToString());
		return false;
	}
	EPropertyBagPropertyType BagType;
	const UObject* TypeObject = nullptr;
	if (!ParsePropertyBagType(Type, BagType, TypeObject, Error))
	{
		return false;
	}

	// Same path as adding a parameter in Graph Settings: PreEditChange → change the bag → PostEditChangeProperty, which
	// lets the graph notify its instances (PCG components) and refresh.
	Graph->Modify();
	Graph->PreEditChange(Property);
	Bag->AddProperties({FPropertyBagPropertyDesc(Name, BagType, TypeObject)});
	const FPropertyBagPropertyDesc* Desc = Bag->FindPropertyDescByName(Name);
	bool bOk = Desc && Desc->CachedProperty;
	if (bOk && !DefaultValue.IsEmpty())
	{
		void* ValuePtr = Desc->CachedProperty->ContainerPtrToValuePtr<void>(Bag->GetMutableValue().GetMemory());
		if (!Desc->CachedProperty->ImportText_Direct(*DefaultValue, ValuePtr, nullptr, PPF_None))
		{
			Error = FString::Printf(TEXT("parameter added, but the default value '%s' is not valid for type %s"), *DefaultValue, *Type);
			bOk = false;
		}
	}
	else if (!bOk)
	{
		Error = TEXT("the property bag rejected the parameter");
	}
	FPropertyChangedEvent Event(Property, EPropertyChangeType::ValueSet);
	Graph->PostEditChangeProperty(Event);
	Graph->MarkPackageDirty();
	return bOk;
}

FString UHoudiniAgentEditorLibrary::ExportActorsText(const TArray<AActor*>& Actors)
{
	HoudiniAgent::GLastError.Reset();
	TArray<AActor*> Valid;
	for (AActor* Actor : Actors)
	{
		if (IsValid(Actor))
		{
			Valid.Add(Actor);
		}
	}
	if (!GUnrealEd || Valid.Num() == 0)
	{
		HoudiniAgent::GLastError = Valid.Num() ? TEXT("not running in the editor") : TEXT("no actors given");
		return FString();
	}
	FString Text;
	GUnrealEd->CopyActors(Valid, Valid[0]->GetWorld(), &Text);
	if (Text.IsEmpty())
	{
		HoudiniAgent::GLastError = TEXT("the editor exported nothing for these actors");
	}
	return Text;
}

TArray<AActor*> UHoudiniAgentEditorLibrary::ImportActorsText(const FString& Text)
{
	HoudiniAgent::GLastError.Reset();
	TArray<AActor*> Pasted;
	UWorld* World = GEditor ? GEditor->GetEditorWorldContext().World() : nullptr;
	if (!GUnrealEd || !World || Text.IsEmpty())
	{
		HoudiniAgent::GLastError = Text.IsEmpty() ? TEXT("no actor text given") : TEXT("no editor world");
		return Pasted;
	}
	// Paste selects what it creates; put the user's selection back afterwards.
	TArray<AActor*> Selected;
	GEditor->GetSelectedActors()->GetSelectedObjects<AActor>(Selected);
	GUnrealEd->PasteActors(Pasted, World, FVector::ZeroVector, /*bDuplicate=*/false, /*bWarnIfHidden=*/false, &Text);
	GEditor->SelectNone(/*bNoteSelectionChange=*/false, /*bDeselectBSPSurfs=*/true);
	for (AActor* Actor : Selected)
	{
		if (IsValid(Actor))
		{
			GEditor->SelectActor(Actor, /*bInSelected=*/true, /*bNotify=*/false);
		}
	}
	GEditor->NoteSelectionChange();
	if (Pasted.Num() == 0)
	{
		HoudiniAgent::GLastError = TEXT("the editor created no actors from this text");
	}
	return Pasted;
}

namespace
{
	FDelegateHandle GSpawnWatch;
	TArray<TWeakObjectPtr<AActor>> GSpawned;
}

void UHoudiniAgentEditorLibrary::BeginTrackingSpawnedActors()
{
	if (GEngine && !GSpawnWatch.IsValid())
	{
		GSpawned.Reset();
		GSpawnWatch = GEngine->OnLevelActorAdded().AddLambda([](AActor* Actor) { GSpawned.Add(Actor); });
	}
}

TArray<AActor*> UHoudiniAgentEditorLibrary::EndTrackingSpawnedActors()
{
	TArray<AActor*> Out;
	if (GEngine && GSpawnWatch.IsValid())
	{
		GEngine->OnLevelActorAdded().Remove(GSpawnWatch);
	}
	GSpawnWatch.Reset();
	UWorld* World = GEditor ? GEditor->GetEditorWorldContext().World() : nullptr;
	for (const TWeakObjectPtr<AActor>& Weak : GSpawned)
	{
		AActor* Actor = Weak.Get();
		// Transient actors are engine bookkeeping (debug drawers, managers), not something the script made.
		if (IsValid(Actor) && World && Actor->GetWorld() == World && !Actor->HasAnyFlags(RF_Transient))
		{
			Out.AddUnique(Actor);
		}
	}
	GSpawned.Reset();
	return Out;
}

UWorld* UHoudiniAgentEditorLibrary::GetEditorWorld()
{
	return GEditor ? GEditor->GetEditorWorldContext(false).World() : nullptr;
}

AActor* UHoudiniAgentEditorLibrary::SpawnActorInWorld(UWorld* World, TSubclassOf<AActor> Class, FVector Location, FRotator Rotation)
{
	HoudiniAgent::GLastError.Reset();
	if (!World || !*Class)
	{
		HoudiniAgent::GLastError = World ? TEXT("no actor class given") : TEXT("no world given");
		return nullptr;
	}
	FActorSpawnParameters Params;
	Params.SpawnCollisionHandlingOverride = ESpawnActorCollisionHandlingMethod::AlwaysSpawn;
	Params.ObjectFlags |= RF_Transient;
	AActor* Actor = World->SpawnActor<AActor>(Class, Location, Rotation, Params);
	if (!Actor)
	{
		HoudiniAgent::GLastError = TEXT("the world refused to spawn the actor");
	}
	return Actor;
}
