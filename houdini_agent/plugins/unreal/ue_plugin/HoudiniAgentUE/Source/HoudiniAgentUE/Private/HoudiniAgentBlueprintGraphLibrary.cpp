#include "HoudiniAgentBlueprintGraphLibrary.h"

#include "BlueprintActionDatabase.h"
#include "BlueprintActionFilter.h"
#include "BlueprintEditor.h"
#include "BlueprintFunctionNodeSpawner.h"
#include "BlueprintNodeSpawner.h"
#include "BlueprintVariableNodeSpawner.h"
#include "Dom/JsonObject.h"
#include "EdGraph/EdGraph.h"
#include "EdGraph/EdGraphNode.h"
#include "EdGraph/EdGraphPin.h"
#include "EdGraphNode_Comment.h"
#include "EdGraphSchema_K2.h"
#include "EdGraphUtilities.h"
#include "Editor.h"
#include "Engine/Blueprint.h"
#include "Engine/SCS_Node.h"
#include "Engine/SimpleConstructionScript.h"
#include "Exporters/Exporter.h"
#include "Factories.h"
#include "HoudiniAgentError.h"
#include "K2Node_CallFunction.h"
#include "K2Node_Composite.h"
#include "K2Node_CustomEvent.h"
#include "K2Node_DynamicCast.h"
#include "K2Node_Event.h"
#include "K2Node_FunctionEntry.h"
#include "K2Node_MacroInstance.h"
#include "K2Node_StructOperation.h"
#include "K2Node_Variable.h"
#include "Kismet2/BlueprintEditorUtils.h"
#include "Kismet2/CompilerResultsLog.h"
#include "Kismet2/KismetEditorUtilities.h"
#include "Layout/SlateRect.h"
#include "Misc/ScopeExit.h"
#include "NodeDependingOnEnumInterface.h"
#include "ScopedTransaction.h"
#include "Serialization/JsonSerializer.h"
#include "Serialization/JsonWriter.h"
#include "Subsystems/AssetEditorSubsystem.h"
#include "UnrealExporter.h"
#include "Runtime/Launch/Resources/Version.h"
#if ENGINE_MINOR_VERSION >= 6
#include "Misc/StringOutputDevice.h"
#endif

