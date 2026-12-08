#include "HoudiniAgentLandscapeLibrary.h"

#include "Editor.h"
#include "FileHelpers.h"
#include "Engine/StaticMesh.h"
#include "Landscape.h"
#include "LandscapeEdit.h"
#include "LandscapeEditLayer.h"
#include "LandscapeInfo.h"
#include "LandscapeLayerInfoObject.h"
#include "LandscapeProxy.h"
#include "LandscapeSplineActor.h"
#include "LandscapeSplineControlPoint.h"
#include "LandscapeSplineSegment.h"
#include "LandscapeSplinesComponent.h"
#include "LandscapeStreamingProxy.h"
#include "LandscapeSubsystem.h"
#include "Materials/MaterialInterface.h"
#include "Misc/FileHelper.h"
#include "Runtime/Launch/Resources/Version.h"
#include "ScopedTransaction.h"
#include "WorldPartition/LoaderAdapter/LoaderAdapterActorList.h"
#include "WorldPartition/WorldPartition.h"
#include "WorldPartition/WorldPartitionActorDescInstance.h"
#include "WorldPartition/WorldPartitionHelpers.h"

#include "HoudiniAgentError.h"

#define LOCTEXT_NAMESPACE "HoudiniAgentLandscape"

FString HoudiniAgent::GLastError;
using HoudiniAgent::GLastError;

namespace
{
	UWorld* EditorWorld()
	{
		return GEditor ? GEditor->GetEditorWorldContext().World() : nullptr;
	}

	bool LoadHeights(const FString& Path, int32 Count, TArray<uint16>& Out, FString& Error)
	{
		TArray<uint8> Bytes;
		if (!FFileHelper::LoadFileToArray(Bytes, *Path))
		{
			Error = FString::Printf(TEXT("cannot read %s"), *Path);
			return false;
		}
		if (Bytes.Num() != Count * 2)
		{
			Error = FString::Printf(TEXT("%s has %d bytes; expected %d 16-bit values (%d bytes)"), *Path, Bytes.Num(), Count, Count * 2);
			return false;
		}
		Out.SetNumUninitialized(Count);
		FMemory::Memcpy(Out.GetData(), Bytes.GetData(), Bytes.Num());   // raw little-endian
		return true;
	}

	bool LoadWeights(const FString& Path, int32 Count, TArray<uint8>& Out, FString& Error)
	{
		TArray<uint8> Bytes;
		if (!FFileHelper::LoadFileToArray(Bytes, *Path))
		{
			Error = FString::Printf(TEXT("cannot read %s"), *Path);
			return false;
		}
		if (Bytes.Num() == Count)
		{
			Out = MoveTemp(Bytes);
			return true;
		}
		if (Bytes.Num() == Count * 2)    // 16-bit weights → 8 bit
		{
			Out.SetNumUninitialized(Count);
			const uint16* Src = reinterpret_cast<const uint16*>(Bytes.GetData());
			for (int32 i = 0; i < Count; ++i)
			{
				Out[i] = static_cast<uint8>(Src[i] >> 8);
			}
			return true;
		}
		Error = FString::Printf(TEXT("%s has %d bytes; expected %d 8-bit or 16-bit values"), *Path, Bytes.Num(), Count);
		return false;
	}

	FGuid FirstEditLayerGuid(ALandscape* Landscape)
	{
#if ENGINE_MINOR_VERSION >= 6
		const TArray<const ULandscapeEditLayerBase*> Layers = Landscape->GetEditLayersConst();
		return Layers.Num() > 0 && Layers[0] ? Layers[0]->GetGuid() : FGuid();
#else
		const FLandscapeLayer* Layer = Landscape->GetLayerConst(0);
		return Layer ? Layer->Guid : FGuid();
#endif
	}

	/** Spline changes reach the terrain through the Splines edit layer (what the Splines tool sets up). */
	void EnsureSplinesLayer(ALandscape* Landscape)
	{
		if (!Landscape->HasLayersContent())
		{
			return;
		}
#if ENGINE_MINOR_VERSION >= 6
		const bool bHasLayer = Landscape->FindEditLayerOfTypeConst(ULandscapeEditLayerSplines::StaticClass()) != nullptr;
#else
		const bool bHasLayer = Landscape->FindLayerOfType(ULandscapeEditLayerSplines::StaticClass()) != nullptr;
#endif
		if (!bHasLayer)
		{
			Landscape->CreateLayer(FName(TEXT("Splines")), ULandscapeEditLayerSplines::StaticClass());
		}
	}

