#include "HoudiniAgentWidgetLibrary.h"

#include "Animation/WidgetAnimation.h"
#include "Blueprint/UserWidget.h"
#include "Blueprint/WidgetTree.h"
#include "Components/PanelSlot.h"
#include "Components/PanelWidget.h"
#include "Components/Widget.h"
#include "Dom/JsonObject.h"
#include "EdGraph/EdGraph.h"
#include "Engine/TextureRenderTarget2D.h"
#include "HoudiniAgentError.h"
#include "ImageCore.h"
#include "ImageUtils.h"
#include "K2Node_ComponentBoundEvent.h"
#include "Kismet2/BlueprintEditorUtils.h"
#include "Kismet2/KismetEditorUtilities.h"
#include "Misc/Guid.h"
#include "RenderingThread.h"
#include "Serialization/JsonSerializer.h"
#include "Serialization/JsonWriter.h"
#include "Slate/WidgetRenderer.h"
#include "TextureResource.h"
#include "UObject/StrongObjectPtr.h"
#include "UObject/UObjectIterator.h"
#include "WidgetBlueprint.h"
#include "WidgetBlueprintEditorUtils.h"
#include "Runtime/Launch/Resources/Version.h"

using HoudiniAgent::GLastError;

namespace
{
	FString ToJson(const TSharedRef<FJsonObject>& Root)
	{
		FString Out;
		TSharedRef<TJsonWriter<>> Writer = TJsonWriterFactory<>::Create(&Out);
		FJsonSerializer::Serialize(Root, Writer);
		return Out;
	}

	bool Fail(const FString& Why)
	{
		GLastError = Why;
		return false;
	}

	bool CheckBlueprint(UWidgetBlueprint* Blueprint)
	{
		if (!Blueprint || !Blueprint->WidgetTree)
		{
			return Fail(TEXT("not a Widget Blueprint"));
		}
		return true;
	}

	UWidget* FindWidget(UWidgetBlueprint* Blueprint, const FString& Name)
	{
		if (!CheckBlueprint(Blueprint))
		{
			return nullptr;
		}
		UWidget* Widget = Blueprint->WidgetTree->FindWidget(FName(*Name.TrimStartAndEnd()));
		if (!Widget)
		{
			TArray<FString> Names;
			Blueprint->WidgetTree->ForEachWidget([&Names](UWidget* W) { Names.Add(W->GetName()); });
			GLastError = FString::Printf(TEXT("no widget named %s (widgets: %s)"), *Name,
				Names.Num() ? *FString::Join(Names, TEXT(", ")) : TEXT("none, the tree is empty"));
		}
		return Widget;
	}

	void Touch(UWidgetBlueprint* Blueprint)
	{
		Blueprint->Modify();
		FBlueprintEditorUtils::MarkBlueprintAsStructurallyModified(Blueprint);
	}

	UClass* ResolveWidgetClass(const FString& In)
	{
		const FString S = In.TrimStartAndEnd();
		UClass* Class = nullptr;
		if (S.StartsWith(TEXT("/")))
		{
			FString Path = S;
			if (!Path.Contains(TEXT(".")))
			{
				Path += TEXT(".") + FPaths::GetBaseFilename(Path);
			}
			Class = LoadObject<UClass>(nullptr, *Path, nullptr, LOAD_Quiet | LOAD_NoWarn);
			if (!Class)
			{
				if (UBlueprint* BP = LoadObject<UBlueprint>(nullptr, *Path, nullptr, LOAD_Quiet | LOAD_NoWarn))
				{
					Class = BP->GeneratedClass;
				}
			}
		}
		else if (!S.IsEmpty())
		{
			Class = FindObject<UClass>(nullptr, *(TEXT("/Script/UMG.") + S));
			if (!Class)
			{
				for (TObjectIterator<UClass> It; It; ++It)
				{
					if (It->IsChildOf(UWidget::StaticClass()) && It->GetName().Equals(S, ESearchCase::IgnoreCase)
						&& !It->HasAnyClassFlags(CLASS_NewerVersionExists | CLASS_Deprecated))
					{
						Class = *It;
						break;
					}
				}
			}
		}
		if (!Class)
		{
			Fail(FString::Printf(TEXT("unknown widget class %s (use a UMG class name such as TextBlock, Button, "
				"CanvasPanel, VerticalBox, or a Widget Blueprint path)"), *S));
			return nullptr;
		}
		if (!Class->IsChildOf(UWidget::StaticClass()) || Class->HasAnyClassFlags(CLASS_Abstract))
		{
			Fail(FString::Printf(TEXT("%s is not a widget class that can be placed"), *Class->GetName()));
			return nullptr;
		}
		return Class;
	}