#define LOCTEXT_NAMESPACE "HoudiniAgentBlueprintGraph"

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

	TSharedPtr<FJsonValue> Str(const FString& S) { return MakeShared<FJsonValueString>(S); }

	TArray<TSharedPtr<FJsonValue>> StrArray(const TArray<FString>& Items)
	{
		TArray<TSharedPtr<FJsonValue>> Out;
		for (const FString& S : Items)
		{
			Out.Add(Str(S));
		}
		return Out;
	}

	UBlueprint* BlueprintOf(const UEdGraph* Graph)
	{
		return Graph ? FBlueprintEditorUtils::FindBlueprintForGraph(Graph) : nullptr;
	}

	void Touch(UBlueprint* Blueprint, bool bStructural = false)
	{
		if (!Blueprint)
		{
			return;
		}
		if (bStructural)
		{
			FBlueprintEditorUtils::MarkBlueprintAsStructurallyModified(Blueprint);
		}
		else
		{
			FBlueprintEditorUtils::MarkBlueprintAsModified(Blueprint);
		}
	}

	// ── graphs ──

	struct FGraphEntry
	{
		UEdGraph* Graph;
		FString Path;
		FString Kind;
	};

	void CollectSubGraphs(UEdGraph* Graph, const FString& Path, TArray<FGraphEntry>& Out)
	{
		for (UEdGraph* Sub : Graph->SubGraphs)
		{
			if (Sub)
			{
				const FString SubPath = Path + TEXT("/") + Sub->GetName();
				Out.Add({Sub, SubPath, TEXT("collapsed")});
				CollectSubGraphs(Sub, SubPath, Out);
			}
		}
	}

	TArray<FGraphEntry> AllGraphs(UBlueprint* Blueprint, bool bTopLevelOnly = false)
	{
		TArray<FGraphEntry> Out;
		auto Add = [&](const TArray<TObjectPtr<UEdGraph>>& Graphs, const TCHAR* Kind)
		{
			for (UEdGraph* G : Graphs)
			{
				if (G)
				{
					Out.Add({G, G->GetName(), Kind});
					if (!bTopLevelOnly)
					{
						CollectSubGraphs(G, G->GetName(), Out);
					}
				}
			}
		};
		Add(Blueprint->UbergraphPages, TEXT("event"));
		Add(Blueprint->FunctionGraphs, TEXT("function"));
		Add(Blueprint->MacroGraphs, TEXT("macro"));
		Add(Blueprint->DelegateSignatureGraphs, TEXT("dispatcher"));
		for (FBPInterfaceDescription& Interface : Blueprint->ImplementedInterfaces)
		{
			Add(Interface.Graphs, TEXT("interface"));
		}
		return Out;
	}

	FString PathOf(UEdGraph* Graph)
	{
		FString Path = Graph ? Graph->GetName() : FString();
		UObject* Outer = Graph ? Graph->GetOuter() : nullptr;
		while (UEdGraphNode* Node = Cast<UEdGraphNode>(Outer))
		{
			UEdGraph* Parent = Node->GetGraph();
			if (!Parent)
			{
				break;
			}
			Path = Parent->GetName() + TEXT("/") + Path;
			Outer = Parent->GetOuter();
		}
		return Path;
	}

	// ── pins / nodes ──

	FString TerminalText(const FName& Category, const FName& SubCategory, const UObject* SubObject)
	{
		if (Category == UEdGraphSchema_K2::PC_Real)
		{
			return SubCategory == UEdGraphSchema_K2::PC_Double ? TEXT("double") : TEXT("float");
		}
		if (Category == UEdGraphSchema_K2::PC_Byte && SubObject)
		{
			return TEXT("enum:") + SubObject->GetName();
		}
		if (Category == UEdGraphSchema_K2::PC_Struct && SubObject)
		{
			return SubObject->GetName();
		}
		if (SubObject && (Category == UEdGraphSchema_K2::PC_Object || Category == UEdGraphSchema_K2::PC_Class
			|| Category == UEdGraphSchema_K2::PC_SoftObject || Category == UEdGraphSchema_K2::PC_SoftClass
			|| Category == UEdGraphSchema_K2::PC_Interface || Category == UEdGraphSchema_K2::PC_Enum))
		{
			return Category.ToString() + TEXT(":") + SubObject->GetName();
		}
		if (Category == UEdGraphSchema_K2::PC_Object && SubCategory == UEdGraphSchema_K2::PSC_Self)
		{
			return TEXT("object:self");
		}
		return Category.ToString();
	}

	FString TypeText(const FEdGraphPinType& Type)
	{
		const FString Terminal = TerminalText(Type.PinCategory, Type.PinSubCategory, Type.PinSubCategoryObject.Get());
		if (Type.IsArray())
		{
			return TEXT("array of ") + Terminal;
		}
		if (Type.IsSet())
		{
			return TEXT("set of ") + Terminal;
		}
		if (Type.IsMap())
		{
			return TEXT("map of ") + Terminal + TEXT(" to ") + TerminalText(Type.PinValueType.TerminalCategory,
				Type.PinValueType.TerminalSubCategory, Type.PinValueType.TerminalSubCategoryObject.Get());
		}
		return Terminal;
	}

	FString PinDefault(const UEdGraphPin* Pin)
	{
		if (Pin->DefaultObject)
		{
			return Pin->DefaultObject->GetPathName();
		}
		if (!Pin->DefaultTextValue.IsEmpty())
		{
			return Pin->DefaultTextValue.ToString();
		}
		return Pin->DefaultValue;
	}

	TSharedRef<FJsonObject> PinJson(UEdGraphNode* Node, UEdGraphPin* Pin, bool bFull)
	{
		TSharedRef<FJsonObject> P = MakeShared<FJsonObject>();
		P->SetStringField(TEXT("name"), Pin->PinName.ToString());
		const FString Label = Node->GetPinDisplayName(Pin).ToString();
		if (!Label.IsEmpty() && !Label.Equals(Pin->PinName.ToString(), ESearchCase::IgnoreCase))
		{
			P->SetStringField(TEXT("label"), Label);
		}
		P->SetStringField(TEXT("dir"), Pin->Direction == EGPD_Input ? TEXT("in") : TEXT("out"));
		P->SetStringField(TEXT("type"), TypeText(Pin->PinType));
		if (Pin->Direction == EGPD_Input && Pin->LinkedTo.Num() == 0)
		{
			const FString Default = PinDefault(Pin);
			const bool bChanged = Pin->DefaultObject || !Pin->DefaultTextValue.IsEmpty() || Pin->DefaultValue != Pin->AutogeneratedDefaultValue;
			if (!Default.IsEmpty() && (bFull || bChanged))
			{
				P->SetStringField(TEXT("default"), Default);
			}
		}
		TArray<FString> Links;
		for (const UEdGraphPin* Linked : Pin->LinkedTo)
		{
			if (Linked && Linked->GetOwningNode())
			{
				Links.Add(Linked->GetOwningNode()->GetName() + TEXT(".") + Linked->PinName.ToString());
			}
		}
		if (Links.Num())
		{
			P->SetArrayField(TEXT("links"), StrArray(Links));
		}
		if (bFull)
		{
			if (Pin->bHidden)
			{
				P->SetBoolField(TEXT("hidden"), true);
			}
			if (Pin->bAdvancedView)
			{
				P->SetBoolField(TEXT("advanced"), true);
			}
			if (!Pin->PinToolTip.IsEmpty())
			{
				P->SetStringField(TEXT("tooltip"), Pin->PinToolTip.Left(300));
			}
		}
		return P;
	}

	FString ShortClass(const UEdGraphNode* Node)
	{
		FString Name = Node->GetClass()->GetName();
		Name.RemoveFromStart(TEXT("K2Node_"));
		return Name;
	}

	bool Inside(const UEdGraphNode* Comment, const UEdGraphNode* Node)
	{
		return Node->NodePosX >= Comment->NodePosX && Node->NodePosY >= Comment->NodePosY
			&& Node->NodePosX <= Comment->NodePosX + Comment->NodeWidth && Node->NodePosY <= Comment->NodePosY + Comment->NodeHeight;
	}

	TSharedRef<FJsonObject> NodeJson(UEdGraphNode* Node, bool bFull)
	{
		TSharedRef<FJsonObject> N = MakeShared<FJsonObject>();
		N->SetStringField(TEXT("name"), Node->GetName());
		N->SetStringField(TEXT("class"), ShortClass(Node));
		N->SetStringField(TEXT("title"), Node->GetNodeTitle(ENodeTitleType::ListView).ToString());
		N->SetArrayField(TEXT("pos"), {MakeShared<FJsonValueNumber>(Node->NodePosX), MakeShared<FJsonValueNumber>(Node->NodePosY)});
		if (UEdGraphNode_Comment* Comment = Cast<UEdGraphNode_Comment>(Node))
		{
			N->SetStringField(TEXT("text"), Comment->NodeComment);
			N->SetArrayField(TEXT("size"), {MakeShared<FJsonValueNumber>(Comment->NodeWidth), MakeShared<FJsonValueNumber>(Comment->NodeHeight)});
			TArray<FString> Members;
			for (UEdGraphNode* Other : Node->GetGraph()->Nodes)
			{
				if (Other && Other != Node && !Other->IsA<UEdGraphNode_Comment>() && Inside(Node, Other))
				{
					Members.Add(Other->GetName());
				}
			}
			N->SetArrayField(TEXT("nodes"), StrArray(Members));
			return N;
		}
		if (Node->IsAutomaticallyPlacedGhostNode())
		{
			N->SetBoolField(TEXT("ghost"), true);       // the greyed-out BeginPlay / Tick of a new Blueprint; wire it to use it
		}
		else
		{
			if (!Node->NodeComment.IsEmpty())
			{
				N->SetStringField(TEXT("comment"), Node->NodeComment);
			}
			if (Node->GetDesiredEnabledState() == ENodeEnabledState::Disabled)
			{
				N->SetBoolField(TEXT("disabled"), true);
			}
			else if (Node->GetDesiredEnabledState() == ENodeEnabledState::DevelopmentOnly)
			{
				N->SetBoolField(TEXT("development_only"), true);
			}
		}
		if (const UK2Node_CallFunction* Call = Cast<UK2Node_CallFunction>(Node))
		{
			if (const UFunction* Function = Call->GetTargetFunction())
			{
				const UClass* Owner = Function->GetOwnerClass();
				N->SetStringField(TEXT("function"), (Owner ? Owner->GetName() + TEXT(".") : FString()) + Function->GetName());
				if (Function->HasMetaData(TEXT("Latent")))
				{
					N->SetBoolField(TEXT("latent"), true);
				}
			}
			if (Call->IsNodePure())
			{
				N->SetBoolField(TEXT("pure"), true);
			}
		}
		else if (const UK2Node_CustomEvent* Custom = Cast<UK2Node_CustomEvent>(Node))
		{
			N->SetStringField(TEXT("event"), Custom->CustomFunctionName.ToString());
			N->SetBoolField(TEXT("custom"), true);
		}
		else if (const UK2Node_Event* Event = Cast<UK2Node_Event>(Node))
		{
			N->SetStringField(TEXT("event"), Event->EventReference.GetMemberName().ToString());
		}
		else if (const UK2Node_Variable* Var = Cast<UK2Node_Variable>(Node))
		{
			N->SetStringField(TEXT("variable"), Var->VariableReference.GetMemberName().ToString());
		}
		else if (const UK2Node_MacroInstance* Macro = Cast<UK2Node_MacroInstance>(Node))
		{
			if (UEdGraph* MacroGraph = Macro->GetMacroGraph())
			{
				UBlueprint* Library = BlueprintOf(MacroGraph);
				N->SetStringField(TEXT("macro"), MacroGraph->GetName());
				if (Library && Library != BlueprintOf(Node->GetGraph()))
				{
					N->SetStringField(TEXT("macro_library"), Library->GetPathName());
				}
			}
		}
		else if (const UK2Node_Composite* Composite = Cast<UK2Node_Composite>(Node))
		{
			if (Composite->BoundGraph)
			{
				N->SetStringField(TEXT("graph"), PathOf(Composite->BoundGraph));
			}
		}
		else if (const UK2Node_DynamicCast* Cast_ = Cast<UK2Node_DynamicCast>(Node))
		{
			if (Cast_->TargetType)
			{
				N->SetStringField(TEXT("cast_to"), Cast_->TargetType->GetPathName());
			}
		}
		else if (const UK2Node_StructOperation* StructOp = Cast<UK2Node_StructOperation>(Node))
		{
			if (StructOp->StructType)
			{
				N->SetStringField(TEXT("struct"), StructOp->StructType->GetPathName());
			}
		}
		if (Node->bHasCompilerMessage)
		{
			N->SetStringField(TEXT("compiler"), FString::Printf(TEXT("%s: %s"),
				Node->ErrorType <= EMessageSeverity::Error ? TEXT("error") : TEXT("warning"), *Node->ErrorMsg));
		}
		TArray<TSharedPtr<FJsonValue>> Pins;
		for (UEdGraphPin* Pin : Node->Pins)
		{
			if (Pin && (bFull || !Pin->bHidden))
			{
				Pins.Add(MakeShared<FJsonValueObject>(PinJson(Node, Pin, bFull)));
			}
		}
		N->SetArrayField(TEXT("pins"), Pins);
		if (bFull)
		{
			N->SetStringField(TEXT("tooltip"), Node->GetTooltipText().ToString().Left(600));
			TSharedRef<FJsonObject> Props = MakeShared<FJsonObject>();
			for (TFieldIterator<FProperty> It(Node->GetClass()); It; ++It)
			{
				if (It->HasAnyPropertyFlags(CPF_Edit) && !It->HasAnyPropertyFlags(CPF_Deprecated))
				{
					FString Value;
					It->ExportTextItem_Direct(Value, It->ContainerPtrToValuePtr<void>(Node), nullptr, Node, PPF_None);
					Props->SetStringField(It->GetName(), Value.Left(500));
				}
			}
			N->SetObjectField(TEXT("props"), Props);
		}
		return N;
	}

	UEdGraphPin* FindPin(UEdGraphNode* Node, const FString& Name)
	{
		if (!Node)
		{
			return nullptr;
		}
		for (UEdGraphPin* Pin : Node->Pins)
		{
			if (Pin && Pin->PinName.ToString().Equals(Name, ESearchCase::IgnoreCase))
			{
				return Pin;
			}
		}
		for (UEdGraphPin* Pin : Node->Pins)
		{
			if (Pin && !Pin->bHidden && Node->GetPinDisplayName(Pin).ToString().Equals(Name, ESearchCase::IgnoreCase))
			{
				return Pin;
			}
		}
		GLastError = FString::Printf(TEXT("node %s has no pin '%s'"), *Node->GetName(), *Name);
		return nullptr;
	}

	// ── node type search: the Blueprint action database, cached ──

	struct FActionItem
	{
		TWeakObjectPtr<UBlueprintNodeSpawner> Spawner;
		FString Id;
		FString Title;
		FString EnglishTitle;
		FString Category;
		FString Haystack;     // lower-case title | category | keywords
	};

	TArray<FActionItem> GActions;
	int32 GActionCount = -1;

	const TArray<FActionItem>& Actions()
	{
		FBlueprintActionDatabase& Database = FBlueprintActionDatabase::Get();
		const FBlueprintActionDatabase::FActionRegistry& Registry = Database.GetAllActions();
		int32 Count = 0;
		for (const auto& Pair : Registry)
		{
			Count += Pair.Value.Num();
		}
		if (Count == GActionCount && GActions.Num())
		{
			return GActions;
		}
		GActions.Reset(Count);
		const UEdGraphSchema* K2Schema = GetDefault<UEdGraphSchema_K2>();
		for (const auto& Pair : Registry)
		{
			for (UBlueprintNodeSpawner* Spawner : Pair.Value)
			{
				if (!Spawner || !Spawner->NodeClass)
				{
					continue;
				}
				// The menu text is normally filled when the spawner is made. Priming against a graph asserts when the
				// Blueprint has no graph that suits the node (AnimGraph nodes in an Actor Blueprint ...), so prime
				// without one, and only node types a Blueprint graph can hold.
				const UEdGraphNode* Cdo = Spawner->NodeClass->GetDefaultObject<UEdGraphNode>();
				if (Spawner->DefaultMenuSignature.MenuName.IsEmpty() && (!Cdo || !Cdo->CanCreateUnderSpecifiedSchema(K2Schema)))
				{
					continue;
				}
				const FBlueprintActionUiSpec& Ui = Spawner->DefaultMenuSignature.MenuName.IsEmpty() ? Spawner->PrimeDefaultUiSpec() : Spawner->DefaultMenuSignature;
				FActionItem Item;
				Item.Spawner = Spawner;
				Item.Id = Spawner->GetSpawnerSignature().AsGuid().ToString(EGuidFormats::Digits);
				Item.Title = Ui.MenuName.ToString();
				Item.Category = Ui.Category.ToString();
				if (const FString* En = FTextInspector::GetSourceString(Ui.MenuName))
				{
					Item.EnglishTitle = *En;
				}
				if (Item.Title.IsEmpty())
				{
					continue;
				}
				// The editor may run in another language: match the English source text and C++ names as well
				auto Source = [](const FText& Text) { const FString* S = FTextInspector::GetSourceString(Text); return S ? *S : FString(); };
				FString Extra;
				if (const UBlueprintFunctionNodeSpawner* Fn = Cast<UBlueprintFunctionNodeSpawner>(Spawner))
				{
					if (const UFunction* Function = Fn->GetFunction())
					{
						Extra = Function->GetName() + TEXT(" ") + (Function->GetOwnerClass() ? Function->GetOwnerClass()->GetName() : FString());
					}
				}
				Item.Haystack = FString::Join(TArray<FString>{Item.Title, Item.Category, Ui.Keywords.ToString(), Source(Ui.MenuName),
					Source(Ui.Category), Source(Ui.Keywords), Extra, Spawner->NodeClass->GetName()}, TEXT(" | ")).ToLower();
				GActions.Add(MoveTemp(Item));
			}
		}
		GActionCount = Count;
		return GActions;
	}

	TSharedRef<FJsonObject> ActionJson(const FActionItem& Item)
	{
		TSharedRef<FJsonObject> A = MakeShared<FJsonObject>();
		A->SetStringField(TEXT("id"), Item.Id);
		A->SetStringField(TEXT("title"), Item.Title);
		if (!Item.EnglishTitle.IsEmpty() && Item.EnglishTitle != Item.Title)
		{
			A->SetStringField(TEXT("title_en"), Item.EnglishTitle);
		}
		A->SetStringField(TEXT("category"), Item.Category);
		UBlueprintNodeSpawner* Spawner = Item.Spawner.Get();
		if (!Spawner)
		{
			return A;
		}
		FString NodeClass = Spawner->NodeClass->GetName();
		NodeClass.RemoveFromStart(TEXT("K2Node_"));
		A->SetStringField(TEXT("node_class"), NodeClass);
		if (const UBlueprintFunctionNodeSpawner* Fn = Cast<UBlueprintFunctionNodeSpawner>(Spawner))
		{
			if (const UFunction* Function = Fn->GetFunction())
			{
				const UClass* Owner = Function->GetOwnerClass();
				A->SetStringField(TEXT("call"), (Owner ? Owner->GetName() + TEXT(".") : FString()) + Function->GetName());
			}
		}
		else if (const UBlueprintVariableNodeSpawner* Var = Cast<UBlueprintVariableNodeSpawner>(Spawner))
		{
			if (const FProperty* Property = Var->GetVarProperty())
			{
				A->SetStringField(TEXT("variable"), Property->GetName());
			}
		}
		return A;
	}

	// ── T3D import that keeps every node (function entry / result, events) and its name ──

	struct FRestoreFactory : public FCustomizableTextObjectFactory
	{
		TSet<UEdGraphNode*> SpawnedNodes;
		FRestoreFactory() : FCustomizableTextObjectFactory(GWarn) {}

		virtual bool CanCreateClass(UClass* ObjectClass, bool& bOmitSubObjs) const override
		{
			bOmitSubObjs = true;
			return ObjectClass->IsChildOf(UEdGraphNode::StaticClass());
		}

		virtual void ProcessConstructedObject(UObject* CreatedObject) override
		{
			if (UEdGraphNode* Node = Cast<UEdGraphNode>(CreatedObject))
			{
				SpawnedNodes.Add(Node);
				Node->GetGraph()->Nodes.Add(Node);
			}
		}
	};

	FString ExportGraphNodes(UEdGraph* Graph)
	{
		TSet<UObject*> Nodes;
		for (UEdGraphNode* Node : Graph->Nodes)
		{
			if (Node)
			{
				Nodes.Add(Node);
			}
		}
		FString Text;
		if (Nodes.Num())
		{
			// ExportNodesToText without PrepareForCopying: the nodes themselves stay untouched
			UnMarkAllObjects(EObjectMark(OBJECTMARK_TagExp | OBJECTMARK_TagImp));
			FStringOutputDevice Archive;
			const FExportObjectInnerContext Context;
			for (UObject* Node : Nodes)
			{
				UExporter::ExportToOutputDevice(&Context, Node, nullptr, Archive, TEXT("copy"), 0,
					PPF_ExportsNotFullyQualified | PPF_Copy | PPF_Delimited, false, Graph);
			}
			Text = Archive;
		}
		return Text;
	}

	void ClearGraph(UBlueprint* Blueprint, UEdGraph* Graph)
	{
		Graph->Modify();
		TArray<UEdGraphNode*> Nodes;
		for (UEdGraphNode* Node : Graph->Nodes)
		{
			if (Node)
			{
				Nodes.Add(Node);
			}
		}
		for (UEdGraphNode* Node : Nodes)
		{
			Node->Modify();
			Node->BreakAllNodeLinks();
			if (UK2Node_Composite* Composite = Cast<UK2Node_Composite>(Node))
			{
				if (Composite->BoundGraph)
				{
					Graph->SubGraphs.Remove(Composite->BoundGraph);
				}
			}
			Graph->RemoveNode(Node);
			// Free the name so the snapshot's node of the same name comes back under it
			Node->Rename(nullptr, GetTransientPackage(), REN_DontCreateRedirectors | REN_NonTransactional | REN_DoNotDirty);
		}
	}

	bool ImportGraphNodes(UEdGraph* Graph, const FString& Text)
	{
		if (Text.IsEmpty())
		{
			return true;
		}
		FRestoreFactory Factory;
		Factory.ProcessBuffer(Graph, RF_Transactional, Text);
		FEdGraphUtilities::PostProcessPastedNodes(Factory.SpawnedNodes);
		UEdGraphPin::ResolveAllPinReferences();
		return Factory.SpawnedNodes.Num() > 0;
	}

	// ── variable types ──

	UObject* FindTypeObject(const FString& Name, UClass* Kind)
	{
		if (Name.StartsWith(TEXT("/")))
		{
			return StaticLoadObject(Kind, nullptr, *Name);
		}
		return StaticFindFirstObject(Kind, *Name, EFindFirstObjectOptions::NativeFirst);
	}

	bool ParseTerminal(const FString& InText, FEdGraphPinType& Type)
	{
		const FString Text = InText.TrimStartAndEnd();
		const FString Lower = Text.ToLower();
		static const TMap<FString, FName> Basic = {
			{TEXT("bool"), UEdGraphSchema_K2::PC_Boolean}, {TEXT("boolean"), UEdGraphSchema_K2::PC_Boolean},
			{TEXT("byte"), UEdGraphSchema_K2::PC_Byte}, {TEXT("int"), UEdGraphSchema_K2::PC_Int},
			{TEXT("integer"), UEdGraphSchema_K2::PC_Int}, {TEXT("int64"), UEdGraphSchema_K2::PC_Int64},
			{TEXT("string"), UEdGraphSchema_K2::PC_String}, {TEXT("name"), UEdGraphSchema_K2::PC_Name},
			{TEXT("text"), UEdGraphSchema_K2::PC_Text}};
		if (const FName* Category = Basic.Find(Lower))
		{
			Type.PinCategory = *Category;
			return true;
		}
		if (Lower == TEXT("float") || Lower == TEXT("double") || Lower == TEXT("real"))
		{
			Type.PinCategory = UEdGraphSchema_K2::PC_Real;
			Type.PinSubCategory = Lower == TEXT("float") ? UEdGraphSchema_K2::PC_Float : UEdGraphSchema_K2::PC_Double;
			return true;
		}
		static const TMap<FString, FString> Structs = {
			{TEXT("vector"), TEXT("/Script/CoreUObject.Vector")}, {TEXT("rotator"), TEXT("/Script/CoreUObject.Rotator")},
			{TEXT("transform"), TEXT("/Script/CoreUObject.Transform")}, {TEXT("linearcolor"), TEXT("/Script/CoreUObject.LinearColor")},
			{TEXT("color"), TEXT("/Script/CoreUObject.Color")}, {TEXT("vector2d"), TEXT("/Script/CoreUObject.Vector2D")},
			{TEXT("quat"), TEXT("/Script/CoreUObject.Quat")}};
		FString Prefix, Rest;
		if (Text.Split(TEXT(":"), &Prefix, &Rest) && !Prefix.StartsWith(TEXT("/")))
		{
			static const TMap<FString, FName> Refs = {
				{TEXT("object"), UEdGraphSchema_K2::PC_Object}, {TEXT("class"), UEdGraphSchema_K2::PC_Class},
				{TEXT("softobject"), UEdGraphSchema_K2::PC_SoftObject}, {TEXT("softclass"), UEdGraphSchema_K2::PC_SoftClass},
				{TEXT("interface"), UEdGraphSchema_K2::PC_Interface}};
			const FName* Category = Refs.Find(Prefix.ToLower());
			UClass* Class = Category ? Cast<UClass>(FindTypeObject(Rest, UClass::StaticClass())) : nullptr;
			if (!Class)
			{
				GLastError = FString::Printf(TEXT("unknown type %s (object:/Script/Engine.Actor, class:Actor, softobject:StaticMesh ...)"), *Text);
				return false;
			}
			Type.PinCategory = *Category;
			Type.PinSubCategoryObject = Class;
			return true;
		}
		const FString* Known = Structs.Find(Lower);
		if (UScriptStruct* Struct = Cast<UScriptStruct>(FindTypeObject(Known ? *Known : Text, UScriptStruct::StaticClass())))
		{
			Type.PinCategory = UEdGraphSchema_K2::PC_Struct;
			Type.PinSubCategoryObject = Struct;
			return true;
		}
		if (UEnum* Enum = Cast<UEnum>(FindTypeObject(Text, UEnum::StaticClass())))
		{
			Type.PinCategory = UEdGraphSchema_K2::PC_Byte;
			Type.PinSubCategoryObject = Enum;
			return true;
		}
		GLastError = FString::Printf(TEXT("unknown type %s (bool, int, float, string, vector, a struct / enum path, object:<class> ...)"), *Text);
		return false;
	}

	// ── Blueprint editor access (collapse lives in protected FBlueprintEditor members) ──

	struct FBlueprintEditorAccess : public FBlueprintEditor
	{
		using FBlueprintEditor::CollapseSelectionToFunction;
		using FBlueprintEditor::CollapseNodes;

		static bool CanCollapseToFunction(FBlueprintEditor* Editor, TSet<UEdGraphNode*>& Nodes)
		{
			return static_cast<FBlueprintEditorAccess*>(Editor)->CanCollapseSelectionToFunction(Nodes);
		}
	};

	FBlueprintEditor* BlueprintEditorFor(UBlueprint* Blueprint, bool bOpen)
	{
		UAssetEditorSubsystem* Editors = GEditor ? GEditor->GetEditorSubsystem<UAssetEditorSubsystem>() : nullptr;
		if (!Editors)
		{
			return nullptr;
		}
		if (bOpen)
		{
			Editors->OpenEditorForAsset(Blueprint);
		}
		IAssetEditorInstance* Instance = Editors->FindEditorForAsset(Blueprint, false);
		if (!Instance)
		{
			return nullptr;
		}
		const FName Name = Instance->GetEditorName();
		if (Name != TEXT("BlueprintEditor") && Name != TEXT("AnimationBlueprintEditor") && Name != TEXT("WidgetBlueprintEditor"))
		{
			return nullptr;
		}
		return static_cast<FBlueprintEditor*>(Instance);
	}
}

