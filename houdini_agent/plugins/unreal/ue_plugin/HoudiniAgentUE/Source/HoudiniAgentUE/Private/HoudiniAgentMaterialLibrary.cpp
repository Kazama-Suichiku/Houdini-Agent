#include "HoudiniAgentMaterialLibrary.h"

#include "HoudiniAgentError.h"
#include "AssetRegistry/AssetRegistryModule.h"
#include "Dom/JsonObject.h"
#include "MaterialShared.h"
#include "Materials/Material.h"
#include "Materials/MaterialExpression.h"
#include "Materials/MaterialExpressionAppendVector.h"
#include "Materials/MaterialExpressionComment.h"
#include "Materials/MaterialExpressionComponentMask.h"
#include "Materials/MaterialExpressionFunctionInput.h"
#include "Materials/MaterialExpressionFunctionOutput.h"
#include "Materials/MaterialExpressionMaterialFunctionCall.h"
#include "Materials/MaterialExpressionParameter.h"
#include "Materials/MaterialExpressionTextureSampleParameter.h"
#include "Materials/MaterialFunction.h"
#include "Materials/MaterialInterface.h"
#include "Misc/PackageName.h"
#include "RHIGlobals.h"
#include "Runtime/Launch/Resources/Version.h"
#include "Serialization/JsonSerializer.h"
#include "Serialization/JsonWriter.h"
#include "UObject/Package.h"
#include "UObject/UObjectGlobals.h"
#include "UObject/UnrealType.h"

using HoudiniAgent::GLastError;

namespace
{
	TConstArrayView<TObjectPtr<UMaterialExpression>> Expressions(UObject* Owner)
	{
		if (UMaterial* M = Cast<UMaterial>(Owner))
		{
			return M->GetExpressions();
		}
		if (UMaterialFunction* F = Cast<UMaterialFunction>(Owner))
		{
			return F->GetExpressions();
		}
		return {};
	}

	TConstArrayView<TObjectPtr<UMaterialExpressionComment>> Comments(UObject* Owner)
	{
		if (UMaterial* M = Cast<UMaterial>(Owner))
		{
			return M->GetEditorComments();
		}
		if (UMaterialFunction* F = Cast<UMaterialFunction>(Owner))
		{
			return F->GetEditorComments();
		}
		return {};
	}

	FMaterialExpressionCollection* Collection(UObject* Owner)
	{
		if (UMaterial* M = Cast<UMaterial>(Owner))
		{
			return &M->GetExpressionCollection();
		}
		if (UMaterialFunction* F = Cast<UMaterialFunction>(Owner))
		{
			return &F->GetExpressionCollection();
		}
		return nullptr;
	}

	bool CheckOwner(UObject* Owner)
	{
		if (!Owner || !(Owner->IsA<UMaterial>() || Owner->IsA<UMaterialFunction>()))
		{
			GLastError = TEXT("pass a Material or MaterialFunction (not an instance: read instance parameters with MaterialEditingLibrary)");
			return false;
		}
		return true;
	}

	/** A new node owned by a Material / MaterialFunction, registered like the material editor does. */
	template <typename T>
	T* NewNode(UObject* Owner, int32 X, int32 Y)
	{
		T* Node = NewObject<T>(Owner, NAME_None, RF_Transactional);
		if (UMaterial* M = Cast<UMaterial>(Owner))
		{
			Node->Material = M;
		}
		if (UMaterialFunction* F = Cast<UMaterialFunction>(Owner))
		{
			Node->Function = F;
		}
		Node->MaterialExpressionEditorX = X;
		Node->MaterialExpressionEditorY = Y;
		if (UMaterialExpressionComment* C = Cast<UMaterialExpressionComment>(Node))
		{
			Collection(Owner)->AddComment(C);
		}
		else
		{
			Collection(Owner)->AddExpression(Node);
		}
		Node->UpdateMaterialExpressionGuid(true, true);
		return Node;
	}

	void RemoveNode(UObject* Owner, UMaterialExpression* Node)
	{
		Node->Modify();
		Collection(Owner)->RemoveExpression(Node);
		if (UMaterial* M = Cast<UMaterial>(Owner))
		{
			M->RemoveExpressionParameter(Node);
		}
		Node->MarkAsGarbage();
	}

	/** Output pin name of Source's output OutputIndex ("" for the default / only output). */
	FString OutputName(UMaterialExpression* Source, int32 OutputIndex)
	{
		TArray<FExpressionOutput>& Outputs = Source->GetOutputs();
		return Outputs.IsValidIndex(OutputIndex) && Outputs.Num() > 1 ? Outputs[OutputIndex].OutputName.ToString() : FString();
	}