	bool IsInternal(const FProperty* P)
	{
		static const TSet<FName> Skip = {
			TEXT("Slot"), TEXT("bIsVariable"), TEXT("bExpandedInDesigner"), TEXT("bLockedInDesigner"),
			TEXT("bHiddenInDesigner"), TEXT("bCreatedByConstructionScript"), TEXT("Navigation"), TEXT("Content"),
			TEXT("Parent"), TEXT("Slots"), TEXT("DesignerFlags"), TEXT("CategoryName"), TEXT("bOverride_Cursor") };
		return Skip.Contains(P->GetFName()) || P->HasAnyPropertyFlags(CPF_Deprecated | CPF_Transient)
			|| P->IsA<FMulticastDelegateProperty>() || P->IsA<FDelegateProperty>();
	}

	FString ExportValue(const FProperty* P, const void* ValuePtr, UObject* Owner)
	{
		if (const FTextProperty* TP = CastField<FTextProperty>(P))
		{
			return TP->GetPropertyValue(ValuePtr).ToString();
		}
		FString Out;
		P->ExportTextItem_Direct(Out, ValuePtr, ValuePtr, Owner, PPF_None);   // Defaults == value: every struct field is written, not just the changed ones
		return Out;
	}

	FString Clip(const FString& S, int32 Max = 240)
	{
		return S.Len() > Max ? S.Left(Max) + TEXT("…") : S;
	}

	/** Editable properties of Object whose value differs from its class default ({name: value}). */
	TSharedRef<FJsonObject> ChangedProps(UObject* Object)
	{
		TSharedRef<FJsonObject> Out = MakeShared<FJsonObject>();
		if (!Object)
		{
			return Out;
		}
		UObject* CDO = Object->GetClass()->GetDefaultObject();
		for (TFieldIterator<FProperty> It(Object->GetClass()); It; ++It)
		{
			FProperty* P = *It;
			if (!P->HasAnyPropertyFlags(CPF_Edit) || IsInternal(P) || P->Identical_InContainer(Object, CDO))
			{
				continue;
			}
			// Structs list only the fields that differ from the default (Font → "(Size=42)")
			const void* Value = P->ContainerPtrToValuePtr<void>(Object);
			FString Text;
			if (CastField<FStructProperty>(P))
			{
				P->ExportTextItem_Direct(Text, Value, P->ContainerPtrToValuePtr<void>(CDO), Object, PPF_None);
			}
			else
			{
				Text = ExportValue(P, Value, Object);
			}
			Out->SetStringField(P->GetName(), Clip(Text));
		}
		return Out;
	}

	TSharedRef<FJsonObject> DescribeNode(UWidget* Widget)
	{
		TSharedRef<FJsonObject> Node = MakeShared<FJsonObject>();
		Node->SetStringField(TEXT("name"), Widget->GetName());
		Node->SetStringField(TEXT("class"), Widget->GetClass()->GetName());
		Node->SetBoolField(TEXT("variable"), Widget->bIsVariable);
		if (Widget->Slot)
		{
			Node->SetStringField(TEXT("slot_class"), Widget->Slot->GetClass()->GetName());
			TSharedRef<FJsonObject> Slot = ChangedProps(Widget->Slot);
			if (Slot->Values.Num())
			{
				Node->SetObjectField(TEXT("slot"), Slot);
			}
		}
		TSharedRef<FJsonObject> Props = ChangedProps(Widget);
		if (Props->Values.Num())
		{
			Node->SetObjectField(TEXT("props"), Props);
		}
		if (UPanelWidget* Panel = Cast<UPanelWidget>(Widget))
		{
			TArray<TSharedPtr<FJsonValue>> Children;
			for (int32 i = 0; i < Panel->GetChildrenCount(); ++i)
			{
				if (UWidget* Child = Panel->GetChildAt(i))
				{
					Children.Add(MakeShared<FJsonValueObject>(DescribeNode(Child)));
				}
			}
			Node->SetArrayField(TEXT("children"), Children);
			Node->SetBoolField(TEXT("can_add_children"), Panel->CanAddMoreChildren());
		}
		return Node;
	}

	TArray<UK2Node_ComponentBoundEvent*> BoundEvents(UWidgetBlueprint* Blueprint)
	{
		TArray<UK2Node_ComponentBoundEvent*> Out;
		TArray<UEdGraph*> Graphs;
		Blueprint->GetAllGraphs(Graphs);
		for (UEdGraph* Graph : Graphs)
		{
			TArray<UK2Node_ComponentBoundEvent*> Nodes;
			Graph->GetNodesOfClass(Nodes);
			Out.Append(Nodes);
		}
		return Out;
	}