FString UHoudiniAgentBlueprintGraphLibrary::DescribeBlueprint(UBlueprint* Blueprint)
{
	GLastError.Reset();
	if (!Blueprint)
	{
		GLastError = TEXT("no Blueprint given");
		return FString();
	}
	TSharedRef<FJsonObject> Root = MakeShared<FJsonObject>();
	Root->SetStringField(TEXT("blueprint"), Blueprint->GetPathName());
	Root->SetStringField(TEXT("parent"), Blueprint->ParentClass ? Blueprint->ParentClass->GetPathName() : FString());
	static const TCHAR* Status[] = {TEXT("unknown"), TEXT("dirty"), TEXT("error"), TEXT("up_to_date"), TEXT("being_created"), TEXT("up_to_date_with_warnings")};
	Root->SetStringField(TEXT("status"), Blueprint->Status < UE_ARRAY_COUNT(Status) ? Status[Blueprint->Status] : TEXT("?"));

	TArray<TSharedPtr<FJsonValue>> Graphs;
	for (const FGraphEntry& Entry : AllGraphs(Blueprint))
	{
		TSharedRef<FJsonObject> G = MakeShared<FJsonObject>();
		G->SetStringField(TEXT("path"), Entry.Path);
		G->SetStringField(TEXT("kind"), Entry.Kind);
		int32 Count = 0;
		TArray<FString> Events;
		for (UEdGraphNode* Node : Entry.Graph->Nodes)
		{
			if (!Node || Node->IsA<UEdGraphNode_Comment>())
			{
				continue;
			}
			++Count;
			if (const UK2Node_CustomEvent* Custom = Cast<UK2Node_CustomEvent>(Node))
			{
				Events.Add(Custom->CustomFunctionName.ToString());
			}
			else if (const UK2Node_Event* Event = Cast<UK2Node_Event>(Node))
			{
				Events.Add(Event->EventReference.GetMemberName().ToString());
			}
		}
		G->SetNumberField(TEXT("nodes"), Count);
		if (Events.Num())
		{
			G->SetArrayField(TEXT("events"), StrArray(Events));
		}
		Graphs.Add(MakeShared<FJsonValueObject>(G));
	}
	Root->SetArrayField(TEXT("graphs"), Graphs);

	TArray<TSharedPtr<FJsonValue>> Vars;
	for (const FBPVariableDescription& Var : Blueprint->NewVariables)
	{
		TSharedRef<FJsonObject> V = MakeShared<FJsonObject>();
		V->SetStringField(TEXT("name"), Var.VarName.ToString());
		V->SetStringField(TEXT("type"), TypeText(Var.VarType));
		if (!Var.Category.IsEmpty() && !Var.Category.EqualTo(UEdGraphSchema_K2::VR_DefaultCategory))
		{
			V->SetStringField(TEXT("category"), Var.Category.ToString());
		}
		// after a compile the default lives in the class default object
		FString Default = Var.DefaultValue;
		UClass* Generated = Blueprint->GeneratedClass;
		UObject* Cdo = Generated ? Generated->GetDefaultObject(false) : nullptr;
		if (FProperty* Property = Cdo ? FindFProperty<FProperty>(Generated, Var.VarName) : nullptr)
		{
			Default.Reset();
			Property->ExportTextItem_Direct(Default, Property->ContainerPtrToValuePtr<void>(Cdo), nullptr, Cdo, PPF_None);
		}
		if (!Default.IsEmpty())
		{
			V->SetStringField(TEXT("default"), Default.Left(300));
		}
		if (!(Var.PropertyFlags & CPF_DisableEditOnInstance))
		{
			V->SetBoolField(TEXT("instance_editable"), true);
		}
		if (Var.HasMetaData(FBlueprintMetadata::MD_ExposeOnSpawn))
		{
			V->SetBoolField(TEXT("expose_on_spawn"), true);
		}
		Vars.Add(MakeShared<FJsonValueObject>(V));
	}
	Root->SetArrayField(TEXT("variables"), Vars);

	TArray<TSharedPtr<FJsonValue>> Components;
	if (Blueprint->SimpleConstructionScript)
	{
		for (USCS_Node* Node : Blueprint->SimpleConstructionScript->GetAllNodes())
		{
			if (!Node)
			{
				continue;
			}
			TSharedRef<FJsonObject> C = MakeShared<FJsonObject>();
			C->SetStringField(TEXT("name"), Node->GetVariableName().ToString());
			C->SetStringField(TEXT("class"), Node->ComponentClass ? Node->ComponentClass->GetName() : FString());
			if (USCS_Node* Parent = Blueprint->SimpleConstructionScript->FindParentNode(Node))
			{
				C->SetStringField(TEXT("parent"), Parent->GetVariableName().ToString());
			}
			else if (!Node->ParentComponentOrVariableName.IsNone())
			{
				C->SetStringField(TEXT("parent"), Node->ParentComponentOrVariableName.ToString() + TEXT(" (inherited)"));
			}
			Components.Add(MakeShared<FJsonValueObject>(C));
		}
	}
	Root->SetArrayField(TEXT("components"), Components);

	TArray<FString> Interfaces;
	for (const FBPInterfaceDescription& Interface : Blueprint->ImplementedInterfaces)
	{
		if (Interface.Interface)
		{
			Interfaces.Add(Interface.Interface->GetPathName());
		}
	}
	Root->SetArrayField(TEXT("interfaces"), StrArray(Interfaces));
	return ToJson(Root);
}