	FString PropertyText(const FProperty* Prop, const void* Container)
	{
		FString Text;
		Prop->ExportTextItem_Direct(Text, Prop->ContainerPtrToValuePtr<void>(Container), nullptr, nullptr, PPF_None);
		return Text;
	}

	bool IsExpressionInputStruct(const FProperty* Prop)
	{
		static const UScriptStruct* InputStruct = FindObject<UScriptStruct>(nullptr, TEXT("/Script/Engine.ExpressionInput"));
		const FStructProperty* S = CastField<FStructProperty>(Prop);
		if (const FArrayProperty* A = CastField<FArrayProperty>(Prop))
		{
			S = CastField<FStructProperty>(A->Inner);
		}
		return S && S->Struct && (S->Struct->GetName().EndsWith(TEXT("Input")) || (InputStruct && S->Struct->IsChildOf(InputStruct)));
	}

	bool IsNodeProperty(const FProperty* Prop)
	{
		return Prop->GetOwnerClass() != UMaterialExpression::StaticClass() && Prop->HasAnyPropertyFlags(CPF_Edit)
			&& !Prop->HasAnyPropertyFlags(CPF_Deprecated | CPF_Transient) && !IsExpressionInputStruct(Prop);
	}

	const UEnum* PropertyEnum(const FProperty* Prop)
	{
		if (const FEnumProperty* E = CastField<FEnumProperty>(Prop))
		{
			return E->GetEnum();
		}
		if (const FByteProperty* B = CastField<FByteProperty>(Prop))
		{
			return B->Enum;
		}
		return nullptr;
	}

	/** Editable properties declared below UMaterialExpression as UE text; bFull adds type / enum values, uncut. */
	TSharedRef<FJsonObject> NodeProperties(UMaterialExpression* Expr, bool bFull)
	{
		TSharedRef<FJsonObject> Props = MakeShared<FJsonObject>();
		for (TFieldIterator<FProperty> It(Expr->GetClass()); It; ++It)
		{
			const FProperty* Prop = *It;
			if (!IsNodeProperty(Prop))
			{
				continue;
			}
			FString Text = PropertyText(Prop, Expr);
			if (!bFull)
			{
				const int32 Limit = Prop->GetName() == TEXT("Code") ? 1200 : 200;
				if (Text.Len() > Limit)
				{
					Text = Text.Left(Limit) + TEXT("...(cut, read the node in full)");
				}
				Props->SetStringField(Prop->GetName(), Text);
				continue;
			}
			TSharedRef<FJsonObject> P = MakeShared<FJsonObject>();
			P->SetStringField(TEXT("type"), Prop->GetCPPType());
			P->SetStringField(TEXT("value"), Text);
			if (const UEnum* Enum = PropertyEnum(Prop))
			{
				TArray<TSharedPtr<FJsonValue>> Options;
				for (int32 i = 0; i < Enum->NumEnums() - 1; ++i)
				{
					if (!Enum->HasMetaData(TEXT("Hidden"), i))
					{
						Options.Add(MakeShared<FJsonValueString>(Enum->GetNameStringByIndex(i)));
					}
				}
				P->SetArrayField(TEXT("options"), Options);
			}
			if (const FString* Tip = Prop->FindMetaData(TEXT("ToolTip")))
			{
				P->SetStringField(TEXT("tooltip"), Tip->Left(300));
			}
			Props->SetObjectField(Prop->GetName(), P);
		}
		return Props;
	}