	/** Object + property + value address for a dotted path; "Slot." switches to the widget's slot. */
	bool ResolvePath(UWidget* Widget, const FString& InPath, UObject*& Owner, FProperty*& Top, FProperty*& Leaf, void*& ValuePtr)
	{
		FString Path = InPath.TrimStartAndEnd();
		Owner = Widget;
		if (Path.StartsWith(TEXT("Slot."), ESearchCase::IgnoreCase))
		{
			if (!Widget->Slot)
			{
				return Fail(FString::Printf(TEXT("%s has no slot (it is the root widget)"), *Widget->GetName()));
			}
			Owner = Widget->Slot;
			Path = Path.Mid(5);
		}
		TArray<FString> Parts;
		Path.ParseIntoArray(Parts, TEXT("."));
		if (Parts.Num() == 0)
		{
			return Fail(TEXT("empty property path"));
		}
		const UStruct* Struct = Owner->GetClass();
		void* Container = Owner;
		Top = nullptr;
		for (int32 i = 0; i < Parts.Num(); ++i)
		{
			FProperty* P = FindFProperty<FProperty>(Struct, *Parts[i]);
			if (!P)
			{
				for (TFieldIterator<FProperty> It(Struct); It; ++It)
				{
					if (It->GetName().Equals(Parts[i], ESearchCase::IgnoreCase)
						|| It->GetDisplayNameText().ToString().Replace(TEXT(" "), TEXT("")).Equals(Parts[i].Replace(TEXT(" "), TEXT("")), ESearchCase::IgnoreCase))
					{
						P = *It;
						break;
					}
				}
			}
			if (!P)
			{
				TArray<FString> Names;
				for (TFieldIterator<FProperty> It(Struct); It; ++It)
				{
					if (It->HasAnyPropertyFlags(CPF_Edit) && !IsInternal(*It))
					{
						Names.Add(It->GetName());
					}
				}
				return Fail(FString::Printf(TEXT("%s has no property %s (has: %s)"), *Struct->GetName(), *Parts[i], *FString::Join(Names, TEXT(", "))));
			}
			if (!Top)
			{
				Top = P;
			}
			void* Ptr = P->ContainerPtrToValuePtr<void>(Container);
			if (i == Parts.Num() - 1)
			{
				Leaf = P;
				ValuePtr = Ptr;
				return true;
			}
			const FStructProperty* SP = CastField<FStructProperty>(P);
			if (!SP)
			{
				return Fail(FString::Printf(TEXT("%s is not a struct; cannot go into .%s"), *P->GetName(), *Parts[i + 1]));
			}
			Struct = SP->Struct;
			Container = Ptr;
		}
		return Fail(TEXT("bad property path"));
	}

	struct FTreeSnapshot
	{
		TStrongObjectPtr<UWidgetTree> Tree;
#if ENGINE_MINOR_VERSION >= 6
		TMap<FName, FGuid> Guids;
#endif
	};
	TMap<FString, FTreeSnapshot> GSnapshots;

	void ForgetVariable(UWidgetBlueprint* Blueprint, UWidget* Widget)
	{
#if ENGINE_MINOR_VERSION >= 6
		Blueprint->OnVariableRemoved(Widget->GetFName());
#endif
		for (UK2Node_ComponentBoundEvent* Node : BoundEvents(Blueprint))
		{
			if (Node->ComponentPropertyName == Widget->GetFName())
			{
				FBlueprintEditorUtils::RemoveNode(Blueprint, Node, true);
			}
		}
	}
}

FString UHoudiniAgentWidgetLibrary::DescribeWidgetTree(UWidgetBlueprint* Blueprint)
{
	if (!CheckBlueprint(Blueprint))
	{
		return FString();
	}
	TSharedRef<FJsonObject> Root = MakeShared<FJsonObject>();
	Root->SetStringField(TEXT("parent_class"), Blueprint->ParentClass ? Blueprint->ParentClass->GetName() : TEXT(""));
	int32 Count = 0;
	Blueprint->WidgetTree->ForEachWidget([&Count](UWidget*) { ++Count; });
	Root->SetNumberField(TEXT("widget_count"), Count);
	if (Blueprint->WidgetTree->RootWidget)
	{
		Root->SetObjectField(TEXT("root"), DescribeNode(Blueprint->WidgetTree->RootWidget));
	}
	TArray<TSharedPtr<FJsonValue>> Anims;
	for (UWidgetAnimation* Anim : Blueprint->Animations)
	{
		if (Anim)
		{
			Anims.Add(MakeShared<FJsonValueString>(Anim->GetName()));
		}
	}
	Root->SetArrayField(TEXT("animations"), Anims);
	TArray<TSharedPtr<FJsonValue>> Events;
	for (UK2Node_ComponentBoundEvent* Node : BoundEvents(Blueprint))
	{
		TSharedRef<FJsonObject> E = MakeShared<FJsonObject>();
		E->SetStringField(TEXT("widget"), Node->ComponentPropertyName.ToString());
		E->SetStringField(TEXT("event"), Node->DelegatePropertyName.ToString());
		E->SetStringField(TEXT("node"), Node->GetName());
		E->SetStringField(TEXT("graph"), Node->GetGraph() ? Node->GetGraph()->GetName() : TEXT(""));
		Events.Add(MakeShared<FJsonValueObject>(E));
	}
	Root->SetArrayField(TEXT("bound_events"), Events);
	return ToJson(Root);
}