	void ApplySplineChange(ALandscape* Landscape)
	{
		if (Landscape->HasLayersContent())
		{
			Landscape->RequestSplineLayerUpdate();
		}
		else if (ULandscapeInfo* Info = Landscape->GetLandscapeInfo())
		{
#if ENGINE_MINOR_VERSION >= 7
			Info->ApplySplines();
#else
			Info->ApplySplines(false);
#endif
		}
	}

	/** Splines components of every spline owner of the landscape (the landscape itself, LandscapeSplineActors). */
	TArray<ULandscapeSplinesComponent*> SplinesComponents(ALandscape* Landscape)
	{
		TArray<ULandscapeSplinesComponent*> Out;
		if (ULandscapeSplinesComponent* Own = Landscape->GetSplinesComponent())
		{
			Out.AddUnique(Own);
		}
		if (ULandscapeInfo* Info = Landscape->GetLandscapeInfo())
		{
			for (const TScriptInterface<ILandscapeSplineInterface>& Owner : Info->GetSplineActors())
			{
				ULandscapeSplinesComponent* Component = Owner.GetInterface() ? Owner->GetSplinesComponent() : nullptr;
				if (Component)
				{
					Out.AddUnique(Component);
				}
			}
		}
		return Out;
	}

	/**
	 * World Partition: keep every landscape streaming proxy and landscape spline actor of the world loaded while the agent edits landscapes.
	 * The editor only loads the cells around the view; edits through ULandscapeInfo (heights, weights, extent)
	 * would silently skip unloaded proxies, and proxies loaded later must be fixed up and re-saved (UE then merges
	 * them on load and can hit a not-yet-streamed texture). Released when the world is cleaned up.
	 */
	TMap<TWeakObjectPtr<UWorld>, TSharedPtr<FLoaderAdapterActorList>> GProxyLoaders;

	void LoadAllProxies(ALandscape* Landscape)
	{
		UWorld* World = Landscape ? Landscape->GetWorld() : nullptr;
		UWorldPartition* Partition = World ? World->GetWorldPartition() : nullptr;
		if (!Partition)
		{
			return;
		}
		static bool bHooked = false;
		if (!bHooked)
		{
			bHooked = true;
			FWorldDelegates::OnWorldCleanup.AddLambda([](UWorld* Cleaned, bool, bool) { GProxyLoaders.Remove(Cleaned); });
		}
		TArray<FGuid> Guids;
		auto Collect = [&Guids](const FWorldPartitionActorDescInstance* Desc)
		{
			Guids.Add(Desc->GetGuid());
			return true;
		};
		FWorldPartitionHelpers::ForEachActorDescInstance<ALandscapeStreamingProxy>(Partition, Collect);
		FWorldPartitionHelpers::ForEachActorDescInstance<ALandscapeSplineActor>(Partition, Collect);     // splines live in their own actors
		if (Guids.Num() == 0)
		{
			return;
		}
		TSharedPtr<FLoaderAdapterActorList>& Loader = GProxyLoaders.FindOrAdd(World);
		if (!Loader.IsValid())
		{
			Loader = MakeShared<FLoaderAdapterActorList>(World);
		}
		Loader->AddActors(Guids);
		Loader->Load();
	}

	bool Extent(ALandscape* Landscape, int32& MinX, int32& MinY, int32& MaxX, int32& MaxY, FString& Error)
	{
		LoadAllProxies(Landscape);
		ULandscapeInfo* Info = Landscape ? Landscape->GetLandscapeInfo() : nullptr;
		if (!Info || !Info->GetLandscapeExtent(MinX, MinY, MaxX, MaxY))
		{
			Error = TEXT("not a valid landscape");
			return false;
		}
		return true;
	}
}

FString UHoudiniAgentLandscapeLibrary::GetVersion()
{
	return TEXT("1.10");
}

FString UHoudiniAgentLandscapeLibrary::GetLastError()
{
	return GLastError;
}