	TSharedRef<FJsonObject> NodeJson(UMaterialExpression* Expr, bool bFull)
	{
		TSharedRef<FJsonObject> Node = MakeShared<FJsonObject>();
		Node->SetStringField(TEXT("name"), Expr->GetName());
		Node->SetStringField(TEXT("class"), Expr->GetClass()->GetName());
		Node->SetNumberField(TEXT("x"), Expr->MaterialExpressionEditorX);
		Node->SetNumberField(TEXT("y"), Expr->MaterialExpressionEditorY);
		if (!Expr->Desc.IsEmpty())
		{
			Node->SetStringField(TEXT("desc"), Expr->Desc);
		}
		TArray<FString> Captions;
		Expr->GetCaption(Captions);
		Node->SetStringField(TEXT("caption"), FString::Join(Captions, TEXT(" / ")));
		if (UMaterialExpressionMaterialFunctionCall* Call = Cast<UMaterialExpressionMaterialFunctionCall>(Expr))
		{
			Node->SetStringField(TEXT("function"), Call->MaterialFunction ? Call->MaterialFunction->GetPathName() : FString());
		}
		Node->SetObjectField(TEXT("props"), NodeProperties(Expr, bFull));

		TArray<TSharedPtr<FJsonValue>> Inputs;
		for (FExpressionInputIterator It{ Expr }; It; ++It)
		{
			TSharedRef<FJsonObject> In = MakeShared<FJsonObject>();
			In->SetStringField(TEXT("input"), Expr->GetInputName(It.Index).ToString());
			if (It.Input->Expression)
			{
				In->SetStringField(TEXT("from"), It.Input->Expression->GetName());
				In->SetStringField(TEXT("from_output"), OutputName(It.Input->Expression, It.Input->OutputIndex));
			}
			Inputs.Add(MakeShared<FJsonValueObject>(In));
		}
		Node->SetArrayField(TEXT("inputs"), Inputs);

		TArray<FExpressionOutput>& Outputs = Expr->GetOutputs();
		if (Outputs.Num() > 1 || Expr->IsA<UMaterialExpressionMaterialFunctionCall>())
		{
			TArray<TSharedPtr<FJsonValue>> Outs;
			for (const FExpressionOutput& O : Outputs)
			{
				Outs.Add(MakeShared<FJsonValueString>(O.OutputName.ToString()));
			}
			Node->SetArrayField(TEXT("outputs"), Outs);
		}
		return Node;
	}

	FString ToJson(const TSharedRef<FJsonObject>& Root)
	{
		FString Out;
		TSharedRef<TJsonWriter<>> Writer = TJsonWriterFactory<>::Create(&Out);
		FJsonSerializer::Serialize(Root, Writer);
		return Out;
	}

	// ── material value types (for function inputs made by CollapseToFunction) ──

	int32 FloatWidth(uint32 Type)
	{
		switch (Type)
		{
		case MCT_Float1: return 1;
		case MCT_Float2: return 2;
		case MCT_Float3: return 3;
		case MCT_Float4: return 4;
		default: return 0;
		}
	}

	uint32 FloatType(int32 Width)
	{
		return Width <= 1 ? MCT_Float1 : Width == 2 ? MCT_Float2 : Width == 3 ? MCT_Float3 : MCT_Float4;
	}

	/** Best guess of what Expr's output OutputIndex carries; generic float outputs take the widest input. */
	uint32 GuessType(UMaterialExpression* Expr, int32 OutputIndex, int32 Depth = 0)
	{
		TArray<FExpressionOutput>& Outputs = Expr->GetOutputs();
		if (Outputs.IsValidIndex(OutputIndex) && Outputs[OutputIndex].Mask)
		{
			const FExpressionOutput& O = Outputs[OutputIndex];
			return FloatType(O.MaskR + O.MaskG + O.MaskB + O.MaskA);
		}
		if (UMaterialExpressionComponentMask* Mask = Cast<UMaterialExpressionComponentMask>(Expr))
		{
			return FloatType(Mask->R + Mask->G + Mask->B + Mask->A);
		}
		if (UMaterialExpressionAppendVector* Append = Cast<UMaterialExpressionAppendVector>(Expr))
		{
			int32 W = 0;
			for (FExpressionInput* In : { &Append->A, &Append->B })
			{
				W += In->Expression ? FMath::Max(1, FloatWidth(GuessType(In->Expression, In->OutputIndex, Depth + 1))) : 1;
			}
			return FloatType(W);
		}
		const uint32 Type = Expr->GetOutputType(OutputIndex);
		if (Type != MCT_Float && Type != MCT_Unknown)
		{
			return Type;
		}
		int32 Widest = 0;
		if (Depth < 12)
		{
			for (FExpressionInputIterator It{ Expr }; It; ++It)
			{
				if (It.Input->Expression)
				{
					Widest = FMath::Max(Widest, FloatWidth(GuessType(It.Input->Expression, It.Input->OutputIndex, Depth + 1)));
				}
			}
		}
		return FloatType(FMath::Max(Widest, 1));
	}