UEdGraph* UHoudiniAgentBlueprintGraphLibrary::FindGraph(UBlueprint* Blueprint, const FString& Path)
{
	GLastError.Reset();
	if (!Blueprint)
	{
		GLastError = TEXT("no Blueprint given");
		return nullptr;
	}
	const FString Want = Path.TrimStartAndEnd().IsEmpty() ? TEXT("EventGraph") : Path.TrimStartAndEnd();
	TArray<FString> Names;
	for (const FGraphEntry& Entry : AllGraphs(Blueprint))
	{
		if (Entry.Path.Equals(Want, ESearchCase::IgnoreCase))
		{
			return Entry.Graph;
		}
		Names.Add(Entry.Path);
	}
	GLastError = FString::Printf(TEXT("no graph '%s' (graphs: %s)"), *Want, *FString::Join(Names, TEXT(", ")));
	return nullptr;
}

FString UHoudiniAgentBlueprintGraphLibrary::GraphPath(UEdGraph* Graph)
{
	return PathOf(Graph);
}

FString UHoudiniAgentBlueprintGraphLibrary::DescribeGraph(UEdGraph* Graph)
{
	GLastError.Reset();
	if (!Graph)
	{
		GLastError = TEXT("no graph given");
		return FString();
	}
	TSharedRef<FJsonObject> Root = MakeShared<FJsonObject>();
	Root->SetStringField(TEXT("graph"), PathOf(Graph));
	TArray<TSharedPtr<FJsonValue>> Nodes;
	for (UEdGraphNode* Node : Graph->Nodes)
	{
		if (Node)
		{
			Nodes.Add(MakeShared<FJsonValueObject>(NodeJson(Node, false)));
		}
	}
	Root->SetArrayField(TEXT("nodes"), Nodes);
	return ToJson(Root);
}