ALandscape* UHoudiniAgentLandscapeLibrary::CreateLandscape(const FString& HeightFile, int32 SizeX, int32 SizeY, FVector Location,
	FVector Scale, int32 SectionsPerComponent, int32 QuadsPerSection, UMaterialInterface* Material, const FString& Label,
	int32 GridSizeInComponents)
{
	FString& Error = GLastError;
	Error.Reset();
	UWorld* World = EditorWorld();
	if (!World)
	{
		Error = TEXT("no editor world");
		return nullptr;
	}
	const bool bValidQuads = QuadsPerSection == 7 || QuadsPerSection == 15 || QuadsPerSection == 31 || QuadsPerSection == 63
		|| QuadsPerSection == 127 || QuadsPerSection == 255;
	if (!bValidQuads || (SectionsPerComponent != 1 && SectionsPerComponent != 2))
	{
		Error = TEXT("QuadsPerSection must be 7/15/31/63/127/255 and SectionsPerComponent 1 or 2");
		return nullptr;
	}
	const int32 QuadsPerComponent = SectionsPerComponent * QuadsPerSection;
	if (SizeX < 2 || SizeY < 2 || (SizeX - 1) % QuadsPerComponent != 0 || (SizeY - 1) % QuadsPerComponent != 0)
	{
		Error = FString::Printf(TEXT("SizeX-1 and SizeY-1 must be multiples of %d (SectionsPerComponent * QuadsPerSection); got %d x %d"),
			QuadsPerComponent, SizeX, SizeY);
		return nullptr;
	}
	TArray<uint16> Heights;
	if (HeightFile.IsEmpty())
	{
		Heights.Init(32768, SizeX * SizeY);
	}
	else if (!LoadHeights(HeightFile, SizeX * SizeY, Heights, Error))
	{
		return nullptr;
	}
	TMap<FGuid, TArray<uint16>> HeightDataPerLayers;
	HeightDataPerLayers.Add(FGuid(), MoveTemp(Heights));
	TMap<FGuid, TArray<FLandscapeImportLayerInfo>> MaterialLayerDataPerLayers;
	MaterialLayerDataPerLayers.Add(FGuid(), TArray<FLandscapeImportLayerInfo>());

	FScopedTransaction Transaction(LOCTEXT("CreateLandscape", "Houdini Agent: Create Landscape"));
	ALandscape* Landscape = World->SpawnActor<ALandscape>(Location, FRotator::ZeroRotator);
	if (!Landscape)
	{
		Error = TEXT("could not spawn a landscape actor");
		return nullptr;
	}
	Landscape->SetActorRelativeScale3D(Scale);
	if (Material)
	{
		Landscape->LandscapeMaterial = Material;
	}
#if ENGINE_MINOR_VERSION < 7
	Landscape->bCanHaveLayersContent = true;     // what Landscape mode does for new landscapes (edit layers on)
#endif
	Landscape->StaticLightingLOD = FMath::DivideAndRoundUp(FMath::CeilLogTwo((SizeX * SizeY) / (2048 * 2048) + 1), (uint32)2);
	Landscape->Import(FGuid::NewGuid(), 0, 0, SizeX - 1, SizeY - 1, SectionsPerComponent, QuadsPerSection, HeightDataPerLayers,
		TEXT(""), MaterialLayerDataPerLayers, ELandscapeImportAlphamapType::Additive, TArrayView<const FLandscapeLayer>());
	Landscape->SetActorLabel(Label.IsEmpty() ? FString(TEXT("Landscape")) : Label);

	ULandscapeInfo* Info = Landscape->GetLandscapeInfo();
	if (Info)
	{
		Info->UpdateLayerInfoMap(Landscape);
		ULandscapeSubsystem* Subsystem = World->GetSubsystem<ULandscapeSubsystem>();
		if (Subsystem && Subsystem->IsGridBased() && GridSizeInComponents > 0)
		{
			Subsystem->ChangeGridSize(Info, static_cast<uint32>(GridSizeInComponents));
		}
	}
	return Landscape;
}

bool UHoudiniAgentLandscapeLibrary::ImportHeightmap(ALandscape* Landscape, const FString& HeightFile)
{
	FString& Error = GLastError;
	Error.Reset();
	int32 MinX, MinY, MaxX, MaxY;
	if (!Extent(Landscape, MinX, MinY, MaxX, MaxY, Error))
	{
		return false;
	}
	TArray<uint16> Heights;
	if (!LoadHeights(HeightFile, (MaxX - MinX + 1) * (MaxY - MinY + 1), Heights, Error))
	{
		return false;
	}
	ULandscapeInfo* Info = Landscape->GetLandscapeInfo();
	FScopedTransaction Transaction(LOCTEXT("ImportHeightmap", "Houdini Agent: Import Heightmap"));
	FScopedSetLandscapeEditingLayer Scope(Landscape, FirstEditLayerGuid(Landscape),
		[Landscape] { Landscape->RequestLayersContentUpdate(ELandscapeLayerUpdateMode::Update_Heightmap_All); });
	FHeightmapAccessor<false> Accessor(Info);
	Accessor.SetData(MinX, MinY, MaxX, MaxY, Heights.GetData());
	return true;
}