	EFunctionInputType InputTypeFor(uint32 Type)
	{
		switch (Type)
		{
		case MCT_Float1: return FunctionInput_Scalar;
		case MCT_Float2: return FunctionInput_Vector2;
		case MCT_Float3: return FunctionInput_Vector3;
		case MCT_Float4: return FunctionInput_Vector4;
		case MCT_Texture:
		case MCT_Texture2D: return FunctionInput_Texture2D;
		case MCT_TextureCube: return FunctionInput_TextureCube;
		case MCT_Texture2DArray: return FunctionInput_Texture2DArray;
		case MCT_VolumeTexture: return FunctionInput_VolumeTexture;
		case MCT_StaticBool: return FunctionInput_StaticBool;
		case MCT_MaterialAttributes: return FunctionInput_MaterialAttributes;
		default: return FunctionInput_Vector3;
		}
	}

	/** A pin name from the node a link comes from: its parameter name, or its caption, plus the output pin. */
	FString PinBaseName(UMaterialExpression* Source, int32 OutputIndex)
	{
		FString Base;
		if (UMaterialExpressionParameter* P = Cast<UMaterialExpressionParameter>(Source))
		{
			Base = P->ParameterName.ToString();
		}
		else if (UMaterialExpressionTextureSampleParameter* T = Cast<UMaterialExpressionTextureSampleParameter>(Source))
		{
			Base = T->ParameterName.ToString();
		}
		else
		{
			Base = Source->GetClass()->GetName();
			Base.RemoveFromStart(TEXT("MaterialExpression"));
		}
		const FString Pin = OutputName(Source, OutputIndex);
		return Pin.IsEmpty() ? Base : Base + TEXT("_") + Pin;
	}

	FName UniquePinName(const FString& Base, TSet<FName>& Used)
	{
		FName Name(*Base);
		for (int32 i = 2; Used.Contains(Name); ++i)
		{
			Name = FName(*FString::Printf(TEXT("%s_%d"), *Base, i));
		}
		Used.Add(Name);
		return Name;
	}
}

FString UHoudiniAgentMaterialLibrary::DescribeGraph(UObject* MaterialOrFunction)
{
	if (!CheckOwner(MaterialOrFunction))
	{
		return FString();
	}
	TSharedRef<FJsonObject> Root = MakeShared<FJsonObject>();
	Root->SetStringField(TEXT("asset"), MaterialOrFunction->GetPathName());
	Root->SetStringField(TEXT("kind"), MaterialOrFunction->GetClass()->GetName());

	if (UMaterial* M = Cast<UMaterial>(MaterialOrFunction))
	{
		TSharedRef<FJsonObject> Settings = MakeShared<FJsonObject>();
		for (const TCHAR* Name : { TEXT("MaterialDomain"), TEXT("BlendMode"), TEXT("ShadingModel"), TEXT("TwoSided"),
								   TEXT("bUseMaterialAttributes"), TEXT("OpacityMaskClipValue"), TEXT("BlendableLocation"),
								   TEXT("bTangentSpaceNormal"), TEXT("bUsedWithInstancedStaticMeshes"), TEXT("bUsedWithSkeletalMesh"),
								   TEXT("bUsedWithNanite") })
		{
			if (const FProperty* Prop = UMaterial::StaticClass()->FindPropertyByName(Name))
			{
				Settings->SetStringField(Name, PropertyText(Prop, M));
			}
		}
		Root->SetObjectField(TEXT("settings"), Settings);

		TArray<TSharedPtr<FJsonValue>> Outputs;
		const UEnum* PropEnum = StaticEnum<EMaterialProperty>();
		for (int32 P = 0; P < MP_MAX; ++P)
		{
			FExpressionInput* In = M->GetExpressionInputForProperty(static_cast<EMaterialProperty>(P));
			if (!In || !In->Expression)
			{
				continue;
			}
			TSharedRef<FJsonObject> O = MakeShared<FJsonObject>();
			FString PropName = PropEnum ? PropEnum->GetNameStringByValue(P) : FString::FromInt(P);
			PropName.RemoveFromStart(TEXT("MP_"));
			O->SetStringField(TEXT("property"), PropName);
			O->SetStringField(TEXT("from"), In->Expression->GetName());
			O->SetStringField(TEXT("from_output"), OutputName(In->Expression, In->OutputIndex));
			Outputs.Add(MakeShared<FJsonValueObject>(O));
		}
		Root->SetArrayField(TEXT("outputs"), Outputs);
	}
	else if (UMaterialFunction* F = Cast<UMaterialFunction>(MaterialOrFunction))
	{
		Root->SetStringField(TEXT("description"), F->Description);
	}

	TArray<TSharedPtr<FJsonValue>> Nodes;
	for (UMaterialExpression* Expr : Expressions(MaterialOrFunction))
	{
		if (Expr && !Expr->IsA<UMaterialExpressionComment>())
		{
			Nodes.Add(MakeShared<FJsonValueObject>(NodeJson(Expr, false)));
		}
	}
	Root->SetArrayField(TEXT("nodes"), Nodes);

	TArray<TSharedPtr<FJsonValue>> CommentList;
	for (UMaterialExpressionComment* C : Comments(MaterialOrFunction))
	{
		if (!C)
		{
			continue;
		}
		TSharedRef<FJsonObject> O = MakeShared<FJsonObject>();
		O->SetStringField(TEXT("name"), C->GetName());
		O->SetStringField(TEXT("text"), C->Text);
		O->SetNumberField(TEXT("x"), C->MaterialExpressionEditorX);
		O->SetNumberField(TEXT("y"), C->MaterialExpressionEditorY);
		O->SetNumberField(TEXT("w"), C->SizeX);
		O->SetNumberField(TEXT("h"), C->SizeY);
		TArray<TSharedPtr<FJsonValue>> Inside;
		for (UMaterialExpression* Expr : Expressions(MaterialOrFunction))
		{
			if (Expr && !Expr->IsA<UMaterialExpressionComment>()
				&& Expr->MaterialExpressionEditorX >= C->MaterialExpressionEditorX && Expr->MaterialExpressionEditorX <= C->MaterialExpressionEditorX + C->SizeX
				&& Expr->MaterialExpressionEditorY >= C->MaterialExpressionEditorY && Expr->MaterialExpressionEditorY <= C->MaterialExpressionEditorY + C->SizeY)
			{
				Inside.Add(MakeShared<FJsonValueString>(Expr->GetName()));
			}
		}
		O->SetArrayField(TEXT("nodes"), Inside);
		CommentList.Add(MakeShared<FJsonValueObject>(O));
	}
	Root->SetArrayField(TEXT("comments"), CommentList);
	return ToJson(Root);
}