FString UHoudiniAgentBlueprintGraphLibrary::DescribeNode(UEdGraphNode* Node)
{
	GLastError.Reset();
	if (!Node)
	{
		GLastError = TEXT("no node given");
		return FString();
	}
	return ToJson(NodeJson(Node, true));
}

UEdGraphNode* UHoudiniAgentBlueprintGraphLibrary::FindNode(UEdGraph* Graph, const FString& Name)
{
	GLastError.Reset();
	if (!Graph)
	{
		GLastError = TEXT("no graph given");
		return nullptr;
	}
	for (UEdGraphNode* Node : Graph->Nodes)
	{
		if (Node && Node->GetName().Equals(Name, ESearchCase::IgnoreCase))
		{
			return Node;
		}
	}
	GLastError = FString::Printf(TEXT("no node '%s' in graph %s"), *Name, *PathOf(Graph));
	return nullptr;
}

TArray<FString> UHoudiniAgentBlueprintGraphLibrary::GetSelectedNodes(UBlueprint* Blueprint)
{
	GLastError.Reset();
	TArray<FString> Out;
	FBlueprintEditor* Editor = Blueprint ? BlueprintEditorFor(Blueprint, false) : nullptr;
	if (!Editor)
	{
		GLastError = TEXT("the Blueprint is not open in a Blueprint editor");
		return Out;
	}
	for (UObject* Object : Editor->GetSelectedNodes())
	{
		if (UEdGraphNode* Node = Cast<UEdGraphNode>(Object))
		{
			Out.Add(PathOf(Node->GetGraph()) + TEXT("\t") + Node->GetName());
		}
	}
	return Out;
}

FString UHoudiniAgentBlueprintGraphLibrary::SearchNodeTypes(UEdGraph* Graph, const FString& Query, int32 MaxResults)
{
	GLastError.Reset();
	if (!Graph)
	{
		GLastError = TEXT("no graph given");
		return FString();
	}
	TArray<FString> Words;
	Query.ToLower().ParseIntoArrayWS(Words);
	if (!Words.Num())
	{
		GLastError = TEXT("empty query");
		return FString();
	}
	const FString Phrase = FString::Join(Words, TEXT(" "));
	struct FHit { const FActionItem* Item; int32 Score; };
	TArray<FHit> Hits;
	for (const FActionItem& Item : Actions())
	{
		bool bAll = true;
		for (const FString& W : Words)
		{
			if (!Item.Haystack.Contains(W))
			{
				bAll = false;
				break;
			}
		}
		if (!bAll)
		{
			continue;
		}
		const FString Title = Item.Title.ToLower() + TEXT(" ") + Item.EnglishTitle.ToLower();
		int32 Score = 3;
		if (Item.Title.ToLower() == Phrase || Item.EnglishTitle.ToLower() == Phrase)
		{
			Score = 0;
		}
		else if (Item.Title.ToLower().StartsWith(Phrase) || Item.EnglishTitle.ToLower().StartsWith(Phrase))
		{
			Score = 1;
		}
		else
		{
			bool bInTitle = true;
			for (const FString& W : Words)
			{
				bInTitle &= Title.Contains(W);
			}
			Score = bInTitle ? 2 : 3;
		}
		Hits.Add({&Item, Score * 1000 + FMath::Min(Title.Len(), 999)});
	}
	Hits.Sort([](const FHit& A, const FHit& B) { return A.Score < B.Score; });
	const UEdGraphSchema* Schema = Graph->GetSchema();
	const bool bEventGraph = FBlueprintEditorUtils::IsEventGraph(Graph);
	TArray<TSharedPtr<FJsonValue>> Out;
	const int32 Max = FMath::Clamp(MaxResults, 1, 100);
	for (const FHit& Hit : Hits)
	{
		UBlueprintNodeSpawner* Spawner = Hit.Item->Spawner.Get();
		if (!Spawner)
		{
			continue;
		}
		const UEdGraphNode* Cdo = Spawner->NodeClass->GetDefaultObject<UEdGraphNode>();
		if (!Cdo || !Cdo->CanCreateUnderSpecifiedSchema(Schema))
		{
			continue;
		}
		if (!bEventGraph && Spawner->NodeClass->IsChildOf(UK2Node_Event::StaticClass()))
		{
			continue;       // events only live in event graphs
		}
		if (const UBlueprintFunctionNodeSpawner* Fn = Cast<UBlueprintFunctionNodeSpawner>(Spawner))
		{
			const UFunction* Function = Fn->GetFunction();
			if (!bEventGraph && Function && Function->HasMetaData(TEXT("Latent")))
			{
				continue;   // latent calls (Delay ...) only in event graphs
			}
		}
		Out.Add(MakeShared<FJsonValueObject>(ActionJson(*Hit.Item)));
		if (Out.Num() >= Max)
		{
			break;
		}
	}
	TSharedRef<FJsonObject> Root = MakeShared<FJsonObject>();
	Root->SetNumberField(TEXT("match_count"), Hits.Num());
	Root->SetArrayField(TEXT("types"), Out);
	return ToJson(Root);
}