FString UHoudiniAgentWidgetLibrary::DescribeWidget(UWidgetBlueprint* Blueprint, const FString& Name)
{
	UWidget* Widget = FindWidget(Blueprint, Name);
	if (!Widget)
	{
		return FString();
	}
	auto AllProps = [](UObject* Object)
	{
		TArray<TSharedPtr<FJsonValue>> Out;
		if (!Object)
		{
			return Out;
		}
		UObject* CDO = Object->GetClass()->GetDefaultObject();
		for (TFieldIterator<FProperty> It(Object->GetClass()); It; ++It)
		{
			FProperty* P = *It;
			if (!P->HasAnyPropertyFlags(CPF_Edit) || IsInternal(P))
			{
				continue;
			}
			TSharedRef<FJsonObject> J = MakeShared<FJsonObject>();
			J->SetStringField(TEXT("name"), P->GetName());
			J->SetStringField(TEXT("type"), P->GetCPPType());
			J->SetStringField(TEXT("category"), P->GetMetaData(TEXT("Category")));
			J->SetStringField(TEXT("value"), Clip(ExportValue(P, P->ContainerPtrToValuePtr<void>(Object), Object), 400));
			J->SetBoolField(TEXT("changed"), !P->Identical_InContainer(Object, CDO));
			Out.Add(MakeShared<FJsonValueObject>(J));
		}
		return Out;
	};
	TSharedRef<FJsonObject> Root = DescribeNode(Widget);
	Root->RemoveField(TEXT("children"));
	Root->SetStringField(TEXT("parent"), Widget->GetParent() ? Widget->GetParent()->GetName() : TEXT(""));
	Root->SetArrayField(TEXT("properties"), AllProps(Widget));
	Root->SetArrayField(TEXT("slot_properties"), AllProps(Widget->Slot));
	TArray<TSharedPtr<FJsonValue>> Events;
	for (TFieldIterator<FMulticastDelegateProperty> It(Widget->GetClass()); It; ++It)
	{
		if (It->HasAnyPropertyFlags(CPF_BlueprintAssignable))
		{
			TSharedRef<FJsonObject> E = MakeShared<FJsonObject>();
			E->SetStringField(TEXT("event"), It->GetName());
			const UK2Node_ComponentBoundEvent* Node = FKismetEditorUtilities::FindBoundEventForComponent(Blueprint, It->GetFName(), Widget->GetFName());
			if (Node)
			{
				E->SetStringField(TEXT("node"), Node->GetName());
			}
			Events.Add(MakeShared<FJsonValueObject>(E));
		}
	}
	Root->SetArrayField(TEXT("events"), Events);
	if (UPanelWidget* Panel = Cast<UPanelWidget>(Widget))
	{
		TArray<TSharedPtr<FJsonValue>> Children;
		for (int32 i = 0; i < Panel->GetChildrenCount(); ++i)
		{
			if (UWidget* Child = Panel->GetChildAt(i))
			{
				Children.Add(MakeShared<FJsonValueString>(Child->GetName()));
			}
		}
		Root->SetArrayField(TEXT("children"), Children);
	}
	return ToJson(Root);
}

