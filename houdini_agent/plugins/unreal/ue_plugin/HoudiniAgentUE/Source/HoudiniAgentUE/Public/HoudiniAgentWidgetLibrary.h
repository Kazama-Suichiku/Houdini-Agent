#pragma once

#include "CoreMinimal.h"
#include "Kismet/BlueprintFunctionLibrary.h"
#include "HoudiniAgentWidgetLibrary.generated.h"

class UWidgetBlueprint;

/**
 * Editing a Widget Blueprint's widget tree (the UMG Designer), which the UE Python API cannot reach
 * (Python: unreal.HoudiniAgentWidgetLibrary). Widgets are addressed by name, unique in the Blueprint.
 * Property paths are dotted through structs ("Font.Size", "Brush.ImageSize"); a path starting with "Slot."
 * edits the widget's slot in its parent panel ("Slot.LayoutData", "Slot.Padding", "Slot.Size").
 * Values use Unreal text form ("(Left=8,Top=8,Right=8,Bottom=8)", "Visible", "true", "/Game/T/T_Icon.T_Icon");
 * Text / String / Name properties take the plain string.
 * Edits do not compile: compile the Blueprint afterwards. Failures return False / empty;
 * HoudiniAgentLandscapeLibrary.get_last_error() tells why.
 */
UCLASS()
class HOUDINIAGENTUE_API UHoudiniAgentWidgetLibrary : public UBlueprintFunctionLibrary
{
	GENERATED_BODY()

public:
	/**
	 * The widget tree as JSON: parent class, "root" (nested: name, class, variable, slot {non-default slot
	 * properties}, props {non-default properties}, children [...]), "animations", "bound_events" [{widget, event, node}].
	 */
	UFUNCTION(BlueprintCallable, Category = "Houdini Agent|Widget")
	static FString DescribeWidgetTree(UWidgetBlueprint* Blueprint);

	/** One widget in full as JSON: every editable property and slot property with type and value, its events and which are bound. */
	UFUNCTION(BlueprintCallable, Category = "Houdini Agent|Widget")
	static FString DescribeWidget(UWidgetBlueprint* Blueprint, const FString& Name);

	/**
	 * Add a widget. WidgetClass: a UMG class name (TextBlock, Button, CanvasPanel, VerticalBox ...), a class path, or a
	 * Widget Blueprint path to nest a user widget. Name optional (made unique). Parent: a panel widget's name; ""
	 * makes it the root (only when the tree is empty). Index: position among the parent's children, -1 = last.
	 * Returns the new widget's name.
	 */
	UFUNCTION(BlueprintCallable, Category = "Houdini Agent|Widget")
	static FString AddWidget(UWidgetBlueprint* Blueprint, const FString& WidgetClass, const FString& Name, const FString& Parent, int32 Index = -1);

	/** Remove a widget with all its children (and the event nodes bound to them). */
	UFUNCTION(BlueprintCallable, Category = "Houdini Agent|Widget")
	static bool RemoveWidget(UWidgetBlueprint* Blueprint, const FString& Name);

	/** Move a widget under another panel (or within its panel) at Index (-1 = last). Its slot settings reset. */
	UFUNCTION(BlueprintCallable, Category = "Houdini Agent|Widget")
	static bool MoveWidget(UWidgetBlueprint* Blueprint, const FString& Name, const FString& NewParent, int32 Index = -1);

	/** Rename a widget, updating graph references and bound events. */
	UFUNCTION(BlueprintCallable, Category = "Houdini Agent|Widget")
	static bool RenameWidget(UWidgetBlueprint* Blueprint, const FString& Name, const FString& NewName);

	/** Set a widget (or "Slot.") property by dotted path. */
	UFUNCTION(BlueprintCallable, Category = "Houdini Agent|Widget")
	static bool SetWidgetProperty(UWidgetBlueprint* Blueprint, const FString& Name, const FString& Path, const FString& Value);

	/** A widget (or "Slot.") property by dotted path, in text form. */
	UFUNCTION(BlueprintCallable, Category = "Houdini Agent|Widget")
	static FString GetWidgetProperty(UWidgetBlueprint* Blueprint, const FString& Name, const FString& Path);

	/**
	 * Add (or find) the event node for a widget's event (OnClicked, OnHovered, OnValueChanged ...) in the event graph,
	 * the "+" button in the Details panel. Makes the widget a variable and compiles first. Returns the node's name.
	 */
	UFUNCTION(BlueprintCallable, Category = "Houdini Agent|Widget")
	static FString BindEvent(UWidgetBlueprint* Blueprint, const FString& Name, const FString& Event);

	/** Keep a copy of the widget tree (and variable ids); returns a handle for RestoreWidgetTree. */
	UFUNCTION(BlueprintCallable, Category = "Houdini Agent|Widget")
	static FString SnapshotWidgetTree(UWidgetBlueprint* Blueprint);

	/** Put back a widget tree kept by SnapshotWidgetTree (the handle stays valid). */
	UFUNCTION(BlueprintCallable, Category = "Houdini Agent|Widget")
	static bool RestoreWidgetTree(UWidgetBlueprint* Blueprint, const FString& Handle);

	/** Forget a snapshot. */
	UFUNCTION(BlueprintCallable, Category = "Houdini Agent|Widget")
	static void ReleaseWidgetSnapshot(const FString& Handle);

	/** Render the compiled widget at Width x Height (like a game screen) and save it as a PNG. */
	UFUNCTION(BlueprintCallable, Category = "Houdini Agent|Widget")
	static bool CaptureWidget(UWidgetBlueprint* Blueprint, const FString& FilePath, int32 Width = 1920, int32 Height = 1080);
};