UEdGraphNode* UHoudiniAgentBlueprintGraphLibrary::AddNodeByTypeId(UEdGraph* Graph, const FString& Id, FVector2D Position)
{
	GLastError.Reset();
	UBlueprint* Blueprint = BlueprintOf(Graph);
	if (!Blueprint)
	{
		GLastError = TEXT("need a Blueprint graph");
		return nullptr;
	}
	for (const FActionItem& Item : Actions())
	{
		if (Item.Id.Equals(Id, ESearchCase::IgnoreCase))
		{
			UBlueprintNodeSpawner* Spawner = Item.Spawner.Get();
			if (!Spawner)
			{
				break;
			}
			FScopedTransaction Transaction(LOCTEXT("AddByType", "Houdini Agent: Add Node"));
			Graph->Modify();
			UEdGraphNode* Node = Spawner->Invoke(Graph, IBlueprintNodeBinder::FBindingSet(), Position);
			if (!Node)
			{
				GLastError = FString::Printf(TEXT("could not place '%s' in %s"), *Item.Title, *PathOf(Graph));
				return nullptr;
			}
			Touch(Blueprint);
			return Node;
		}
	}
	GLastError = FString::Printf(TEXT("no node type with id %s (ids come from SearchNodeTypes in this editor session)"), *Id);
	return nullptr;
}

UEdGraphNode* UHoudiniAgentBlueprintGraphLibrary::AddNodeOfClass(UEdGraph* Graph, UClass* NodeClass, const TMap<FString, FString>& Properties, FVector2D Position)
{
	GLastError.Reset();
	UBlueprint* Blueprint = BlueprintOf(Graph);
	if (!Blueprint || !NodeClass || !NodeClass->IsChildOf(UEdGraphNode::StaticClass()) || NodeClass->HasAnyClassFlags(CLASS_Abstract))
	{
		GLastError = TEXT("need a Blueprint graph and a concrete graph node class");
		return nullptr;
	}
	if (!NodeClass->GetDefaultObject<UEdGraphNode>()->CanCreateUnderSpecifiedSchema(Graph->GetSchema()))
	{
		GLastError = FString::Printf(TEXT("%s cannot be placed in this kind of graph"), *NodeClass->GetName());
		return nullptr;
	}
	FScopedTransaction Transaction(LOCTEXT("AddOfClass", "Houdini Agent: Add Node"));
	Graph->Modify();
	UEdGraphNode* Node = NewObject<UEdGraphNode>(Graph, NodeClass, NAME_None, RF_Transactional);
	for (const TPair<FString, FString>& Pair : Properties)
	{
		if (Pair.Key.Equals(TEXT("Enum"), ESearchCase::IgnoreCase))
		{
			if (INodeDependingOnEnumInterface* EnumNode = Cast<INodeDependingOnEnumInterface>(Node))
			{
				UEnum* Enum = Cast<UEnum>(FindTypeObject(Pair.Value, UEnum::StaticClass()));
				if (!Enum)
				{
					GLastError = FString::Printf(TEXT("no enum %s"), *Pair.Value);
					Node->MarkAsGarbage();
					return nullptr;
				}
				EnumNode->ReloadEnum(Enum);
				continue;
			}
		}
		FProperty* Property = FindFProperty<FProperty>(NodeClass, *Pair.Key);
		if (!Property)
		{
			GLastError = FString::Printf(TEXT("%s has no property %s"), *NodeClass->GetName(), *Pair.Key);
			Node->MarkAsGarbage();
			return nullptr;
		}
		FStringOutputDevice Errors;
		const TCHAR* End = Property->ImportText_Direct(*Pair.Value, Property->ContainerPtrToValuePtr<void>(Node), Node, PPF_None, &Errors);
		if (!End || !Errors.IsEmpty())
		{
			GLastError = FString::Printf(TEXT("'%s' is not a valid %s: %s"), *Pair.Value, *Pair.Key, *Errors);
			Node->MarkAsGarbage();
			return nullptr;
		}
	}
	if (UK2Node_StructOperation* StructOp = Cast<UK2Node_StructOperation>(Node))
	{
		// Vector, Rotator, Transform, HitResult ... have native Make / Break functions; the generic node refuses them
		const bool bMake = NodeClass->GetName() == TEXT("K2Node_MakeStruct");
		const FString Native = StructOp->StructType ? StructOp->StructType->GetMetaData(bMake ? TEXT("HasNativeMake") : TEXT("HasNativeBreak")) : FString();
		if (!Native.IsEmpty())
		{
			Node->MarkAsGarbage();
			UFunction* Function = FindObject<UFunction>(nullptr, *Native);
			if (!Function)
			{
				GLastError = FString::Printf(TEXT("native %s function %s not found"), bMake ? TEXT("make") : TEXT("break"), *Native);
				return nullptr;
			}
			FGraphNodeCreator<UK2Node_CallFunction> Creator(*Graph);
			UK2Node_CallFunction* Call = Creator.CreateNode(false);
			Call->SetFromFunction(Function);
			Call->NodePosX = FMath::RoundToInt(Position.X);
			Call->NodePosY = FMath::RoundToInt(Position.Y);
			Creator.Finalize();
			Touch(Blueprint);
			return Call;
		}
	}
	Graph->AddNode(Node, true, false);
	Node->CreateNewGuid();
	Node->PostPlacedNewNode();
	if (Node->Pins.Num() == 0)
	{
		Node->AllocateDefaultPins();
	}
	Node->NodePosX = FMath::RoundToInt(Position.X);
	Node->NodePosY = FMath::RoundToInt(Position.Y);
	Touch(Blueprint);
	return Node;
}

UEdGraphNode* UHoudiniAgentBlueprintGraphLibrary::AddMacroNode(UEdGraph* Graph, const FString& MacroName, const FString& LibraryPath, FVector2D Position)
{
	GLastError.Reset();
	UBlueprint* Blueprint = BlueprintOf(Graph);
	if (!Blueprint)
	{
		GLastError = TEXT("need a Blueprint graph");
		return nullptr;
	}
	UEdGraph* Macro = nullptr;
	TArray<FString> Names;
	auto Search = [&](UBlueprint* Library)
	{
		for (UEdGraph* G : Library ? Library->MacroGraphs : TArray<TObjectPtr<UEdGraph>>())
		{
			if (G && G->GetName().Equals(MacroName, ESearchCase::IgnoreCase))
			{
				Macro = G;
			}
			else if (G)
			{
				Names.Add(G->GetName());
			}
		}
	};
	if (LibraryPath.IsEmpty())
	{
		Search(Blueprint);
	}
	if (!Macro)
	{
		const FString Path = LibraryPath.IsEmpty() ? TEXT("/Engine/EditorBlueprintResources/StandardMacros.StandardMacros") : LibraryPath;
		Search(LoadObject<UBlueprint>(nullptr, *Path));
	}
	if (!Macro)
	{
		GLastError = FString::Printf(TEXT("no macro %s (macros: %s)"), *MacroName, *FString::Join(Names, TEXT(", ")));
		return nullptr;
	}
	FScopedTransaction Transaction(LOCTEXT("AddMacro", "Houdini Agent: Add Macro"));
	Graph->Modify();
	FGraphNodeCreator<UK2Node_MacroInstance> Creator(*Graph);
	UK2Node_MacroInstance* Node = Creator.CreateNode(false);
	Node->SetMacroGraph(Macro);
	Node->NodePosX = FMath::RoundToInt(Position.X);
	Node->NodePosY = FMath::RoundToInt(Position.Y);
	Creator.Finalize();
	Touch(Blueprint);
	return Node;
}