FString UHoudiniAgentWidgetLibrary::AddWidget(UWidgetBlueprint* Blueprint, const FString& WidgetClass, const FString& Name, const FString& Parent, int32 Index)
{
	if (!CheckBlueprint(Blueprint))
	{
		return FString();
	}
	UClass* Class = ResolveWidgetClass(WidgetClass);
	if (!Class)
	{
		return FString();
	}
	if (Class == Blueprint->GeneratedClass || Class == Blueprint->SkeletonGeneratedClass)
	{
		Fail(TEXT("a Widget Blueprint cannot contain itself"));
		return FString();
	}
	UWidgetTree* Tree = Blueprint->WidgetTree;
	UPanelWidget* Panel = nullptr;
	if (Parent.TrimStartAndEnd().IsEmpty())
	{
		if (Tree->RootWidget)
		{
			Fail(FString::Printf(TEXT("the tree already has a root (%s); give parent"), *Tree->RootWidget->GetName()));
			return FString();
		}
	}
	else
	{
		UWidget* P = FindWidget(Blueprint, Parent);
		if (!P)
		{
			return FString();
		}
		Panel = Cast<UPanelWidget>(P);
		if (!Panel)
		{
			Fail(FString::Printf(TEXT("%s (%s) is not a panel and cannot hold children"), *P->GetName(), *P->GetClass()->GetName()));
			return FString();
		}
		if (!Panel->CanAddMoreChildren())
		{
			Fail(FString::Printf(TEXT("%s (%s) holds only one child and already has %s"), *Panel->GetName(),
				*Panel->GetClass()->GetName(), Panel->GetChildAt(0) ? *Panel->GetChildAt(0)->GetName() : TEXT("one")));
			return FString();
		}
	}
	FName WidgetName = NAME_None;
	const FString Wanted = Name.TrimStartAndEnd();
	if (!Wanted.IsEmpty())
	{
		WidgetName = FName(*Wanted);
		if (Tree->FindWidget(WidgetName) || FBlueprintEditorUtils::FindNewVariableIndex(Blueprint, WidgetName) != INDEX_NONE
			|| StaticFindObjectFast(UObject::StaticClass(), Tree, WidgetName))
		{
			Fail(FString::Printf(TEXT("the name %s is already used in this Blueprint"), *Wanted));
			return FString();
		}
	}
	else
	{
		FString Base = Class->GetName();
		Base.RemoveFromEnd(TEXT("_C"));
		WidgetName = MakeUniqueObjectName(Tree, Class, FName(*Base));
	}
	Tree->SetFlags(RF_Transactional);
	Tree->Modify();
	UWidget* Widget = Class->IsChildOf(UUserWidget::StaticClass())
		? Tree->ConstructWidget<UUserWidget>(Class, WidgetName)
		: Tree->ConstructWidget<UWidget>(Class, WidgetName);
	if (!Widget)
	{
		Fail(TEXT("could not create the widget"));
		return FString();
	}
	Widget->CreatedFromPalette();
	if (Panel)
	{
		Panel->Modify();
		const bool bAppend = Index < 0 || Index >= Panel->GetChildrenCount();
		if (!(bAppend ? Panel->AddChild(Widget) : Panel->InsertChildAt(Index, Widget)))
		{
			Widget->Rename(nullptr, GetTransientPackage());
			Fail(FString::Printf(TEXT("%s refused the child"), *Panel->GetName()));
			return FString();
		}
	}
	else
	{
		Tree->RootWidget = Widget;
	}
#if ENGINE_MINOR_VERSION >= 6
	Blueprint->OnVariableAdded(Widget->GetFName());
#endif
	Touch(Blueprint);
	return Widget->GetName();
}

bool UHoudiniAgentWidgetLibrary::RemoveWidget(UWidgetBlueprint* Blueprint, const FString& Name)
{
	UWidget* Widget = FindWidget(Blueprint, Name);
	if (!Widget)
	{
		return false;
	}
	TArray<UWidget*> All;
	UWidgetTree::ForWidgetAndChildren(Widget, [&All](UWidget* W) { All.Add(W); });
	All.AddUnique(Widget);
	Blueprint->WidgetTree->SetFlags(RF_Transactional);
	Blueprint->WidgetTree->Modify();
	if (UPanelWidget* Parent = Widget->GetParent())
	{
		Parent->Modify();
	}
	for (UWidget* W : All)
	{
		ForgetVariable(Blueprint, W);
	}
	if (!Blueprint->WidgetTree->RemoveWidget(Widget) && Blueprint->WidgetTree->RootWidget == Widget)
	{
		Blueprint->WidgetTree->RootWidget = nullptr;
	}
	for (UWidget* W : All)
	{
		W->Rename(nullptr, GetTransientPackage(), REN_DontCreateRedirectors | REN_NonTransactional);
	}
	Touch(Blueprint);
	return true;
}

bool UHoudiniAgentWidgetLibrary::MoveWidget(UWidgetBlueprint* Blueprint, const FString& Name, const FString& NewParent, int32 Index)
{
	UWidget* Widget = FindWidget(Blueprint, Name);
	if (!Widget)
	{
		return false;
	}
	UWidget* Target = FindWidget(Blueprint, NewParent);
	if (!Target)
	{
		return false;
	}
	UPanelWidget* Panel = Cast<UPanelWidget>(Target);
	if (!Panel)
	{
		return Fail(FString::Printf(TEXT("%s (%s) is not a panel"), *Target->GetName(), *Target->GetClass()->GetName()));
	}
	bool bInside = false;
	UWidgetTree::ForWidgetAndChildren(Widget, [&bInside, Panel](UWidget* W) { bInside |= (W == Panel); });
	if (Panel == Widget || bInside)
	{
		return Fail(TEXT("cannot move a widget into itself or its own children"));
	}
	UPanelWidget* OldParent = Widget->GetParent();
	if (OldParent != Panel && !Panel->CanAddMoreChildren())
	{
		return Fail(FString::Printf(TEXT("%s (%s) holds only one child and already has one"), *Panel->GetName(), *Panel->GetClass()->GetName()));
	}
	Blueprint->WidgetTree->Modify();
	Panel->Modify();
	if (OldParent)
	{
		OldParent->Modify();
		OldParent->RemoveChild(Widget);
	}
	else if (Blueprint->WidgetTree->RootWidget == Widget)
	{
		return Fail(TEXT("cannot move the root widget; wrap it or add a new root instead"));
	}
	const bool bAppend = Index < 0 || Index >= Panel->GetChildrenCount();
	if (!(bAppend ? Panel->AddChild(Widget) : Panel->InsertChildAt(Index, Widget)))
	{
		return Fail(FString::Printf(TEXT("%s refused the child"), *Panel->GetName()));
	}
	Touch(Blueprint);
	return true;
}