FString UHoudiniAgentMaterialLibrary::DescribeNode(UObject* MaterialOrFunction, const FString& Name)
{
	UMaterialExpression* Node = FindNode(MaterialOrFunction, Name);
	return Node ? ToJson(NodeJson(Node, true)) : FString();
}

UMaterialExpression* UHoudiniAgentMaterialLibrary::FindNode(UObject* MaterialOrFunction, const FString& Name)
{
	if (!CheckOwner(MaterialOrFunction))
	{
		return nullptr;
	}
	for (UMaterialExpression* Expr : Expressions(MaterialOrFunction))
	{
		if (Expr && Expr->GetName() == Name)
		{
			return Expr;
		}
	}
	for (UMaterialExpressionComment* C : Comments(MaterialOrFunction))
	{
		if (C && C->GetName() == Name)
		{
			return C;
		}
	}
	GLastError = FString::Printf(TEXT("no node %s in %s"), *Name, *MaterialOrFunction->GetName());
	return nullptr;
}

bool UHoudiniAgentMaterialLibrary::SetNodeProperty(UMaterialExpression* Node, const FString& PropertyName, const FString& Value)
{
	if (!Node)
	{
		GLastError = TEXT("no node");
		return false;
	}
	FProperty* Prop = Node->GetClass()->FindPropertyByName(FName(*PropertyName));
	if (!Prop || !IsNodeProperty(Prop))
	{
		TArray<FString> Names;
		for (TFieldIterator<FProperty> It(Node->GetClass()); It; ++It)
		{
			if (IsNodeProperty(*It))
			{
				Names.Add(It->GetName());
			}
		}
		GLastError = FString::Printf(TEXT("%s has no editable property %s (has: %s)"), *Node->GetName(), *PropertyName, *FString::Join(Names, TEXT(", ")));
		return false;
	}
	if (UMaterialExpressionMaterialFunctionCall* Call = Cast<UMaterialExpressionMaterialFunctionCall>(Node))
	{
		if (Prop->GetFName() == GET_MEMBER_NAME_CHECKED(UMaterialExpressionMaterialFunctionCall, MaterialFunction))
		{
			UMaterialFunctionInterface* Function = LoadObject<UMaterialFunctionInterface>(nullptr, *Value);
			if (!Function || !Call->SetMaterialFunction(Function))
			{
				GLastError = FString::Printf(TEXT("cannot use %s as the material function"), *Value);
				return false;
			}
			Node->MarkPackageDirty();
			return true;
		}
	}
	Node->Modify();
	Node->PreEditChange(Prop);
	void* ValuePtr = Prop->ContainerPtrToValuePtr<void>(Node);
	if (!Prop->ImportText_Direct(*Value, ValuePtr, Node, PPF_None))
	{
		GLastError = FString::Printf(TEXT("'%s' is not a valid %s for %s (current: %s)"), *Value, *Prop->GetCPPType(), *PropertyName, *PropertyText(Prop, Node));
		FPropertyChangedEvent Unchanged(Prop);
		Node->PostEditChangeProperty(Unchanged);
		return false;
	}
	FPropertyChangedEvent Changed(Prop, EPropertyChangeType::ValueSet);
	Node->PostEditChangeProperty(Changed);
	Node->MarkPackageDirty();
	return true;
}