bool UHoudiniAgentBlueprintGraphLibrary::BreakLink(UEdGraphNode* FromNode, const FString& FromPin, UEdGraphNode* ToNode, const FString& ToPin)
{
	GLastError.Reset();
	UEdGraphPin* A = FindPin(FromNode, FromPin);
	UEdGraphPin* B = A ? FindPin(ToNode, ToPin) : nullptr;
	if (!A || !B)
	{
		return false;
	}
	if (!A->LinkedTo.Contains(B))
	{
		GLastError = FString::Printf(TEXT("%s.%s and %s.%s are not linked"), *FromNode->GetName(), *FromPin, *ToNode->GetName(), *ToPin);
		return false;
	}
	FScopedTransaction Transaction(LOCTEXT("BreakLink", "Houdini Agent: Break Link"));
	FromNode->Modify();
	ToNode->Modify();
	FromNode->GetGraph()->GetSchema()->BreakSinglePinLink(A, B);
	Touch(BlueprintOf(FromNode->GetGraph()));
	return true;
}

bool UHoudiniAgentBlueprintGraphLibrary::MoveNode(UEdGraphNode* Node, int32 X, int32 Y)
{
	GLastError.Reset();
	if (!Node)
	{
		GLastError = TEXT("no node given");
		return false;
	}
	Node->Modify();
	Node->NodePosX = X;
	Node->NodePosY = Y;
	Touch(BlueprintOf(Node->GetGraph()));
	return true;
}

UEdGraphNode* UHoudiniAgentBlueprintGraphLibrary::AddComment(UEdGraph* Graph, const FString& Text, const TArray<UEdGraphNode*>& Nodes, int32 X, int32 Y, int32 W, int32 H)
{
	GLastError.Reset();
	UBlueprint* Blueprint = BlueprintOf(Graph);
	if (!Blueprint)
	{
		GLastError = TEXT("need a Blueprint graph");
		return nullptr;
	}
	if (Nodes.Num())
	{
		int32 MinX = TNumericLimits<int32>::Max(), MinY = MinX, MaxX = TNumericLimits<int32>::Lowest(), MaxY = MaxX;
		for (const UEdGraphNode* N : Nodes)
		{
			if (N)
			{
				MinX = FMath::Min(MinX, N->NodePosX);
				MinY = FMath::Min(MinY, N->NodePosY);
				MaxX = FMath::Max(MaxX, N->NodePosX + FMath::Max(N->NodeWidth, 200));
				MaxY = FMath::Max(MaxY, N->NodePosY + FMath::Max(N->NodeHeight, 100));
			}
		}
		X = MinX - 40;
		Y = MinY - 80;
		W = MaxX - MinX + 80;
		H = MaxY - MinY + 120;
	}
	FScopedTransaction Transaction(LOCTEXT("AddComment", "Houdini Agent: Add Comment"));
	Graph->Modify();
	FGraphNodeCreator<UEdGraphNode_Comment> Creator(*Graph);
	UEdGraphNode_Comment* Comment = Creator.CreateNode(false);
	Creator.Finalize();                 // PostPlacedNewNode sets the default "Comment" text and size
	Comment->NodeComment = Text;
	Comment->NodePosX = X;
	Comment->NodePosY = Y;
	Comment->NodeWidth = FMath::Max(W, 64);
	Comment->NodeHeight = FMath::Max(H, 64);
	Touch(Blueprint);
	return Comment;
}

bool UHoudiniAgentBlueprintGraphLibrary::AddVariable(UBlueprint* Blueprint, const FString& Name, const FString& Type, const FString& DefaultValue,
	bool bInstanceEditable, const FString& Category)
{
	GLastError.Reset();
	if (!Blueprint || Name.IsEmpty())
	{
		GLastError = TEXT("need a Blueprint and a variable name");
		return false;
	}
	FEdGraphPinType PinType;
	FString Terminal = Type.TrimStartAndEnd();
	if (Terminal.StartsWith(TEXT("array:"), ESearchCase::IgnoreCase))
	{
		PinType.ContainerType = EPinContainerType::Array;
		Terminal = Terminal.Mid(6);
	}
	else if (Terminal.StartsWith(TEXT("set:"), ESearchCase::IgnoreCase))
	{
		PinType.ContainerType = EPinContainerType::Set;
		Terminal = Terminal.Mid(4);
	}
	if (!ParseTerminal(Terminal, PinType))
	{
		return false;
	}
	const FName VarName(*Name);
	if (FBlueprintEditorUtils::FindNewVariableIndex(Blueprint, VarName) != INDEX_NONE)
	{
		GLastError = FString::Printf(TEXT("the Blueprint already has a variable %s"), *Name);
		return false;
	}
	if (!FBlueprintEditorUtils::AddMemberVariable(Blueprint, VarName, PinType, DefaultValue))
	{
		GLastError = FString::Printf(TEXT("could not add variable %s (name in use by a function / component?)"), *Name);
		return false;
	}
	if (bInstanceEditable)
	{
		FBlueprintEditorUtils::SetBlueprintOnlyEditableFlag(Blueprint, VarName, false);
	}
	if (!Category.IsEmpty())
	{
		FBlueprintEditorUtils::SetBlueprintVariableCategory(Blueprint, VarName, nullptr, FText::FromString(Category), true);
	}
	return true;
}

UEdGraphNode* UHoudiniAgentBlueprintGraphLibrary::CollapseNodes(UBlueprint* Blueprint, UEdGraph* Graph, const TArray<UEdGraphNode*>& Nodes, const FString& NewName, bool bToFunction)
{
	GLastError.Reset();
	if (!Blueprint || !Graph || !Nodes.Num())
	{
		GLastError = TEXT("need a Blueprint, a graph and the nodes to collapse");
		return nullptr;
	}
	const UEdGraphSchema_K2* Schema = GetDefault<UEdGraphSchema_K2>();
	TSet<UEdGraphNode*> Set;
	for (UEdGraphNode* Node : Nodes)
	{
		if (!Node || Node->GetGraph() != Graph)
		{
			GLastError = TEXT("every node must be in the given graph");
			return nullptr;
		}
		if (!Schema->CanEncapuslateNode(*Node))
		{
			GLastError = FString::Printf(TEXT("%s (%s) cannot be collapsed (events, function entry / result ...)"), *Node->GetName(),
				*Node->GetNodeTitle(ENodeTitleType::ListView).ToString());
			return nullptr;
		}
		Set.Add(Node);
	}
	UAssetEditorSubsystem* Editors = GEditor ? GEditor->GetEditorSubsystem<UAssetEditorSubsystem>() : nullptr;
	const bool bWasOpen = Editors && Editors->FindEditorForAsset(Blueprint, false) != nullptr;
	ON_SCOPE_EXIT
	{
		if (!bWasOpen && Editors)
		{
			Editors->CloseAllEditorsForAsset(Blueprint);
		}
	};
	FBlueprintEditor* Editor = BlueprintEditorFor(Blueprint, true);
	if (!Editor)
	{
		GLastError = TEXT("could not open the Blueprint editor");
		return nullptr;
	}
	TSharedPtr<SGraphEditor> GraphEditor = Editor->OpenGraphAndBringToFront(Graph);
	if (!GraphEditor.IsValid())
	{
		GLastError = TEXT("could not open the graph in the Blueprint editor");
		return nullptr;
	}
	TSet<UEdGraphNode*> Before;
	for (UEdGraphNode* Node : Graph->Nodes)
	{
		Before.Add(Node);
	}
	UEdGraphNode* Result = nullptr;
	UEdGraph* NewGraph = nullptr;
	{
		const FScopedTransaction Transaction(LOCTEXT("Collapse", "Houdini Agent: Collapse Nodes"));
		Blueprint->Modify();
		if (bToFunction)
		{
			if (!FBlueprintEditorAccess::CanCollapseToFunction(Editor, Set))
			{
				GLastError = TEXT("these nodes cannot become a function (more than one execution path in or out, or a latent node)");
				return nullptr;
			}
			UEdGraph* (FBlueprintEditor::*Collapse)(TSharedPtr<SGraphEditor>, TSet<UEdGraphNode*>&, UEdGraphNode*&) = &FBlueprintEditorAccess::CollapseSelectionToFunction;
			NewGraph = (Editor->*Collapse)(GraphEditor, Set, Result);
		}
		else
		{
			void (FBlueprintEditor::*Collapse)(TSet<UEdGraphNode*>&) = &FBlueprintEditorAccess::CollapseNodes;
			(Editor->*Collapse)(Set);
			for (UEdGraphNode* Node : Graph->Nodes)
			{
				if (Node && !Before.Contains(Node) && Node->IsA<UK2Node_Composite>())
				{
					Result = Node;
					NewGraph = Cast<UK2Node_Composite>(Node)->BoundGraph;
				}
			}
		}
		FBlueprintEditorUtils::MarkBlueprintAsStructurallyModified(Blueprint);
	}
	if (!Result || !NewGraph)
	{
		GLastError = TEXT("collapsing failed");
		return nullptr;
	}
	if (!NewName.IsEmpty())
	{
		FBlueprintEditorUtils::RenameGraph(NewGraph, NewName);
	}
	return Result;
}