bool UHoudiniAgentWidgetLibrary::RenameWidget(UWidgetBlueprint* Blueprint, const FString& Name, const FString& NewName)
{
	UWidget* Widget = FindWidget(Blueprint, Name);
	if (!Widget)
	{
		return false;
	}
	const FName OldFName = Widget->GetFName();
	const FName NewFName(*NewName.TrimStartAndEnd());
	if (NewFName == OldFName)
	{
		return true;
	}
	if (NewFName.IsNone() || !FName::IsValidXName(NewFName.ToString(), INVALID_OBJECTNAME_CHARACTERS))
	{
		return Fail(FString::Printf(TEXT("%s is not a valid widget name"), *NewName));
	}
	if (Blueprint->WidgetTree->FindWidget(NewFName) || FBlueprintEditorUtils::FindNewVariableIndex(Blueprint, NewFName) != INDEX_NONE
		|| StaticFindObjectFast(UObject::StaticClass(), Blueprint->WidgetTree, NewFName))
	{
		return Fail(FString::Printf(TEXT("the name %s is already used in this Blueprint"), *NewName));
	}
	Blueprint->Modify();
	Widget->Modify();
#if ENGINE_MINOR_VERSION >= 6
	Blueprint->OnVariableRenamed(OldFName, NewFName);
#endif
	Widget->SetDisplayLabel(NewFName.ToString());
	Widget->Rename(*NewFName.ToString());
	if (UUserWidget* CDO = Blueprint->GeneratedClass ? Blueprint->GeneratedClass->GetDefaultObject<UUserWidget>() : nullptr)
	{
		if (CDO->GetDesiredFocusWidgetName() == OldFName)
		{
			CDO->SetFlags(RF_Transactional);
			CDO->Modify();
			CDO->SetDesiredFocusWidget(NewFName);
		}
	}
	for (FDelegateEditorBinding& Binding : Blueprint->Bindings)
	{
		if (Binding.ObjectName == OldFName.ToString())
		{
			Binding.ObjectName = NewFName.ToString();
		}
	}
	for (UWidgetAnimation* Anim : Blueprint->Animations)
	{
		if (!Anim)
		{
			continue;
		}
		for (FWidgetAnimationBinding& AnimBinding : Anim->AnimationBindings)
		{
			if (AnimBinding.WidgetName == OldFName)
			{
				Anim->Modify();
				AnimBinding.WidgetName = NewFName;
			}
		}
	}
	for (UK2Node_ComponentBoundEvent* Node : BoundEvents(Blueprint))
	{
		if (Node->ComponentPropertyName == OldFName)
		{
			Node->Modify();
			Node->ComponentPropertyName = NewFName;
		}
	}
	FBlueprintEditorUtils::MarkBlueprintAsStructurallyModified(Blueprint);
	FBlueprintEditorUtils::ReplaceVariableReferences(Blueprint, OldFName, NewFName);
	return true;
}

bool UHoudiniAgentWidgetLibrary::SetWidgetProperty(UWidgetBlueprint* Blueprint, const FString& Name, const FString& Path, const FString& Value)
{
	UWidget* Widget = FindWidget(Blueprint, Name);
	if (!Widget)
	{
		return false;
	}
	UObject* Owner = nullptr;
	FProperty* Top = nullptr;
	FProperty* Leaf = nullptr;
	void* ValuePtr = nullptr;
	if (!ResolvePath(Widget, Path, Owner, Top, Leaf, ValuePtr))
	{
		return false;
	}
	Owner->SetFlags(RF_Transactional);
	Owner->Modify();
	Owner->PreEditChange(Top);
	bool bOk = true;
	if (const FTextProperty* TP = CastField<FTextProperty>(Leaf))
	{
		TP->SetPropertyValue(ValuePtr, FText::FromString(Value));
	}
	else if (const FStrProperty* SP = CastField<FStrProperty>(Leaf))
	{
		SP->SetPropertyValue(ValuePtr, Value);
	}
	else if (const FNameProperty* NP = CastField<FNameProperty>(Leaf))
	{
		NP->SetPropertyValue(ValuePtr, FName(*Value));
	}
	else
	{
		bOk = Leaf->ImportText_Direct(*Value, ValuePtr, Owner, PPF_None) != nullptr;
	}
	FPropertyChangedEvent Changed(Top, EPropertyChangeType::ValueSet);
	Owner->PostEditChangeProperty(Changed);
	if (!bOk)
	{
		return Fail(FString::Printf(TEXT("could not read \"%s\" as %s %s (current value: %s)"), *Value, *Leaf->GetCPPType(),
			*Leaf->GetName(), *Clip(ExportValue(Leaf, ValuePtr, Owner))));
	}
	if (Top->GetFName() == TEXT("bIsVariable"))
	{
		FBlueprintEditorUtils::MarkBlueprintAsStructurallyModified(Blueprint);
	}
	else
	{
		FBlueprintEditorUtils::MarkBlueprintAsModified(Blueprint);
	}
	return true;
}