TArray<FString> UHoudiniAgentMaterialLibrary::GetCompileErrors(UMaterialInterface* Material)
{
	TArray<FString> Result;
	if (!Material)
	{
		GLastError = TEXT("no material");
		return Result;
	}
#if ENGINE_MINOR_VERSION >= 6
	FMaterialResource* Resource = Material->GetMaterialResource(GMaxRHIShaderPlatform);
#else
	FMaterialResource* Resource = Material->GetMaterialResource(GMaxRHIFeatureLevel);   // 5.5: by feature level only
#endif
	if (!Resource)
	{
		GLastError = TEXT("material has no resource for the editor's shader platform (not compiled yet: recompile it)");
		return Result;
	}
	Resource->FinishCompilation();
	const TArray<FString>& Errors = Resource->GetCompileErrors();
	const TArray<UMaterialExpression*>& Nodes = Resource->GetErrorExpressions();
	for (int32 i = 0; i < Errors.Num(); ++i)
	{
		UMaterialExpression* Node = Nodes.IsValidIndex(i) ? Nodes[i] : nullptr;
		Result.Add(Node ? FString::Printf(TEXT("%s [node: %s]"), *Errors[i], *Node->GetName()) : Errors[i]);
	}
	return Result;
}

bool UHoudiniAgentMaterialLibrary::DisconnectInput(UMaterialExpression* Node, const FString& InputName)
{
	if (!Node)
	{
		GLastError = TEXT("no node");
		return false;
	}
	TArray<FString> Names;
	for (FExpressionInputIterator It{ Node }; It; ++It)
	{
		const FString Name = Node->GetInputName(It.Index).ToString();
		if (InputName.IsEmpty() ? It.Index == 0 : Name.Equals(InputName, ESearchCase::IgnoreCase))
		{
			Node->Modify();
			It.Input->Expression = nullptr;
			Node->MarkPackageDirty();
			return true;
		}
		Names.Add(Name.IsEmpty() ? TEXT("\"\"") : Name);
	}
	GLastError = FString::Printf(TEXT("%s has no input %s (inputs: %s)"), *Node->GetName(), *InputName, *FString::Join(Names, TEXT(", ")));
	return false;
}

bool UHoudiniAgentMaterialLibrary::DisconnectProperty(UMaterial* Material, EMaterialProperty Property)
{
	FExpressionInput* In = Material ? Material->GetExpressionInputForProperty(Property) : nullptr;
	if (!In)
	{
		GLastError = TEXT("no material, or the material has no such output");
		return false;
	}
	Material->Modify();
	In->Expression = nullptr;
	Material->MarkPackageDirty();
	return true;
}

bool UHoudiniAgentMaterialLibrary::SetNodePosition(UMaterialExpression* Node, int32 X, int32 Y)
{
	if (!Node)
	{
		GLastError = TEXT("no node");
		return false;
	}
	Node->Modify();
	Node->MaterialExpressionEditorX = X;
	Node->MaterialExpressionEditorY = Y;
	Node->MarkPackageDirty();
	return true;
}

UMaterialExpression* UHoudiniAgentMaterialLibrary::AddComment(UObject* MaterialOrFunction, const FString& Text, int32 X, int32 Y, int32 W, int32 H)
{
	if (!CheckOwner(MaterialOrFunction))
	{
		return nullptr;
	}
	MaterialOrFunction->Modify();
	UMaterialExpressionComment* C = NewNode<UMaterialExpressionComment>(MaterialOrFunction, X, Y);
	C->Text = Text;
	C->SizeX = FMath::Max(W, 64);
	C->SizeY = FMath::Max(H, 64);
	MaterialOrFunction->MarkPackageDirty();
	return C;
}