ULandscapeLayerInfoObject* UHoudiniAgentLandscapeLibrary::AddPaintLayer(ALandscape* Landscape, FName LayerName)
{
	FString& Error = GLastError;
	Error.Reset();
	ULandscapeInfo* Info = Landscape ? Landscape->GetLandscapeInfo() : nullptr;
	if (!Info || LayerName.IsNone())
	{
		Error = TEXT("need a valid landscape and a layer name");
		return nullptr;
	}
	LoadAllProxies(Landscape);
	if (ULandscapeLayerInfoObject* Existing = Info->GetLayerInfoByName(LayerName))
	{
		return Existing;
	}
	FScopedTransaction Transaction(LOCTEXT("AddPaintLayer", "Houdini Agent: Add Paint Layer"));
	ULandscapeLayerInfoObject* LayerInfo = ALandscapeProxy::CreateLayerInfo(*LayerName.ToString(), Landscape->GetLevel());
	if (!LayerInfo)
	{
		Error = TEXT("could not create the layer info asset");
		return nullptr;
	}
	Landscape->AddTargetLayer(LayerName, FLandscapeTargetLayerSettings(LayerInfo));
	Info->UpdateLayerInfoMap(Landscape);
	const int32 Index = Info->GetLayerInfoIndex(LayerName);
	if (Index != INDEX_NONE)
	{
		Info->Layers[Index].LayerInfoObj = LayerInfo;
	}
	return LayerInfo;
}

bool UHoudiniAgentLandscapeLibrary::ImportWeightmap(ALandscape* Landscape, FName LayerName, const FString& WeightFile)
{
	FString& Error = GLastError;
	Error.Reset();
	int32 MinX, MinY, MaxX, MaxY;
	if (!Extent(Landscape, MinX, MinY, MaxX, MaxY, Error))
	{
		return false;
	}
	ULandscapeInfo* Info = Landscape->GetLandscapeInfo();
	ULandscapeLayerInfoObject* LayerInfo = Info->GetLayerInfoByName(LayerName);
	if (!LayerInfo)
	{
		Error = FString::Printf(TEXT("landscape has no paint layer %s (AddPaintLayer first)"), *LayerName.ToString());
		return false;
	}
	TArray<uint8> Weights;
	if (!LoadWeights(WeightFile, (MaxX - MinX + 1) * (MaxY - MinY + 1), Weights, Error))
	{
		return false;
	}
	FScopedTransaction Transaction(LOCTEXT("ImportWeightmap", "Houdini Agent: Import Weightmap"));
	FScopedSetLandscapeEditingLayer Scope(Landscape, FirstEditLayerGuid(Landscape),
		[Landscape] { Landscape->RequestLayersContentUpdate(ELandscapeLayerUpdateMode::Update_Weightmap_All); });
#if ENGINE_MINOR_VERSION >= 7
	TAlphamapAccessor<false> Accessor(Info, LayerInfo);
#else
	FAlphamapAccessor<false, true> Accessor(Info, LayerInfo);    // 5.7 前叫 FAlphamapAccessor
#endif
	Accessor.SetData(MinX, MinY, MaxX, MaxY, Weights.GetData(), ELandscapeLayerPaintingRestriction::None);
	return true;
}

int32 UHoudiniAgentLandscapeLibrary::SaveLandscape(ALandscape* Landscape)
{
	FString& Error = GLastError;
	Error.Reset();
	ULandscapeInfo* Info = Landscape ? Landscape->GetLandscapeInfo() : nullptr;
	if (!Info)
	{
		Error = TEXT("not a valid landscape");
		return -1;
	}
	LoadAllProxies(Landscape);
	// Merge the edit layers now, waiting for every heightmap / weightmap to stream in (the per-frame merge does not
	// wait, and saving before it ran would write the old final textures).
	Landscape->ForceUpdateLayersContent();
	TSet<UPackage*> Packages;
	for (UPackage* Package : Info->GetModifiedPackages())
	{
		Packages.Add(Package);
	}
	Info->ForEachLandscapeProxy([&Packages](ALandscapeProxy* Proxy)
	{
		if (UPackage* Package = Proxy ? Proxy->GetPackage() : nullptr)
		{
			if (Package->IsDirty())
			{
				Packages.Add(Package);
			}
		}
		return true;
	});
	for (const FLandscapeInfoLayerSettings& Layer : Info->Layers)
	{
		UPackage* Package = Layer.LayerInfoObj ? Layer.LayerInfoObj->GetPackage() : nullptr;
		if (Package && Package->IsDirty())
		{
			Packages.Add(Package);
		}
	}
	if (UPackage* Package = Landscape->GetPackage())
	{
		if (Package->IsDirty())
		{
			Packages.Add(Package);
		}
	}
	TArray<UPackage*> ToSave = Packages.Array();
	ToSave.RemoveAll([](UPackage* Package) { return Package == nullptr || Package->HasAnyFlags(RF_Transient) || Package == GetTransientPackage(); });
	if (ToSave.Num() == 0)
	{
		return 0;
	}
	if (!UEditorLoadingAndSavingUtils::SavePackages(ToSave, false))
	{
		Error = TEXT("saving the landscape packages failed (read-only files / source control?)");
		return -1;
	}
	return ToSave.Num();
}