FString UHoudiniAgentBlueprintGraphLibrary::SnapshotGraphs(UBlueprint* Blueprint)
{
	GLastError.Reset();
	if (!Blueprint)
	{
		GLastError = TEXT("no Blueprint given");
		return FString();
	}
	TSharedRef<FJsonObject> Root = MakeShared<FJsonObject>();
	FString Vars;
	if (FProperty* Property = FindFProperty<FProperty>(UBlueprint::StaticClass(), GET_MEMBER_NAME_CHECKED(UBlueprint, NewVariables)))
	{
		Property->ExportTextItem_Direct(Vars, Property->ContainerPtrToValuePtr<void>(Blueprint), nullptr, Blueprint, PPF_None);
	}
	Root->SetStringField(TEXT("variables"), Vars);
	TArray<TSharedPtr<FJsonValue>> Graphs;
	for (const FGraphEntry& Entry : AllGraphs(Blueprint, true))
	{
		if (Entry.Kind == TEXT("dispatcher"))
		{
			continue;
		}
		TSharedRef<FJsonObject> G = MakeShared<FJsonObject>();
		G->SetStringField(TEXT("name"), Entry.Path);
		G->SetStringField(TEXT("kind"), Entry.Kind);
		G->SetStringField(TEXT("text"), ExportGraphNodes(Entry.Graph));
		Graphs.Add(MakeShared<FJsonValueObject>(G));
	}
	Root->SetArrayField(TEXT("graphs"), Graphs);
	return ToJson(Root);
}

bool UHoudiniAgentBlueprintGraphLibrary::RestoreGraphs(UBlueprint* Blueprint, const FString& Snapshot)
{
	GLastError.Reset();
	TSharedPtr<FJsonObject> Root;
	if (!Blueprint || !FJsonSerializer::Deserialize(TJsonReaderFactory<>::Create(Snapshot), Root) || !Root.IsValid())
	{
		GLastError = TEXT("need a Blueprint and a SnapshotGraphs text");
		return false;
	}
	// An open Blueprint editor keeps widgets for the nodes about to be replaced: close it, reopen it afterwards
	UAssetEditorSubsystem* Editors = GEditor ? GEditor->GetEditorSubsystem<UAssetEditorSubsystem>() : nullptr;
	const bool bWasOpen = Editors && Editors->FindEditorForAsset(Blueprint, false) != nullptr;
	if (bWasOpen)
	{
		Editors->CloseAllEditorsForAsset(Blueprint);
	}
	ON_SCOPE_EXIT
	{
		if (bWasOpen)
		{
			Editors->OpenEditorForAsset(Blueprint);
		}
	};
	const FScopedTransaction Transaction(LOCTEXT("Restore", "Houdini Agent: Restore Blueprint Graphs"));
	Blueprint->Modify();
	TMap<FString, TSharedPtr<FJsonObject>> Wanted;
	for (const TSharedPtr<FJsonValue>& V : Root->GetArrayField(TEXT("graphs")))
	{
		const TSharedPtr<FJsonObject> G = V->AsObject();
		Wanted.Add(G->GetStringField(TEXT("name")), G);
	}
	// graphs added since the snapshot go away
	for (const FGraphEntry& Entry : AllGraphs(Blueprint, true))
	{
		if (Entry.Kind != TEXT("dispatcher") && Entry.Kind != TEXT("interface") && !Wanted.Contains(Entry.Path))
		{
			FBlueprintEditorUtils::RemoveGraph(Blueprint, Entry.Graph, EGraphRemoveFlags::MarkTransient);
		}
	}
	// variables
	if (FProperty* Property = FindFProperty<FProperty>(UBlueprint::StaticClass(), GET_MEMBER_NAME_CHECKED(UBlueprint, NewVariables)))
	{
		FStringOutputDevice Errors;
		Property->ImportText_Direct(*Root->GetStringField(TEXT("variables")), Property->ContainerPtrToValuePtr<void>(Blueprint), Blueprint, PPF_None, &Errors);
		if (!Errors.IsEmpty())
		{
			GLastError = TEXT("restoring variables: ") + Errors;
			return false;
		}
	}
	// graphs: recreate missing ones, then replace every node
	for (const TPair<FString, TSharedPtr<FJsonObject>>& Pair : Wanted)
	{
		UEdGraph* Graph = nullptr;
		for (const FGraphEntry& Entry : AllGraphs(Blueprint, true))
		{
			if (Entry.Path == Pair.Key)
			{
				Graph = Entry.Graph;
			}
		}
		const FString Kind = Pair.Value->GetStringField(TEXT("kind"));
		if (!Graph)
		{
			if (Kind == TEXT("interface"))
			{
				continue;
			}
			Graph = FBlueprintEditorUtils::CreateNewGraph(Blueprint, FName(*Pair.Key), UEdGraph::StaticClass(), UEdGraphSchema_K2::StaticClass());
			(Kind == TEXT("event") ? Blueprint->UbergraphPages : Kind == TEXT("macro") ? Blueprint->MacroGraphs : Blueprint->FunctionGraphs).Add(Graph);
		}
		ClearGraph(Blueprint, Graph);
		ImportGraphNodes(Graph, Pair.Value->GetStringField(TEXT("text")));
	}
	FBlueprintEditorUtils::MarkBlueprintAsStructurallyModified(Blueprint);
	return true;
}

FString UHoudiniAgentBlueprintGraphLibrary::CompileReport(UBlueprint* Blueprint)
{
	GLastError.Reset();
	if (!Blueprint)
	{
		GLastError = TEXT("no Blueprint given");
		return FString();
	}
	FCompilerResultsLog Results;
	Results.bSilentMode = true;
	Results.bLogInfoOnly = false;
	FKismetEditorUtilities::CompileBlueprint(Blueprint, EBlueprintCompileOptions::SkipGarbageCollection, &Results);
	TSharedRef<FJsonObject> Root = MakeShared<FJsonObject>();
	Root->SetBoolField(TEXT("ok"), Blueprint->Status != BS_Error && Results.NumErrors == 0);
	TArray<TSharedPtr<FJsonValue>> Messages;
	for (const TSharedRef<FTokenizedMessage>& Message : Results.Messages)
	{
		const EMessageSeverity::Type Severity = Message->GetSeverity();
		if (Severity == EMessageSeverity::Info)
		{
			continue;
		}
		TSharedRef<FJsonObject> M = MakeShared<FJsonObject>();
		M->SetStringField(TEXT("severity"), Severity == EMessageSeverity::Error ? TEXT("error") : TEXT("warning"));
		M->SetStringField(TEXT("text"), Message->ToText().ToString().Left(600));
		Messages.Add(MakeShared<FJsonValueObject>(M));
	}
	Root->SetArrayField(TEXT("messages"), Messages);
	TArray<TSharedPtr<FJsonValue>> Flagged;
	for (const FGraphEntry& Entry : AllGraphs(Blueprint))
	{
		for (UEdGraphNode* Node : Entry.Graph->Nodes)
		{
			if (Node && Node->bHasCompilerMessage)
			{
				TSharedRef<FJsonObject> F = MakeShared<FJsonObject>();
				F->SetStringField(TEXT("graph"), Entry.Path);
				F->SetStringField(TEXT("node"), Node->GetName());
				F->SetStringField(TEXT("title"), Node->GetNodeTitle(ENodeTitleType::ListView).ToString());
				F->SetStringField(TEXT("severity"), Node->ErrorType <= EMessageSeverity::Error ? TEXT("error") : TEXT("warning"));
				F->SetStringField(TEXT("message"), Node->ErrorMsg.Left(600));
				Flagged.Add(MakeShared<FJsonValueObject>(F));
			}
		}
	}
	Root->SetArrayField(TEXT("nodes"), Flagged);
	return ToJson(Root);
}

#undef LOCTEXT_NAMESPACE