UMaterialExpression* UHoudiniAgentMaterialLibrary::CollapseToFunction(UObject* Owner, const TArray<FString>& NodeNames, const FString& FunctionPath)
{
	if (!CheckOwner(Owner))
	{
		return nullptr;
	}
	TArray<UMaterialExpression*> Group;
	for (const FString& Name : NodeNames)
	{
		UMaterialExpression* Node = FindNode(Owner, Name);
		if (!Node)
		{
			return nullptr;
		}
		if (Node->IsA<UMaterialExpressionComment>() || Node->IsA<UMaterialExpressionFunctionInput>() || Node->IsA<UMaterialExpressionFunctionOutput>())
		{
			GLastError = FString::Printf(TEXT("%s cannot be moved into a function (comments and function inputs / outputs stay)"), *Name);
			return nullptr;
		}
		Group.AddUnique(Node);
	}
	if (Group.IsEmpty())
	{
		GLastError = TEXT("no nodes given");
		return nullptr;
	}
	if (!FPackageName::IsValidLongPackageName(FunctionPath) || FindPackage(nullptr, *FunctionPath)
		|| FPackageName::DoesPackageExist(FunctionPath))
	{
		GLastError = FString::Printf(TEXT("%s is not a valid new asset path (like /Game/Materials/Functions/MF_Snow) or already exists"), *FunctionPath);
		return nullptr;
	}

	// links out of the group (other nodes, material outputs): they become the function's outputs
	TArray<TPair<FExpressionInput*, TPair<UMaterialExpression*, int32>>> Consumers;
	for (UMaterialExpression* Expr : Expressions(Owner))
	{
		if (Expr && !Group.Contains(Expr))
		{
			for (FExpressionInputIterator It{ Expr }; It; ++It)
			{
				if (It.Input->Expression && Group.Contains(It.Input->Expression))
				{
					Consumers.Emplace(It.Input, TPair<UMaterialExpression*, int32>(It.Input->Expression, It.Input->OutputIndex));
				}
			}
		}
	}
	if (UMaterial* M = Cast<UMaterial>(Owner))
	{
		for (int32 P = 0; P < MP_MAX; ++P)
		{
			FExpressionInput* In = M->GetExpressionInputForProperty(static_cast<EMaterialProperty>(P));
			if (In && In->Expression && Group.Contains(In->Expression))
			{
				Consumers.Emplace(In, TPair<UMaterialExpression*, int32>(In->Expression, In->OutputIndex));
			}
		}
	}
	if (Consumers.IsEmpty())
	{
		GLastError = TEXT("nothing outside uses these nodes: a function needs at least one output");
		return nullptr;
	}

	// the new function asset
	UPackage* Package = CreatePackage(*FunctionPath);
	UMaterialFunction* Function = NewObject<UMaterialFunction>(Package, *FPackageName::GetLongPackageAssetName(FunctionPath),
															   RF_Public | RF_Standalone | RF_Transactional);
	FAssetRegistryModule::AssetCreated(Function);

	int32 MinX = MAX_int32, MinY = MAX_int32, MaxX = MIN_int32;
	for (UMaterialExpression* Node : Group)
	{
		MinX = FMath::Min(MinX, Node->MaterialExpressionEditorX);
		MinY = FMath::Min(MinY, Node->MaterialExpressionEditorY);
		MaxX = FMath::Max(MaxX, Node->MaterialExpressionEditorX);
	}

	// copy the group in, keeping the layout
	TMap<UMaterialExpression*, UMaterialExpression*> Copies;
	for (UMaterialExpression* Node : Group)
	{
		UMaterialExpression* Copy = DuplicateObject(Node, Function);
		Copy->Material = nullptr;
		Copy->Function = Function;
		Copy->MaterialExpressionEditorX = Node->MaterialExpressionEditorX - MinX;
		Copy->MaterialExpressionEditorY = Node->MaterialExpressionEditorY - MinY;
		Function->GetExpressionCollection().AddExpression(Copy);
		Copy->UpdateMaterialExpressionGuid(true, true);
		Copies.Add(Node, Copy);
	}

	// links into the group → function inputs (one per source pin)
	TSet<FName> UsedNames;
	TArray<TPair<TPair<UMaterialExpression*, int32>, UMaterialExpressionFunctionInput*>> InPins;
	for (const TPair<UMaterialExpression*, UMaterialExpression*>& Pair : Copies)
	{
		for (FExpressionInputIterator It{ Pair.Value }; It; ++It)
		{
			UMaterialExpression* Source = It.Input->Expression;
			if (!Source)
			{
				continue;
			}
			if (UMaterialExpression** Inner = Copies.Find(Source))
			{
				It.Input->Connect(It.Input->OutputIndex, *Inner);
				continue;
			}
			const TPair<UMaterialExpression*, int32> Key(Source, It.Input->OutputIndex);
			UMaterialExpressionFunctionInput* Pin = nullptr;
			for (const auto& Existing : InPins)
			{
				if (Existing.Key == Key)
				{
					Pin = Existing.Value;
				}
			}
			if (!Pin)
			{
				Pin = NewNode<UMaterialExpressionFunctionInput>(Function, -400, InPins.Num() * 150);
				Pin->InputName = UniquePinName(PinBaseName(Source, Key.Value), UsedNames);
				Pin->InputType = InputTypeFor(GuessType(Source, Key.Value));
				Pin->SortPriority = InPins.Num();
				Pin->ConditionallyGenerateId(true);
				InPins.Emplace(Key, Pin);
			}
			It.Input->Connect(0, Pin);
		}
	}

	TSet<FName> UsedOut;
	TArray<TPair<TPair<UMaterialExpression*, int32>, UMaterialExpressionFunctionOutput*>> OutPins;
	for (const auto& Consumer : Consumers)
	{
		bool bFound = false;
		for (const auto& Existing : OutPins)
		{
			bFound |= Existing.Key == Consumer.Value;
		}
		if (!bFound)
		{
			UMaterialExpressionFunctionOutput* Pin = NewNode<UMaterialExpressionFunctionOutput>(Function, MaxX - MinX + 400, OutPins.Num() * 150);
			Pin->OutputName = UniquePinName(PinBaseName(Consumer.Value.Key, Consumer.Value.Value), UsedOut);
			Pin->SortPriority = OutPins.Num();
			Pin->A.Connect(Consumer.Value.Value, Copies[Consumer.Value.Key]);
			Pin->ConditionallyGenerateId(true);
			OutPins.Emplace(Consumer.Value, Pin);
		}
	}
	Function->MarkPackageDirty();

	// call the function where the group was
	Owner->Modify();
	UMaterialExpressionMaterialFunctionCall* Call = NewNode<UMaterialExpressionMaterialFunctionCall>(Owner, MinX, MinY);
	Call->SetMaterialFunction(Function);
	for (FFunctionExpressionInput& In : Call->FunctionInputs)
	{
		for (const auto& Pin : InPins)
		{
			if (Pin.Value->InputName == In.ExpressionInput->InputName)
			{
				In.Input.Connect(Pin.Key.Value, Pin.Key.Key);
			}
		}
	}
	for (const auto& Consumer : Consumers)
	{
		for (int32 i = 0; i < Call->FunctionOutputs.Num(); ++i)
		{
			for (const auto& Pin : OutPins)
			{
				if (Pin.Key == Consumer.Value && Call->FunctionOutputs[i].ExpressionOutput->OutputName == Pin.Value->OutputName)
				{
					Consumer.Key->Connect(i, Call);
				}
			}
		}
	}
	for (UMaterialExpression* Node : Group)
	{
		RemoveNode(Owner, Node);
	}
	Owner->MarkPackageDirty();
	return Call;
}