FIntVector4 UHoudiniAgentLandscapeLibrary::GetLandscapeExtent(ALandscape* Landscape)
{
	FString& Error = GLastError;
	Error.Reset();
	int32 MinX = 0, MinY = 0, MaxX = -1, MaxY = -1;
	Extent(Landscape, MinX, MinY, MaxX, MaxY, Error);
	return FIntVector4(MinX, MinY, MaxX, MaxY);
}

TArray<ULandscapeSplineControlPoint*> UHoudiniAgentLandscapeLibrary::AddSplinePath(ALandscape* Landscape,
	const TArray<FVector>& WorldPoints, float Width, float SideFalloff, float EndFalloff, FName PaintLayer, bool bRaiseTerrain,
	bool bLowerTerrain, bool bClosed, UStaticMesh* Mesh)
{
	FString& Error = GLastError;
	Error.Reset();
	LoadAllProxies(Landscape);
	TArray<ULandscapeSplineControlPoint*> Points;
	ULandscapeInfo* Info = Landscape ? Landscape->GetLandscapeInfo() : nullptr;
	UWorld* World = Landscape ? Landscape->GetWorld() : nullptr;
	if (!Info || !World)
	{
		Error = TEXT("not a valid landscape");
		return Points;
	}
	if (WorldPoints.Num() < 2 || (bClosed && WorldPoints.Num() < 3))
	{
		Error = TEXT("need at least 2 points (3 for a closed loop)");
		return Points;
	}

	FScopedTransaction Transaction(LOCTEXT("AddSplinePath", "Houdini Agent: Add Landscape Spline"));
	Landscape->Modify();
	EnsureSplinesLayer(Landscape);

	// Like the Splines tool: World Partition levels keep splines in their own LandscapeSplineActor, others in the landscape.
	ILandscapeSplineInterface* Owner = nullptr;
	ULandscapeSubsystem* Subsystem = World->GetSubsystem<ULandscapeSubsystem>();
	if (Subsystem && Subsystem->IsGridBased())
	{
		Owner = Info->CreateSplineActor(WorldPoints[0]);
	}
	else
	{
		Owner = Landscape;
	}
	ULandscapeSplinesComponent* Component = Owner ? Owner->GetSplinesComponent() : nullptr;
	if (Owner && !Component)
	{
		Owner->CreateSplineComponent();
		Component = Owner->GetSplinesComponent();
	}
	if (!Component)
	{
		Error = TEXT("could not create a landscape splines component");
		return Points;
	}
	Component->Modify();

	const FTransform& ToWorld = Component->GetComponentTransform();
	const int32 Num = WorldPoints.Num();
	for (int32 i = 0; i < Num; ++i)
	{
		ULandscapeSplineControlPoint* Point = NewObject<ULandscapeSplineControlPoint>(Component, NAME_None, RF_Transactional);
		Component->GetControlPoints().Add(Point);
		Point->Location = ToWorld.InverseTransformPosition(WorldPoints[i]);
		const FVector Prev = WorldPoints[bClosed ? (i + Num - 1) % Num : FMath::Max(i - 1, 0)];
		const FVector Next = WorldPoints[bClosed ? (i + 1) % Num : FMath::Min(i + 1, Num - 1)];
		Point->Rotation = ToWorld.InverseTransformVector(Next - Prev).Rotation();
		Point->Width = Width;
		Point->SideFalloff = SideFalloff;
		Point->EndFalloff = EndFalloff;
		Point->LayerName = PaintLayer;
		Point->bRaiseTerrain = bRaiseTerrain;
		Point->bLowerTerrain = bLowerTerrain;
		Points.Add(Point);
	}

	const int32 NumSegments = bClosed ? Num : Num - 1;
	for (int32 i = 0; i < NumSegments; ++i)
	{
		ULandscapeSplineControlPoint* Start = Points[i];
		ULandscapeSplineControlPoint* End = Points[(i + 1) % Num];
		ULandscapeSplineSegment* Segment = NewObject<ULandscapeSplineSegment>(Component, NAME_None, RF_Transactional);
		Component->GetSegments().Add(Segment);
		Segment->Connections[0].ControlPoint = Start;
		Segment->Connections[1].ControlPoint = End;
		Segment->Connections[0].SocketName = Start->GetBestConnectionTo(End->Location);
		Segment->Connections[1].SocketName = End->GetBestConnectionTo(Start->Location);
		FVector StartLocation, EndLocation;
		FRotator StartRotation, EndRotation;
		Start->GetConnectionLocationAndRotation(Segment->Connections[0].SocketName, StartLocation, StartRotation);
		End->GetConnectionLocationAndRotation(Segment->Connections[1].SocketName, EndLocation, EndRotation);
		Segment->Connections[0].TangentLen = static_cast<float>((EndLocation - StartLocation).Size());
		Segment->Connections[1].TangentLen = Segment->Connections[0].TangentLen;
		Segment->AutoFlipTangents();
		Segment->LayerName = PaintLayer;
		Segment->bRaiseTerrain = bRaiseTerrain;
		Segment->bLowerTerrain = bLowerTerrain;
		if (Mesh)
		{
			FLandscapeSplineMeshEntry Entry;
			Entry.Mesh = Mesh;
			Segment->SplineMeshes.Add(Entry);
		}
		Start->ConnectedSegments.Add(FLandscapeSplineConnection(Segment, 0));
		End->ConnectedSegments.Add(FLandscapeSplineConnection(Segment, 1));
	}
	for (ULandscapeSplineControlPoint* Point : Points)
	{
		Point->AutoCalcRotation(false);
		Point->UpdateSplinePoints();      // also rebuilds the attached segments
	}
	ApplySplineChange(Landscape);
	return Points;
}