FString UHoudiniAgentWidgetLibrary::GetWidgetProperty(UWidgetBlueprint* Blueprint, const FString& Name, const FString& Path)
{
	UWidget* Widget = FindWidget(Blueprint, Name);
	if (!Widget)
	{
		return FString();
	}
	UObject* Owner = nullptr;
	FProperty* Top = nullptr;
	FProperty* Leaf = nullptr;
	void* ValuePtr = nullptr;
	if (!ResolvePath(Widget, Path, Owner, Top, Leaf, ValuePtr))
	{
		return FString();
	}
	return ExportValue(Leaf, ValuePtr, Owner);
}

FString UHoudiniAgentWidgetLibrary::BindEvent(UWidgetBlueprint* Blueprint, const FString& Name, const FString& Event)
{
	UWidget* Widget = FindWidget(Blueprint, Name);
	if (!Widget)
	{
		return FString();
	}
	FMulticastDelegateProperty* Delegate = nullptr;
	TArray<FString> Available;
	for (TFieldIterator<FMulticastDelegateProperty> It(Widget->GetClass()); It; ++It)
	{
		if (!It->HasAnyPropertyFlags(CPF_BlueprintAssignable))
		{
			continue;
		}
		Available.Add(It->GetName());
		if (It->GetName().Equals(Event.TrimStartAndEnd(), ESearchCase::IgnoreCase))
		{
			Delegate = *It;
		}
	}
	if (!Delegate)
	{
		Fail(FString::Printf(TEXT("%s (%s) has no event %s (events: %s)"), *Widget->GetName(), *Widget->GetClass()->GetName(),
			*Event, Available.Num() ? *FString::Join(Available, TEXT(", ")) : TEXT("none")));
		return FString();
	}
	if (const UK2Node_ComponentBoundEvent* Existing = FKismetEditorUtilities::FindBoundEventForComponent(Blueprint, Delegate->GetFName(), Widget->GetFName()))
	{
		return Existing->GetName();
	}
	if (!Widget->bIsVariable)
	{
		Widget->Modify();
		Widget->bIsVariable = true;
		FBlueprintEditorUtils::MarkBlueprintAsStructurallyModified(Blueprint);
	}
	FKismetEditorUtilities::CompileBlueprint(Blueprint, EBlueprintCompileOptions::SkipGarbageCollection);
	FObjectProperty* Prop = Blueprint->SkeletonGeneratedClass
		? FindFProperty<FObjectProperty>(Blueprint->SkeletonGeneratedClass, Widget->GetFName()) : nullptr;
	if (!Prop)
	{
		Fail(FString::Printf(TEXT("%s is not a variable of the compiled Blueprint yet (fix compile errors first)"), *Widget->GetName()));
		return FString();
	}
	UEdGraph* Graph = FBlueprintEditorUtils::FindEventGraph(Blueprint);
	if (!Graph)
	{
		Fail(TEXT("the Blueprint has no event graph"));
		return FString();
	}
	const auto Place = Graph->GetGoodPlaceForNewNode();
	FGraphNodeCreator<UK2Node_ComponentBoundEvent> Creator(*Graph);
	UK2Node_ComponentBoundEvent* Node = Creator.CreateNode();
	Node->InitializeComponentBoundEventParams(Prop, Delegate);
	Node->NodePosX = static_cast<int32>(Place.X);
	Node->NodePosY = static_cast<int32>(Place.Y);
	Creator.Finalize();
	FBlueprintEditorUtils::MarkBlueprintAsStructurallyModified(Blueprint);
	return Node->GetName();
}

FString UHoudiniAgentWidgetLibrary::SnapshotWidgetTree(UWidgetBlueprint* Blueprint)
{
	if (!CheckBlueprint(Blueprint))
	{
		return FString();
	}
	FTreeSnapshot Snap;
	Snap.Tree.Reset(DuplicateObject<UWidgetTree>(Blueprint->WidgetTree, GetTransientPackage()));
#if ENGINE_MINOR_VERSION >= 6
	Snap.Guids = Blueprint->WidgetVariableNameToGuidMap;
#endif
	const FString Handle = FGuid::NewGuid().ToString(EGuidFormats::Short);
	GSnapshots.Add(Handle, MoveTemp(Snap));
	return Handle;
}