UObject* UHoudiniAgentMaterialLibrary::Snapshot(UObject* MaterialOrFunction)
{
	if (!CheckOwner(MaterialOrFunction))
	{
		return nullptr;
	}
	UObject* Copy = StaticDuplicateObject(MaterialOrFunction, GetTransientPackage(), NAME_None, ~RF_Standalone, MaterialOrFunction->GetClass());
	return Copy;
}

UObject* UHoudiniAgentMaterialLibrary::Restore(UObject* MaterialOrFunction, UObject* SnapshotObject)
{
	if (!CheckOwner(MaterialOrFunction) || !SnapshotObject || SnapshotObject->GetClass() != MaterialOrFunction->GetClass())
	{
		GLastError = TEXT("pass the material / function and a Snapshot of it");
		return nullptr;
	}
	// what the material editor does when it applies its working copy back onto the asset
	UObject* Outer = MaterialOrFunction->GetOuter();
	const FName Name = MaterialOrFunction->GetFName();
	ResetLoaders(MaterialOrFunction->GetPackage());
	UObject* Restored = StaticDuplicateObject(SnapshotObject, Outer, Name, RF_AllFlags, MaterialOrFunction->GetClass());
	Restored->ClearFlags(RF_Transient);
	Restored->SetFlags(RF_Public | RF_Standalone | RF_Transactional);
	Restored->MarkPackageDirty();
	return Restored;
}
