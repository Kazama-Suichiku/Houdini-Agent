#include "HoudiniAgentLandscapeLibrary.h"

#include "Editor.h"
#include "Landscape.h"
#include "LandscapeEdit.h"
#include "LandscapeInfo.h"
#include "LandscapeLayerInfoObject.h"
#include "LandscapeProxy.h"
#include "LandscapeSubsystem.h"
#include "Materials/MaterialInterface.h"
#include "Misc/FileHelper.h"
#include "Runtime/Launch/Resources/Version.h"
#include "ScopedTransaction.h"
#if ENGINE_MINOR_VERSION >= 6
#include "LandscapeEditLayer.h"
#endif

#define LOCTEXT_NAMESPACE "HoudiniAgentLandscape"

namespace
{
	FString GLastError;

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

	bool Extent(ALandscape* Landscape, int32& MinX, int32& MinY, int32& MaxX, int32& MaxY, FString& Error)
	{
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
	return TEXT("1.0");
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

#undef LOCTEXT_NAMESPACE