bool UHoudiniAgentWidgetLibrary::RestoreWidgetTree(UWidgetBlueprint* Blueprint, const FString& Handle)
{
	if (!CheckBlueprint(Blueprint))
	{
		return false;
	}
	const FTreeSnapshot* Snap = GSnapshots.Find(Handle);
	if (!Snap || !Snap->Tree.IsValid())
	{
		return Fail(FString::Printf(TEXT("no widget tree snapshot %s"), *Handle));
	}
	Blueprint->Modify();
	UWidgetTree* Old = Blueprint->WidgetTree;
	const FName TreeName = Old->GetFName();
	Old->Rename(*MakeUniqueObjectName(GetTransientPackage(), UWidgetTree::StaticClass(), TEXT("HoudiniAgentOldTree")).ToString(),
		GetTransientPackage(), REN_DontCreateRedirectors | REN_NonTransactional);
	UWidgetTree* Tree = DuplicateObject<UWidgetTree>(Snap->Tree.Get(), Blueprint, TreeName);
	Tree->SetFlags(RF_Transactional);
	Blueprint->WidgetTree = Tree;
#if ENGINE_MINOR_VERSION >= 6
	Blueprint->WidgetVariableNameToGuidMap = Snap->Guids;
#endif
	FBlueprintEditorUtils::MarkBlueprintAsStructurallyModified(Blueprint);
	return true;
}

void UHoudiniAgentWidgetLibrary::ReleaseWidgetSnapshot(const FString& Handle)
{
	GSnapshots.Remove(Handle);
}

bool UHoudiniAgentWidgetLibrary::CaptureWidget(UWidgetBlueprint* Blueprint, const FString& FilePath, int32 Width, int32 Height)
{
	if (!CheckBlueprint(Blueprint))
	{
		return false;
	}
	if (!Blueprint->GeneratedClass || Blueprint->Status == BS_Error)
	{
		return Fail(TEXT("the Widget Blueprint is not compiled (or has compile errors)"));
	}
	Width = FMath::Clamp(Width, 64, 4096);
	Height = FMath::Clamp(Height, 64, 4096);
	FWidgetBlueprintEditorUtils::FCreateWidgetFromBlueprintParams Params;
	Params.FlagsToApply = EWidgetDesignFlags::ExecutePreConstruct;
	UUserWidget* Instance = FWidgetBlueprintEditorUtils::CreateUserWidgetFromBlueprint(GetTransientPackage(), Blueprint, Params);
	if (!Instance)
	{
		return Fail(TEXT("could not create an instance of the widget"));
	}
	TSharedRef<SWidget> Slate = Instance->TakeWidget();
	FWidgetRenderer Renderer(false, true);   // no Slate gamma pass (it lightens colours twice); converted to sRGB below
	const FVector2D Size(Width, Height);
	UTextureRenderTarget2D* Target = Renderer.DrawWidget(Slate, Size);
	if (Target)
	{
		Renderer.DrawWidget(Target, Slate, Size, 0.f);       // second pass: text and images that load on first paint
	}
	FlushRenderingCommands();
	TArray<FColor> Pixels;
	FTextureRenderTargetResource* Resource = Target ? Target->GameThread_GetRenderTargetResource() : nullptr;
	const bool bRead = Resource && Resource->ReadPixels(Pixels);
	FWidgetBlueprintEditorUtils::DestroyUserWidget(Instance);
	if (!bRead || Pixels.Num() != Width * Height)
	{
		return Fail(TEXT("could not read the rendered widget"));
	}
	// The 8-bit target holds linear colour (what Slate writes without its gamma pass): convert to sRGB for the PNG,
	// with transparent areas over a dark grey like an empty game screen
	uint8 ToSRGB[256];
	for (int32 i = 0; i < 256; ++i)
	{
		ToSRGB[i] = FLinearColor(i / 255.f, 0.f, 0.f).ToFColorSRGB().R;
	}
	for (FColor& C : Pixels)
	{
		const float A = C.A / 255.f;
		C.R = static_cast<uint8>(ToSRGB[C.R] * A + 38 * (1.f - A) + 0.5f);
		C.G = static_cast<uint8>(ToSRGB[C.G] * A + 38 * (1.f - A) + 0.5f);
		C.B = static_cast<uint8>(ToSRGB[C.B] * A + 42 * (1.f - A) + 0.5f);
		C.A = 255;
	}
	FImageView Image(Pixels.GetData(), Width, Height, EGammaSpace::sRGB);
	if (!FImageUtils::SaveImageByExtension(*FilePath, Image))
	{
		return Fail(FString::Printf(TEXT("could not write %s"), *FilePath));
	}
	return true;
}
