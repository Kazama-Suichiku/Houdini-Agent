#pragma once

#include "CoreMinimal.h"
#include "Kismet/BlueprintFunctionLibrary.h"
#include "HoudiniAgentLandscapeLibrary.generated.h"

class ALandscape;
class ULandscapeLayerInfoObject;
class ULandscapeSplineControlPoint;
class ULandscapeSplineSegment;
class UMaterialInterface;
class UStaticMesh;

/**
 * Landscape operations the UE Python API cannot do (Python: unreal.HoudiniAgentLandscapeLibrary).
 * Each call returns its result directly (None / False on failure); GetLastError() tells why.
 * Height files are raw 16-bit little-endian (.r16), one value per vertex, row-major (X fastest).
 * Weight files are raw 8-bit (.r8) or 16-bit (.r16, scaled to 8 bit), same layout.
 */
UCLASS()
class HOUDINIAGENTUE_API UHoudiniAgentLandscapeLibrary : public UBlueprintFunctionLibrary
{
	GENERATED_BODY()

public:
	/** Plugin version; lets the agent check that the helper is loaded. */
	UFUNCTION(BlueprintCallable, Category = "Houdini Agent|Landscape")
	static FString GetVersion();

	/** Why the last call returned None / False (empty after a successful call). */
	UFUNCTION(BlueprintCallable, Category = "Houdini Agent|Landscape")
	static FString GetLastError();

	/**
	 * Create a landscape in the current editor level, like Landscape mode > New > Import.
	 * SizeX / SizeY are vertex counts: (Size - 1) must be a multiple of SectionsPerComponent * QuadsPerSection
	 * (QuadsPerSection: 7, 15, 31, 63, 127 or 255; SectionsPerComponent 1 or 2). Empty HeightFile = flat.
	 * Location is the landscape's corner (vertex 0,0); Scale is centimetres per quad in X / Y and the landscape
	 * Z scale (100 → ±256 m). In World Partition levels it is split into streaming proxies of GridSizeInComponents.
	 */
	UFUNCTION(BlueprintCallable, Category = "Houdini Agent|Landscape")
	static ALandscape* CreateLandscape(const FString& HeightFile, int32 SizeX, int32 SizeY, FVector Location, FVector Scale,
		int32 SectionsPerComponent, int32 QuadsPerSection, UMaterialInterface* Material, const FString& Label,
		int32 GridSizeInComponents);

	/** Overwrite the heights of an existing landscape (whole extent) in its first edit layer. */
	UFUNCTION(BlueprintCallable, Category = "Houdini Agent|Landscape")
	static bool ImportHeightmap(ALandscape* Landscape, const FString& HeightFile);

	/**
	 * Add a paint (target) layer with a new layer info asset next to the level (returns the existing one if the
	 * layer is already there). The landscape material needs a layer of the same name (LandscapeLayerBlend / Sample).
	 */
	UFUNCTION(BlueprintCallable, Category = "Houdini Agent|Landscape")
	static ULandscapeLayerInfoObject* AddPaintLayer(ALandscape* Landscape, FName LayerName);

	/** Write a weightmap (whole extent) into a paint layer added with AddPaintLayer. */
	UFUNCTION(BlueprintCallable, Category = "Houdini Agent|Landscape")
	static bool ImportWeightmap(ALandscape* Landscape, FName LayerName, const FString& WeightFile);

	/**
	 * Save a landscape completely: in a World Partition level, first load all of its streaming proxies (the editor
	 * only loads the cells around the view, and unloaded proxies keep their old material / layers until they are
	 * re-saved), wait for the edit layers to merge with every texture streamed in, then save the landscape, every
	 * proxy that changed and new layer info assets — without dialogs. Returns the number of packages saved (-1 on
	 * failure). Call it after changing a landscape's material, layers, heights or weights.
	 */
	UFUNCTION(BlueprintCallable, Category = "Houdini Agent|Landscape")
	static int32 SaveLandscape(ALandscape* Landscape);

	/** The whole landscape extent in vertices "MinX MinY MaxX MaxY" (all proxies, loaded or not). */
	UFUNCTION(BlueprintCallable, Category = "Houdini Agent|Landscape")
	static FIntVector4 GetLandscapeExtent(ALandscape* Landscape);

	/**
	 * Add a landscape spline (road / path / river bed) through WorldPoints, like the Splines tool: one control point
	 * per point, joined in order (bClosed also joins last → first), rotations and tangents auto-computed.
	 * Width / falloffs are in cm. PaintLayer (optional) is painted under the spline; bRaiseTerrain / bLowerTerrain
	 * deform the landscape to the spline. Mesh (optional) is deformed along every segment (e.g. a road piece).
	 * The terrain change goes into the landscape's Splines edit layer (created when missing). In World Partition
	 * levels the spline lives in a new LandscapeSplineActor. Returns the new control points.
	 */
	UFUNCTION(BlueprintCallable, Category = "Houdini Agent|Landscape")
	static TArray<ULandscapeSplineControlPoint*> AddSplinePath(ALandscape* Landscape, const TArray<FVector>& WorldPoints,
		float Width, float SideFalloff, float EndFalloff, FName PaintLayer, bool bRaiseTerrain, bool bLowerTerrain, bool bClosed,
		UStaticMesh* Mesh);

	/**
	 * Re-apply all splines of the landscape after changing control point / segment properties from Python
	 * (location, width, layer_name, spline_meshes ...). Returns the number of control points updated.
	 */
	UFUNCTION(BlueprintCallable, Category = "Houdini Agent|Landscape")
	static int32 UpdateSplines(ALandscape* Landscape);

	/** All spline segments of the landscape (every spline owner), e.g. to read or edit them from Python. */
	UFUNCTION(BlueprintCallable, Category = "Houdini Agent|Landscape")
	static TArray<ULandscapeSplineSegment*> GetSplineSegments(ALandscape* Landscape);

	/** All spline control points of the landscape (every spline owner); Location is local to the spline owner. */
	UFUNCTION(BlueprintCallable, Category = "Houdini Agent|Landscape")
	static TArray<ULandscapeSplineControlPoint*> GetSplineControlPoints(ALandscape* Landscape);
};