int32 UHoudiniAgentLandscapeLibrary::UpdateSplines(ALandscape* Landscape)
{
	LoadAllProxies(Landscape);
	FString& Error = GLastError;
	Error.Reset();
	if (!Landscape || !Landscape->GetLandscapeInfo())
	{
		Error = TEXT("not a valid landscape");
		return 0;
	}
	FScopedTransaction Transaction(LOCTEXT("UpdateSplines", "Houdini Agent: Update Landscape Splines"));
	EnsureSplinesLayer(Landscape);
	int32 Count = 0;
	for (ULandscapeSplinesComponent* Component : SplinesComponents(Landscape))
	{
		Component->Modify();
		for (ULandscapeSplineControlPoint* Point : Component->GetControlPoints())
		{
			if (Point)
			{
				Point->Modify();
				Point->UpdateSplinePoints();
				++Count;
			}
		}
	}
	ApplySplineChange(Landscape);
	return Count;
}

TArray<ULandscapeSplineSegment*> UHoudiniAgentLandscapeLibrary::GetSplineSegments(ALandscape* Landscape)
{
	LoadAllProxies(Landscape);
	GLastError.Reset();
	TArray<ULandscapeSplineSegment*> Segments;
	if (!Landscape)
	{
		GLastError = TEXT("not a valid landscape");
		return Segments;
	}
	for (ULandscapeSplinesComponent* Component : SplinesComponents(Landscape))
	{
		for (ULandscapeSplineSegment* Segment : Component->GetSegments())
		{
			if (Segment)
			{
				Segments.Add(Segment);
			}
		}
	}
	return Segments;
}

TArray<ULandscapeSplineControlPoint*> UHoudiniAgentLandscapeLibrary::GetSplineControlPoints(ALandscape* Landscape)
{
	LoadAllProxies(Landscape);
	GLastError.Reset();
	TArray<ULandscapeSplineControlPoint*> Points;
	if (!Landscape)
	{
		GLastError = TEXT("not a valid landscape");
		return Points;
	}
	for (ULandscapeSplinesComponent* Component : SplinesComponents(Landscape))
	{
		for (ULandscapeSplineControlPoint* Point : Component->GetControlPoints())
		{
			if (Point)
			{
				Points.Add(Point);
			}
		}
	}
	return Points;
}

#undef LOCTEXT_NAMESPACE
