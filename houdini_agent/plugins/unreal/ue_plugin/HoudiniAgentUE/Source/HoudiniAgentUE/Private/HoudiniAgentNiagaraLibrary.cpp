#include "HoudiniAgentNiagaraLibrary.h"

#include "HoudiniAgentError.h"
#include "NiagaraCommon.h"
#include "NiagaraComponent.h"
#include "NiagaraDataInterface.h"
#include "NiagaraEditorUtilities.h"
#include "NiagaraEmitter.h"
#include "NiagaraEmitterHandle.h"
#include "NiagaraGraph.h"
#include "NiagaraNodeFunctionCall.h"
#include "NiagaraNodeOutput.h"
#include "NiagaraParameterStore.h"
#include "NiagaraRendererProperties.h"
#include "NiagaraScript.h"
#include "NiagaraScriptSource.h"
#include "NiagaraShared.h"
#include "NiagaraSystem.h"
#include "NiagaraTypes.h"
#include "NiagaraVariant.h"
#include "ScopedTransaction.h"
#include "Runtime/Launch/Resources/Version.h"
#if ENGINE_MINOR_VERSION >= 6
#include "Misc/StringOutputDevice.h"      // 5.5: in Containers/UnrealString.h
#endif
#include "ViewModels/NiagaraEmitterHandleViewModel.h"
#include "ViewModels/NiagaraSystemViewModel.h"
#include "Misc/SecureHash.h"
#include "ViewModels/Stack/NiagaraParameterHandle.h"
#include "ViewModels/Stack/NiagaraStackEntry.h"
#include "ViewModels/Stack/NiagaraStackErrorItem.h"
#include "ViewModels/Stack/NiagaraStackFunctionInput.h"
#include "ViewModels/Stack/NiagaraStackGraphUtilities.h"
#include "ViewModels/Stack/NiagaraStackModuleItem.h"
#include "ViewModels/Stack/NiagaraStackViewModel.h"

#define LOCTEXT_NAMESPACE "HoudiniAgentNiagara"

using HoudiniAgent::GLastError;

namespace
{
	FName UserName(FName Name)
	{
		const FString S = Name.ToString();
		return S.StartsWith(TEXT("User.")) ? Name : FName(*(TEXT("User.") + S));
	}

	FString ShortName(const FNiagaraVariable& Var)
	{
		FString S = Var.GetName().ToString();
		S.RemoveFromStart(TEXT("User."));
		return S;
	}

	bool FindUserVariable(const FNiagaraParameterStore& Store, FName Name, FNiagaraVariable& Out)
	{
		const FName Full = UserName(Name);
		TArray<FNiagaraVariable> Vars;
		Store.GetParameters(Vars);
		for (const FNiagaraVariable& Var : Vars)
		{
			if (Var.GetName() == Full)
			{
				Out = Var;
				return true;
			}
		}
		TArray<FString> Names;
		for (const FNiagaraVariable& Var : Vars)
		{
			Names.Add(ShortName(Var));
		}
		GLastError = FString::Printf(TEXT("no user parameter %s (has: %s)"), *Name.ToString(), *FString::Join(Names, TEXT(", ")));
		return false;
	}

	/** Text → parameter bytes (or object). */
	bool ParseValue(const FNiagaraTypeDefinition& Type, const FString& Text, TArray<uint8>& OutBytes, UObject*& OutObject)
	{
		OutObject = nullptr;
		if (Type.IsDataInterface())
		{
			GLastError = TEXT("data interface parameters (arrays, meshes, textures ...) are not edited here");
			return false;
		}
		if (Type.IsUObject())
		{
			if (!Text.IsEmpty() && Text != TEXT("None"))
			{
				OutObject = LoadObject<UObject>(nullptr, *Text);
				if (!OutObject || (Type.GetClass() && !OutObject->IsA(Type.GetClass())))
				{
					GLastError = FString::Printf(TEXT("cannot load %s as %s"), *Text, Type.GetClass() ? *Type.GetClass()->GetName() : TEXT("object"));
					return false;
				}
			}
			return true;
		}
		const FString T = Text.TrimStartAndEnd();
		OutBytes.SetNumZeroed(Type.GetSize());
		if (Type == FNiagaraTypeDefinition::GetFloatDef())
		{
			if (!T.IsNumeric())
			{
				GLastError = FString::Printf(TEXT("'%s' is not a number"), *Text);
				return false;
			}
			*reinterpret_cast<float*>(OutBytes.GetData()) = FCString::Atof(*T);
			return true;
		}
		if (Type == FNiagaraTypeDefinition::GetBoolDef())
		{
			FNiagaraBool Value;
			Value.SetValue(T.ToBool());
			FMemory::Memcpy(OutBytes.GetData(), &Value, sizeof(Value));
			return true;
		}
		if (Type.IsEnum() || Type == FNiagaraTypeDefinition::GetIntDef())
		{
			int64 Value = INDEX_NONE;
			if (const UEnum* Enum = Type.GetEnum())
			{
				Value = Enum->GetValueByNameString(T);
				if (Value == INDEX_NONE)
				{
					for (int32 i = 0; i < Enum->NumEnums(); ++i)
					{
						if (Enum->GetDisplayNameTextByIndex(i).ToString().Equals(T, ESearchCase::IgnoreCase)
							|| Enum->GetNameStringByIndex(i).Equals(T, ESearchCase::IgnoreCase))
						{
							Value = Enum->GetValueByIndex(i);
							break;
						}
					}
				}
			}
			if (Value == INDEX_NONE)
			{
				if (!T.IsNumeric())
				{
					GLastError = FString::Printf(TEXT("'%s' is not a number / enum entry"), *Text);
					return false;
				}
				Value = FCString::Atoi64(*T);
			}
			*reinterpret_cast<int32*>(OutBytes.GetData()) = static_cast<int32>(Value);
			return true;
		}
		UScriptStruct* Struct = Type.GetScriptStruct();
		if (!Struct)
		{
			GLastError = FString::Printf(TEXT("unsupported parameter type %s"), *Type.GetName());
			return false;
		}
		Struct->InitializeStruct(OutBytes.GetData());
		if (!Struct->ImportText(*T, OutBytes.GetData(), nullptr, PPF_None, GLog, Struct->GetName()))
		{
			GLastError = FString::Printf(TEXT("'%s' is not a valid %s, e.g. (X=1,Y=2,Z=3)"), *Text, *Type.GetName());
			return false;
		}
		return true;
	}

	FString FormatValue(const FNiagaraTypeDefinition& Type, const uint8* Data, const UObject* Object)
	{
		if (Type.IsDataInterface())
		{
			return Object ? Object->GetClass()->GetName() : TEXT("None");
		}
		if (Type.IsUObject())
		{
			return Object ? Object->GetPathName() : TEXT("None");
		}
		if (!Data)
		{
			return TEXT("?");
		}
		if (Type == FNiagaraTypeDefinition::GetFloatDef())
		{
			return FString::SanitizeFloat(*reinterpret_cast<const float*>(Data));
		}
		if (Type == FNiagaraTypeDefinition::GetBoolDef())
		{
			return reinterpret_cast<const FNiagaraBool*>(Data)->GetValue() ? TEXT("true") : TEXT("false");
		}
		if (Type.IsEnum() || Type == FNiagaraTypeDefinition::GetIntDef())
		{
			const int32 Value = *reinterpret_cast<const int32*>(Data);
			const UEnum* Enum = Type.GetEnum();
			return Enum ? Enum->GetNameStringByValue(Value) : FString::FromInt(Value);
		}
		FString Text;
		if (UScriptStruct* Struct = Type.GetScriptStruct())
		{
			Struct->ExportText(Text, Data, nullptr, nullptr, PPF_None, nullptr);
		}
		return Text;
	}

	FString StoreValue(const FNiagaraParameterStore& Store, const FNiagaraVariable& Var)
	{
		const FNiagaraTypeDefinition& Type = Var.GetType();
		if (Type.IsDataInterface())
		{
			return FormatValue(Type, nullptr, Store.GetDataInterface(Var));
		}
		if (Type.IsUObject())
		{
			return FormatValue(Type, nullptr, Store.GetUObject(Var));
		}
		return FormatValue(Type, Store.GetParameterData(Var), nullptr);
	}

	bool TypeFromName(const FString& InType, FNiagaraTypeDefinition& Out)
	{
		const FString T = InType.TrimStartAndEnd().ToLower();
		if (T.StartsWith(TEXT("enum:")))
		{
			UEnum* Enum = LoadObject<UEnum>(nullptr, *InType.TrimStartAndEnd().Mid(5));
			if (!Enum)
			{
				GLastError = FString::Printf(TEXT("cannot load enum %s"), *InType.Mid(5));
				return false;
			}
			Out = FNiagaraTypeDefinition(Enum);
			return true;
		}
		static const TMap<FString, const FNiagaraTypeDefinition* (*)()> Types = {
			{TEXT("float"), [] { return &FNiagaraTypeDefinition::GetFloatDef(); }},
			{TEXT("int"), [] { return &FNiagaraTypeDefinition::GetIntDef(); }},
			{TEXT("int32"), [] { return &FNiagaraTypeDefinition::GetIntDef(); }},
			{TEXT("bool"), [] { return &FNiagaraTypeDefinition::GetBoolDef(); }},
			{TEXT("vector2"), [] { return &FNiagaraTypeDefinition::GetVec2Def(); }},
			{TEXT("vector"), [] { return &FNiagaraTypeDefinition::GetVec3Def(); }},
			{TEXT("vector3"), [] { return &FNiagaraTypeDefinition::GetVec3Def(); }},
			{TEXT("vector4"), [] { return &FNiagaraTypeDefinition::GetVec4Def(); }},
			{TEXT("color"), [] { return &FNiagaraTypeDefinition::GetColorDef(); }},
			{TEXT("position"), [] { return &FNiagaraTypeDefinition::GetPositionDef(); }},
			{TEXT("quat"), [] { return &FNiagaraTypeDefinition::GetQuatDef(); }},
			{TEXT("object"), [] { return &FNiagaraTypeDefinition::GetUObjectDef(); }}};
		if (auto const* Getter = Types.Find(T))
		{
			Out = *(*Getter)();
			return true;
		}
		GLastError = FString::Printf(TEXT("unknown parameter type '%s'"), *InType);
		return false;
	}

	bool WriteToStore(FNiagaraParameterStore& Store, const FNiagaraVariable& Var, const FString& Value)
	{
		TArray<uint8> Bytes;
		UObject* Object = nullptr;
		if (!ParseValue(Var.GetType(), Value, Bytes, Object))
		{
			return false;
		}
		if (Var.GetType().IsUObject())
		{
			Store.SetUObject(Object, Var);
		}
		else
		{
			Store.SetParameterData(Bytes.GetData(), Var);
		}
		return true;
	}

	void Refresh(UNiagaraSystem* System)
	{
		System->MarkPackageDirty();
		FNiagaraSystemUpdateContext Update(System, true);
	}
}

TArray<FString> UHoudiniAgentNiagaraLibrary::GetUserParameters(UNiagaraSystem* System)
{
	GLastError.Reset();
	TArray<FString> Out;
	if (!System)
	{
		GLastError = TEXT("no Niagara system given");
		return Out;
	}
	const FNiagaraParameterStore& Store = System->GetExposedParameters();
	TArray<FNiagaraVariable> Vars;
	Store.GetParameters(Vars);
	for (const FNiagaraVariable& Var : Vars)
	{
		Out.Add(FString::Printf(TEXT("%s: %s = %s"), *ShortName(Var), *Var.GetType().GetName(), *StoreValue(Store, Var)));
	}
	return Out;
}

bool UHoudiniAgentNiagaraLibrary::SetUserParameterDefault(UNiagaraSystem* System, FName Name, const FString& Value)
{
	GLastError.Reset();
	FNiagaraVariable Var;
	if (!System || !FindUserVariable(System->GetExposedParameters(), Name, Var))
	{
		if (!System)
		{
			GLastError = TEXT("no Niagara system given");
		}
		return false;
	}
	FScopedTransaction Transaction(LOCTEXT("SetDefault", "Houdini Agent: Set Niagara User Parameter"));
	System->Modify();
	if (!WriteToStore(System->GetExposedParameters(), Var, Value))
	{
		return false;
	}
	Refresh(System);
	return true;
}

bool UHoudiniAgentNiagaraLibrary::AddUserParameter(UNiagaraSystem* System, FName Name, const FString& Type, const FString& Value)
{
	GLastError.Reset();
	if (!System || Name.IsNone())
	{
		GLastError = TEXT("need a Niagara system and a parameter name");
		return false;
	}
	FNiagaraTypeDefinition TypeDef;
	if (!TypeFromName(Type, TypeDef))
	{
		return false;
	}
	FNiagaraUserRedirectionParameterStore& Store = System->GetExposedParameters();
	FNiagaraVariable Existing;
	if (FindUserVariable(Store, Name, Existing))
	{
		GLastError = FString::Printf(TEXT("the system already has a user parameter %s"), *Name.ToString());
		return false;
	}
	GLastError.Reset();
	FScopedTransaction Transaction(LOCTEXT("Add", "Houdini Agent: Add Niagara User Parameter"));
	System->Modify();
	const FNiagaraVariable Var(TypeDef, UserName(Name));
	Store.AddParameter(Var, true);
	if (!Value.IsEmpty() && !WriteToStore(Store, Var, Value))
	{
		return false;
	}
	Refresh(System);
	return true;
}

bool UHoudiniAgentNiagaraLibrary::RemoveUserParameter(UNiagaraSystem* System, FName Name)
{
	GLastError.Reset();
	FNiagaraVariable Var;
	if (!System || !FindUserVariable(System->GetExposedParameters(), Name, Var))
	{
		if (!System)
		{
			GLastError = TEXT("no Niagara system given");
		}
		return false;
	}
	FScopedTransaction Transaction(LOCTEXT("Remove", "Houdini Agent: Remove Niagara User Parameter"));
	System->Modify();
	System->GetExposedParameters().RemoveParameter(Var);
	Refresh(System);
	return true;
}

bool UHoudiniAgentNiagaraLibrary::SetComponentParameter(UNiagaraComponent* Component, FName Name, const FString& Value)
{
	GLastError.Reset();
	UNiagaraSystem* System = Component ? Component->GetAsset() : nullptr;
	FNiagaraVariable Var;
	if (!System || !FindUserVariable(System->GetExposedParameters(), Name, Var))
	{
		if (!System)
		{
			GLastError = TEXT("need a Niagara component with a system");
		}
		return false;
	}
	TArray<uint8> Bytes;
	UObject* Object = nullptr;
	if (!ParseValue(Var.GetType(), Value, Bytes, Object))
	{
		return false;
	}
	FScopedTransaction Transaction(LOCTEXT("Override", "Houdini Agent: Override Niagara Parameter"));
	Component->Modify();
	if (Var.GetType().IsUObject())
	{
		Component->SetParameterOverride(Var, FNiagaraVariant(Object));
	}
	else
	{
		Component->SetParameterOverride(Var, FNiagaraVariant(Bytes.GetData(), Bytes.Num()));
	}
	return true;
}

FString UHoudiniAgentNiagaraLibrary::GetComponentParameter(UNiagaraComponent* Component, FName Name)
{
	GLastError.Reset();
	UNiagaraSystem* System = Component ? Component->GetAsset() : nullptr;
	FNiagaraVariable Var;
	if (!System || !FindUserVariable(System->GetExposedParameters(), Name, Var))
	{
		if (!System)
		{
			GLastError = TEXT("need a Niagara component with a system");
		}
		return FString();
	}
	const FNiagaraVariant Current = Component->GetCurrentParameterValue(Var);
	const FNiagaraTypeDefinition& Type = Var.GetType();
	if (Type.IsDataInterface())
	{
		return FormatValue(Type, nullptr, Current.GetDataInterface());
	}
	if (Type.IsUObject())
	{
		return FormatValue(Type, nullptr, Current.GetUObject());
	}
	return FormatValue(Type, Current.GetBytes(), nullptr);
}

// ---------------------------------------------------------------------------------------------------------------
// Emitters, modules, renderers. Stack edits go through the Niagara editor's own stack view model (what the system
// editor's panels use), built headless for the call.

namespace
{
	/**
	 * bDataOnly: the light view model used for edits. The stack only computes its issues (module dependencies, validation
	 * rules...) in a full view model, as the Niagara editor builds one; that one also sets up a preview component and a
	 * sequencer, so it is only used to read and fix issues.
	 */
	TSharedRef<FNiagaraSystemViewModel> MakeViewModel(UNiagaraSystem& System, bool bDataOnly = true)
	{
		TSharedRef<FNiagaraSystemViewModel> ViewModel = MakeShared<FNiagaraSystemViewModel>();
		FNiagaraSystemViewModelOptions Options;
		Options.bCanModifyEmittersFromTimeline = false;
		Options.bCanSimulate = false;
		Options.bCanAutoCompile = false;
		Options.bIsForDataProcessingOnly = bDataOnly;
#if ENGINE_MAJOR_VERSION > 5 || ENGINE_MINOR_VERSION >= 7
		// A full view model would switch the system to compile-for-edit and recompile it on teardown, when its own
		// weak handle is already gone (ensure in FNiagaraSystemScriptViewModel::OnSystemVMCompiled); issues don't need it.
		Options.bCompileForEdit = false;
#endif
		// Without a message key the stack subscribes to the message manager with an empty key and asserts (5.7).
		const FGuid AssetGuid = System.GetAssetGuid();
		Options.MessageLogGuid = AssetGuid.IsValid() ? AssetGuid : FGuid::NewGuid();
		ViewModel->Initialize(System, Options);
		return ViewModel;
	}

	FString EmitterNames(const UNiagaraSystem& System)
	{
		TArray<FString> Names;
		for (const FNiagaraEmitterHandle& Handle : System.GetEmitterHandles())
		{
			Names.Add(Handle.GetName().ToString());
		}
		return Names.Num() ? FString::Join(Names, TEXT(", ")) : TEXT("none");
	}

	FNiagaraEmitterHandle* FindEmitter(UNiagaraSystem* System, FName Name)
	{
		if (!System)
		{
			GLastError = TEXT("no Niagara system given");
			return nullptr;
		}
		for (FNiagaraEmitterHandle& Handle : System->GetEmitterHandles())
		{
			if (Handle.GetName() == Name)
			{
				return &Handle;
			}
		}
		GLastError = FString::Printf(TEXT("the system has no emitter %s (emitters: %s)"), *Name.ToString(), *EmitterNames(*System));
		return nullptr;
	}

	/** Emitter data with a graph (not a lightweight / stateless emitter). */
	FVersionedNiagaraEmitterData* EmitterDataOrError(UNiagaraSystem* System, FName Name, FNiagaraEmitterHandle** OutHandle = nullptr)
	{
		FNiagaraEmitterHandle* Handle = FindEmitter(System, Name);
		if (!Handle)
		{
			return nullptr;
		}
		FVersionedNiagaraEmitterData* Data = Handle->GetEmitterData();
		if (!Data)
		{
			GLastError = FString::Printf(TEXT("emitter %s has no editable stack (lightweight emitter?)"), *Name.ToString());
			return nullptr;
		}
		if (OutHandle)
		{
			*OutHandle = Handle;
		}
		return Data;
	}

	/** The stack view model of an emitter, or the system stack for Emitter = None. */
	UNiagaraStackViewModel* StackOrError(FNiagaraSystemViewModel& ViewModel, FName Emitter)
	{
		if (Emitter.IsNone())
		{
			return ViewModel.GetSystemStackViewModel();
		}
		for (const TSharedRef<FNiagaraEmitterHandleViewModel>& Handle : ViewModel.GetEmitterHandleViewModels())
		{
			if (Handle->GetName() == Emitter)
			{
				return Handle->GetEmitterStackViewModel();
			}
		}
		GLastError = FString::Printf(TEXT("the system has no emitter %s (emitters: %s)"), *Emitter.ToString(), *EmitterNames(ViewModel.GetSystem()));
		return nullptr;
	}

	void CollectModules(UNiagaraStackEntry* Entry, TArray<UNiagaraStackModuleItem*>& Out)
	{
		TArray<UNiagaraStackEntry*> Children;
		Entry->GetUnfilteredChildren(Children);
		for (UNiagaraStackEntry* Child : Children)
		{
			if (UNiagaraStackModuleItem* Module = Cast<UNiagaraStackModuleItem>(Child))
			{
				Out.Add(Module);
			}
			else if (Child)
			{
				CollectModules(Child, Out);
			}
		}
	}

	TArray<UNiagaraStackModuleItem*> Modules(UNiagaraStackViewModel* Stack, FName Emitter)
	{
		TArray<UNiagaraStackModuleItem*> Out;
		if (UNiagaraStackEntry* Root = Stack ? Stack->GetRootEntry() : nullptr)
		{
			CollectModules(Root, Out);
		}
		if (!Emitter.IsNone())      // an emitter stack can also show the system's items
		{
			Out.RemoveAll([](UNiagaraStackModuleItem* M) { return M->GetExecutionCategoryName() == UNiagaraStackEntry::FExecutionCategoryNames::System; });
		}
		return Out;
	}

	FString StageOf(const UNiagaraStackEntry* Entry)
	{
		return Entry->GetExecutionCategoryName().ToString() + Entry->GetExecutionSubcategoryName().ToString();
	}

	FString ModuleName(const UNiagaraStackModuleItem* Module)
	{
		return Module->GetModuleNode().GetFunctionName();
	}

	UNiagaraStackModuleItem* FindModule(UNiagaraStackViewModel* Stack, FName Emitter, const FString& Name)
	{
		if (!Stack)
		{
			return nullptr;
		}
		const TArray<UNiagaraStackModuleItem*> All = Modules(Stack, Emitter);
		for (UNiagaraStackModuleItem* Module : All)
		{
			if (ModuleName(Module) == Name)
			{
				return Module;
			}
		}
		for (UNiagaraStackModuleItem* Module : All)
		{
			if (ModuleName(Module).Equals(Name, ESearchCase::IgnoreCase) || Module->GetDisplayName().ToString().Equals(Name, ESearchCase::IgnoreCase))
			{
				return Module;
			}
		}
		TArray<FString> Names;
		for (UNiagaraStackModuleItem* Module : All)
		{
			Names.Add(ModuleName(Module));
		}
		GLastError = FString::Printf(TEXT("no module %s in %s (modules: %s)"), *Name, Emitter.IsNone() ? TEXT("the system stack") : *Emitter.ToString(),
			*FString::Join(Names, TEXT(", ")));
		return nullptr;
	}

	FString InputName(UNiagaraStackFunctionInput* Input)
	{
		return Input->GetInputParameterHandle().GetName().ToString();
	}

	UNiagaraStackFunctionInput* FindInput(UNiagaraStackModuleItem* Module, const FString& Name)
	{
		TArray<UNiagaraStackFunctionInput*> Inputs;
		Module->GetParameterInputs(Inputs);
		for (UNiagaraStackFunctionInput* Input : Inputs)
		{
			if (InputName(Input).Equals(Name, ESearchCase::IgnoreCase) || Input->GetDisplayName().ToString().Equals(Name, ESearchCase::IgnoreCase))
			{
				return Input;
			}
		}
		TArray<FString> Names;
		for (UNiagaraStackFunctionInput* Input : Inputs)
		{
			Names.Add(InputName(Input));
		}
		GLastError = FString::Printf(TEXT("module %s has no input %s (inputs: %s)"), *ModuleName(Module), *Name, *FString::Join(Names, TEXT(", ")));
		return nullptr;
	}

	FString InputValue(UNiagaraStackFunctionInput* Input)
	{
		const FNiagaraTypeDefinition& Type = Input->GetInputType();
		switch (Input->GetValueMode())
		{
		case UNiagaraStackFunctionInput::EValueMode::Local:
		{
			TSharedPtr<const FStructOnScope> Value = Input->GetLocalValueStruct();
			return Value.IsValid() ? FormatValue(Type, Value->GetStructMemory(), nullptr) : TEXT("?");
		}
		case UNiagaraStackFunctionInput::EValueMode::Linked:
#if ENGINE_MINOR_VERSION >= 6
			return TEXT("=") + Input->GetLinkedParameterValue().GetName().ToString();
#else
			return TEXT("=") + Input->GetLinkedValueHandle().GetParameterHandleString().ToString();
#endif
		case UNiagaraStackFunctionInput::EValueMode::Dynamic:
		{
			const UNiagaraNodeFunctionCall* Node = Input->GetDynamicInputNode();
			return TEXT("dynamic ") + (Node ? Node->GetFunctionName() : FString(TEXT("?")));
		}
		case UNiagaraStackFunctionInput::EValueMode::Data:
		{
			const UNiagaraDataInterface* Data = Input->GetDataValueObject();
			return Data ? Data->GetClass()->GetName() : TEXT("None");
		}
		case UNiagaraStackFunctionInput::EValueMode::ObjectAsset:
		{
			const UObject* Object = Input->GetObjectAssetValue();
			return Object ? Object->GetPathName() : TEXT("None");
		}
		default:
			return TEXT("(set in the editor)");
		}
	}

	bool StageUsage(const FString& Stage, ENiagaraScriptUsage& Out, bool& bSystem)
	{
		static const TMap<FString, ENiagaraScriptUsage> Usages = {
			{TEXT("systemspawn"), ENiagaraScriptUsage::SystemSpawnScript},
			{TEXT("systemupdate"), ENiagaraScriptUsage::SystemUpdateScript},
			{TEXT("emitterspawn"), ENiagaraScriptUsage::EmitterSpawnScript},
			{TEXT("emitterupdate"), ENiagaraScriptUsage::EmitterUpdateScript},
			{TEXT("particlespawn"), ENiagaraScriptUsage::ParticleSpawnScript},
			{TEXT("particleupdate"), ENiagaraScriptUsage::ParticleUpdateScript}};
		const ENiagaraScriptUsage* Found = Usages.Find(Stage.Replace(TEXT(" "), TEXT("")).ToLower());
		if (!Found)
		{
			GLastError = FString::Printf(TEXT("unknown stage '%s' (SystemSpawn, SystemUpdate, EmitterSpawn, EmitterUpdate, ParticleSpawn, ParticleUpdate)"), *Stage);
			return false;
		}
		Out = *Found;
		bSystem = Out == ENiagaraScriptUsage::SystemSpawnScript || Out == ENiagaraScriptUsage::SystemUpdateScript;
		return true;
	}

	UNiagaraRendererProperties* RendererOrError(UNiagaraSystem* System, FName Emitter, int32 Index)
	{
		FVersionedNiagaraEmitterData* Data = EmitterDataOrError(System, Emitter);
		if (!Data)
		{
			return nullptr;
		}
		const TArray<UNiagaraRendererProperties*>& Renderers = Data->GetRenderers();
		if (!Renderers.IsValidIndex(Index) || !Renderers[Index])
		{
			GLastError = FString::Printf(TEXT("emitter %s has no renderer %d (it has %d)"), *Emitter.ToString(), Index, Renderers.Num());
			return nullptr;
		}
		return Renderers[Index];
	}

	FProperty* RendererPropertyOrError(UNiagaraRendererProperties* Renderer, const FString& Name)
	{
		FProperty* Property = FindFProperty<FProperty>(Renderer->GetClass(), *Name);
		if (!Property || !Property->HasAnyPropertyFlags(CPF_Edit))
		{
			GLastError = FString::Printf(TEXT("%s has no editable property %s"), *Renderer->GetClass()->GetName(), *Name);
			return nullptr;
		}
		return Property;
	}
}

TArray<FString> UHoudiniAgentNiagaraLibrary::GetEmitters(UNiagaraSystem* System)
{
	GLastError.Reset();
	TArray<FString> Out;
	if (!System)
	{
		GLastError = TEXT("no Niagara system given");
		return Out;
	}
	for (const FNiagaraEmitterHandle& Handle : System->GetEmitterHandles())
	{
		Out.Add(Handle.GetName().ToString() + (Handle.GetIsEnabled() ? TEXT("") : TEXT(" (disabled)")));
	}
	return Out;
}

FString UHoudiniAgentNiagaraLibrary::AddEmitter(UNiagaraSystem* System, UNiagaraEmitter* Emitter, FName Name)
{
	GLastError.Reset();
	if (!System || !Emitter)
	{
		GLastError = TEXT("need a Niagara system and an emitter asset");
		return FString();
	}
	FScopedTransaction Transaction(LOCTEXT("AddEmitter", "Houdini Agent: Add Emitter"));
	System->Modify();
	const FGuid Id = FNiagaraEditorUtilities::AddEmitterToSystem(*System, *Emitter, Emitter->GetExposedVersion().VersionGuid, true);
	for (FNiagaraEmitterHandle& Handle : System->GetEmitterHandles())
	{
		if (Handle.GetId() == Id)
		{
			if (!Name.IsNone())
			{
				Handle.SetName(Name, *System);
			}
			System->MarkPackageDirty();
			return Handle.GetName().ToString();
		}
	}
	GLastError = FString::Printf(TEXT("adding %s failed"), *Emitter->GetPathName());
	return FString();
}

bool UHoudiniAgentNiagaraLibrary::RemoveEmitter(UNiagaraSystem* System, FName Emitter)
{
	GLastError.Reset();
	FNiagaraEmitterHandle* Handle = FindEmitter(System, Emitter);
	if (!Handle)
	{
		return false;
	}
	const FGuid Id = Handle->GetId();
	FScopedTransaction Transaction(LOCTEXT("RemoveEmitter", "Houdini Agent: Remove Emitter"));
	TSharedRef<FNiagaraSystemViewModel> ViewModel = MakeViewModel(*System);
	ViewModel->DeleteEmitters({Id});
	System->MarkPackageDirty();
	return true;
}

bool UHoudiniAgentNiagaraLibrary::SetEmitterEnabled(UNiagaraSystem* System, FName Emitter, bool bEnabled)
{
	GLastError.Reset();
	FNiagaraEmitterHandle* Handle = FindEmitter(System, Emitter);
	if (!Handle)
	{
		return false;
	}
	FScopedTransaction Transaction(LOCTEXT("EnableEmitter", "Houdini Agent: Enable Emitter"));
	System->Modify();
	Handle->SetIsEnabled(bEnabled, *System, false);
	System->MarkPackageDirty();
	return true;
}

bool UHoudiniAgentNiagaraLibrary::RenameEmitter(UNiagaraSystem* System, FName Emitter, FName NewName)
{
	GLastError.Reset();
	FNiagaraEmitterHandle* Handle = FindEmitter(System, Emitter);
	if (!Handle || NewName.IsNone())
	{
		if (Handle)
		{
			GLastError = TEXT("need a new name");
		}
		return false;
	}
	FScopedTransaction Transaction(LOCTEXT("RenameEmitter", "Houdini Agent: Rename Emitter"));
	System->Modify();
	Handle->SetName(NewName, *System);
	System->MarkPackageDirty();
	return true;
}

TArray<FString> UHoudiniAgentNiagaraLibrary::GetModules(UNiagaraSystem* System, FName Emitter)
{
	GLastError.Reset();
	TArray<FString> Out;
	if (!System)
	{
		GLastError = TEXT("no Niagara system given");
		return Out;
	}
	TSharedRef<FNiagaraSystemViewModel> ViewModel = MakeViewModel(*System);
	UNiagaraStackViewModel* Stack = StackOrError(*ViewModel, Emitter);
	if (!Stack)
	{
		return Out;
	}
	for (UNiagaraStackModuleItem* Module : Modules(Stack, Emitter))
	{
		Out.Add(StageOf(Module) + TEXT(": ") + ModuleName(Module) + (Module->GetIsEnabled() ? TEXT("") : TEXT(" (disabled)")));
	}
	return Out;
}

FString UHoudiniAgentNiagaraLibrary::AddModule(UNiagaraSystem* System, FName Emitter, const FString& Stage, UNiagaraScript* Module, int32 Index)
{
	GLastError.Reset();
	if (!System || !Module)
	{
		GLastError = TEXT("need a Niagara system and a module script");
		return FString();
	}
	if (Module->GetUsage() != ENiagaraScriptUsage::Module)
	{
		GLastError = FString::Printf(TEXT("%s is not a module script"), *Module->GetPathName());
		return FString();
	}
	ENiagaraScriptUsage Usage;
	bool bSystemStage = false;
	if (!StageUsage(Stage, Usage, bSystemStage))
	{
		return FString();
	}
	if (bSystemStage != Emitter.IsNone())
	{
		GLastError = bSystemStage ? TEXT("System stages belong to the system stack: pass Emitter = None")
			: TEXT("Emitter / Particle stages need an emitter name");
		return FString();
	}
	UNiagaraScriptSource* Source = nullptr;
	if (bSystemStage)
	{
		Source = Cast<UNiagaraScriptSource>(System->GetSystemSpawnScript()->GetLatestSource());
	}
	else if (FVersionedNiagaraEmitterData* Data = EmitterDataOrError(System, Emitter))
	{
		Source = Cast<UNiagaraScriptSource>(Data->GraphSource);
	}
	else
	{
		return FString();
	}
	UNiagaraNodeOutput* Output = Source && Source->NodeGraph ? Source->NodeGraph->FindEquivalentOutputNode(Usage, FGuid()) : nullptr;
	if (!Output)
	{
		GLastError = FString::Printf(TEXT("no %s stage in %s"), *Stage, Emitter.IsNone() ? TEXT("the system") : *Emitter.ToString());
		return FString();
	}
	FScopedTransaction Transaction(LOCTEXT("AddModule", "Houdini Agent: Add Module"));
	System->Modify();
	Source->NodeGraph->Modify();
	UNiagaraNodeFunctionCall* Node = FNiagaraStackGraphUtilities::AddScriptModuleToStack(Module, *Output, Index < 0 ? INDEX_NONE : Index);
	if (!Node)
	{
		GLastError = FString::Printf(TEXT("adding %s failed"), *Module->GetPathName());
		return FString();
	}
	Source->NodeGraph->NotifyGraphChanged();
	System->MarkPackageDirty();
	return Node->GetFunctionName();
}

bool UHoudiniAgentNiagaraLibrary::RemoveModule(UNiagaraSystem* System, FName Emitter, const FString& Module)
{
	GLastError.Reset();
	if (!System)
	{
		GLastError = TEXT("no Niagara system given");
		return false;
	}
	TSharedRef<FNiagaraSystemViewModel> ViewModel = MakeViewModel(*System);
	UNiagaraStackModuleItem* Item = FindModule(StackOrError(*ViewModel, Emitter), Emitter, Module);
	if (!Item)
	{
		return false;
	}
	FText Why;
	if (!Item->TestCanDeleteWithMessage(Why))
	{
		GLastError = FString::Printf(TEXT("module %s cannot be removed: %s"), *Module, *Why.ToString());
		return false;
	}
	FScopedTransaction Transaction(LOCTEXT("RemoveModule", "Houdini Agent: Remove Module"));
	System->Modify();
	Item->Delete();
	System->MarkPackageDirty();
	return true;
}

bool UHoudiniAgentNiagaraLibrary::SetModuleEnabled(UNiagaraSystem* System, FName Emitter, const FString& Module, bool bEnabled)
{
	GLastError.Reset();
	if (!System)
	{
		GLastError = TEXT("no Niagara system given");
		return false;
	}
	TSharedRef<FNiagaraSystemViewModel> ViewModel = MakeViewModel(*System);
	UNiagaraStackModuleItem* Item = FindModule(StackOrError(*ViewModel, Emitter), Emitter, Module);
	if (!Item)
	{
		return false;
	}
	FScopedTransaction Transaction(LOCTEXT("EnableModule", "Houdini Agent: Enable Module"));
	System->Modify();
	Item->SetIsEnabled(bEnabled);
	System->MarkPackageDirty();
	return true;
}

TArray<FString> UHoudiniAgentNiagaraLibrary::GetModuleInputs(UNiagaraSystem* System, FName Emitter, const FString& Module)
{
	GLastError.Reset();
	TArray<FString> Out;
	if (!System)
	{
		GLastError = TEXT("no Niagara system given");
		return Out;
	}
	TSharedRef<FNiagaraSystemViewModel> ViewModel = MakeViewModel(*System);
	UNiagaraStackModuleItem* Item = FindModule(StackOrError(*ViewModel, Emitter), Emitter, Module);
	if (!Item)
	{
		return Out;
	}
	TArray<UNiagaraStackFunctionInput*> Inputs;
	Item->GetParameterInputs(Inputs);
	for (UNiagaraStackFunctionInput* Input : Inputs)
	{
		Out.Add(FString::Printf(TEXT("%s: %s = %s"), *InputName(Input), *Input->GetInputType().GetName(), *InputValue(Input)));
	}
	return Out;
}

bool UHoudiniAgentNiagaraLibrary::SetModuleInput(UNiagaraSystem* System, FName Emitter, const FString& Module, const FString& InputName_, const FString& Value)
{
	GLastError.Reset();
	if (!System)
	{
		GLastError = TEXT("no Niagara system given");
		return false;
	}
	TSharedRef<FNiagaraSystemViewModel> ViewModel = MakeViewModel(*System);
	UNiagaraStackModuleItem* Item = FindModule(StackOrError(*ViewModel, Emitter), Emitter, Module);
	UNiagaraStackFunctionInput* Input = Item ? FindInput(Item, InputName_) : nullptr;
	if (!Input)
	{
		return false;
	}
	const FNiagaraTypeDefinition Type = Input->GetInputType();
	const FString V = Value.TrimStartAndEnd();
	FScopedTransaction Transaction(LOCTEXT("SetInput", "Houdini Agent: Set Module Input"));
	System->Modify();
	if (V.IsEmpty())
	{
		if (Input->CanReset())
		{
			Input->Reset();
		}
	}
	else if (V.StartsWith(TEXT("=")))
	{
		const FName Parameter(*V.Mid(1).TrimStartAndEnd());
#if ENGINE_MINOR_VERSION >= 6
		Input->SetLinkedParameterValue(FNiagaraVariableBase(Type, Parameter));
#else
		Input->SetLinkedValueHandle(FNiagaraParameterHandle(Parameter));
#endif
	}
	else if (V.StartsWith(TEXT("dynamic:"), ESearchCase::IgnoreCase))
	{
		const FString Path = V.Mid(8).TrimStartAndEnd();
		UNiagaraScript* Script = LoadObject<UNiagaraScript>(nullptr, *Path);
		if (!Script || Script->GetUsage() != ENiagaraScriptUsage::DynamicInput)
		{
			GLastError = FString::Printf(TEXT("%s is not a dynamic input script"), *Path);
			return false;
		}
		Input->SetDynamicInput(Script);
	}
	else if (Type.IsDataInterface())
	{
		GLastError = FString::Printf(TEXT("input %s is a data interface (%s); edit it in the Niagara editor"), *InputName_, *Type.GetName());
		return false;
	}
	else
	{
		TArray<uint8> Bytes;
		UObject* Object = nullptr;
		if (!ParseValue(Type, V, Bytes, Object))
		{
			return false;
		}
		if (Type.IsUObject())
		{
			Input->SetObjectAssetValue(Object);
		}
		else
		{
			TSharedPtr<const FStructOnScope> Current = Input->GetLocalValueStruct();
			if (!Current.IsValid() || !Current->GetStruct())
			{
				GLastError = FString::Printf(TEXT("input %s takes no constant value"), *InputName_);
				return false;
			}
			TSharedRef<FStructOnScope> NewValue = MakeShared<FStructOnScope>(Current->GetStruct());
			FMemory::Memcpy(NewValue->GetStructMemory(), Bytes.GetData(), FMath::Min(Bytes.Num(), Current->GetStruct()->GetStructureSize()));
			Input->SetLocalValue(NewValue);
		}
	}
	System->MarkPackageDirty();
	return true;
}

TArray<FString> UHoudiniAgentNiagaraLibrary::GetRenderers(UNiagaraSystem* System, FName Emitter)
{
	GLastError.Reset();
	TArray<FString> Out;
	FVersionedNiagaraEmitterData* Data = EmitterDataOrError(System, Emitter);
	if (!Data)
	{
		return Out;
	}
	const TArray<UNiagaraRendererProperties*>& Renderers = Data->GetRenderers();
	for (int32 i = 0; i < Renderers.Num(); ++i)
	{
		if (const UNiagaraRendererProperties* Renderer = Renderers[i])
		{
			Out.Add(FString::Printf(TEXT("%d: %s%s"), i, *Renderer->GetClass()->GetName(), Renderer->GetIsEnabled() ? TEXT("") : TEXT(" (disabled)")));
		}
	}
	return Out;
}

int32 UHoudiniAgentNiagaraLibrary::AddRenderer(UNiagaraSystem* System, FName Emitter, const FString& RendererType)
{
	GLastError.Reset();
	FNiagaraEmitterHandle* Handle = nullptr;
	FVersionedNiagaraEmitterData* Data = EmitterDataOrError(System, Emitter, &Handle);
	if (!Data)
	{
		return -1;
	}
	const FString T = RendererType.TrimStartAndEnd();
	UClass* RendererClass = nullptr;
	if (T.Contains(TEXT("/")))
	{
		RendererClass = LoadObject<UClass>(nullptr, *T);
	}
	else
	{
		for (const FString& Name : {FString::Printf(TEXT("Niagara%sRendererProperties"), *T), T})      // class names are case-insensitive
		{
			if ((RendererClass = FindFirstObject<UClass>(*Name, EFindFirstObjectOptions::None)) != nullptr)
			{
				break;
			}
		}
	}
	if (!RendererClass || !RendererClass->IsChildOf(UNiagaraRendererProperties::StaticClass()) || RendererClass->HasAnyClassFlags(CLASS_Abstract))
	{
		GLastError = FString::Printf(TEXT("'%s' is not a renderer type (sprite, mesh, ribbon, light, component, decal, volume, or a renderer class name)"), *RendererType);
		return -1;
	}
	FVersionedNiagaraEmitter Instance = Handle->GetInstance();
	FScopedTransaction Transaction(LOCTEXT("AddRenderer", "Houdini Agent: Add Renderer"));
	Instance.Emitter->Modify();
	UNiagaraRendererProperties* Renderer = NewObject<UNiagaraRendererProperties>(Instance.Emitter, RendererClass, NAME_None, RF_Transactional);
	Instance.Emitter->AddRenderer(Renderer, Instance.Version);
	System->MarkPackageDirty();
	return Data->GetRenderers().IndexOfByKey(Renderer);
}

bool UHoudiniAgentNiagaraLibrary::RemoveRenderer(UNiagaraSystem* System, FName Emitter, int32 Index)
{
	GLastError.Reset();
	UNiagaraRendererProperties* Renderer = RendererOrError(System, Emitter, Index);
	if (!Renderer)
	{
		return false;
	}
	FVersionedNiagaraEmitter Instance = FindEmitter(System, Emitter)->GetInstance();
	FScopedTransaction Transaction(LOCTEXT("RemoveRenderer", "Houdini Agent: Remove Renderer"));
	Instance.Emitter->Modify();
	Instance.Emitter->RemoveRenderer(Renderer, Instance.Version);
	System->MarkPackageDirty();
	return true;
}

bool UHoudiniAgentNiagaraLibrary::SetRendererProperty(UNiagaraSystem* System, FName Emitter, int32 Index, const FString& Property, const FString& Value)
{
	GLastError.Reset();
	UNiagaraRendererProperties* Renderer = RendererOrError(System, Emitter, Index);
	FProperty* Prop = Renderer ? RendererPropertyOrError(Renderer, Property) : nullptr;
	if (!Prop)
	{
		return false;
	}
	FScopedTransaction Transaction(LOCTEXT("SetRenderer", "Houdini Agent: Set Renderer Property"));
	Renderer->Modify();
	Renderer->PreEditChange(Prop);
	void* Address = Prop->ContainerPtrToValuePtr<void>(Renderer);
	FStringOutputDevice Errors;
	const TCHAR* End = Prop->ImportText_Direct(*Value, Address, Renderer, PPF_None, &Errors);
	FPropertyChangedEvent Event(Prop, EPropertyChangeType::ValueSet);
	Renderer->PostEditChangeProperty(Event);
	if (!End || !Errors.IsEmpty())
	{
		GLastError = FString::Printf(TEXT("'%s' is not a valid %s: %s"), *Value, *Property, *Errors);
		return false;
	}
	System->MarkPackageDirty();
	return true;
}

FString UHoudiniAgentNiagaraLibrary::GetRendererProperty(UNiagaraSystem* System, FName Emitter, int32 Index, const FString& Property)
{
	GLastError.Reset();
	UNiagaraRendererProperties* Renderer = RendererOrError(System, Emitter, Index);
	FProperty* Prop = Renderer ? RendererPropertyOrError(Renderer, Property) : nullptr;
	FString Out;
	if (Prop)
	{
		Prop->ExportTextItem_Direct(Out, Prop->ContainerPtrToValuePtr<void>(Renderer), nullptr, Renderer, PPF_None);
	}
	return Out;
}

bool UHoudiniAgentNiagaraLibrary::CompileSystem(UNiagaraSystem* System)
{
	GLastError.Reset();
	if (!System)
	{
		GLastError = TEXT("no Niagara system given");
		return false;
	}
	System->RequestCompile(false);
	System->WaitForCompilationComplete(false, false);
	TArray<TPair<FString, UNiagaraScript*>> Scripts = {{TEXT("System"), System->GetSystemSpawnScript()}, {TEXT("System"), System->GetSystemUpdateScript()}};
	for (const FNiagaraEmitterHandle& Handle : System->GetEmitterHandles())
	{
		if (const FVersionedNiagaraEmitterData* Data = Handle.GetIsEnabled() ? Handle.GetEmitterData() : nullptr)
		{
			TArray<UNiagaraScript*> EmitterScripts;
			Data->GetScripts(EmitterScripts, true, true);
			for (UNiagaraScript* Script : EmitterScripts)
			{
				Scripts.Add({Handle.GetName().ToString(), Script});
			}
		}
	}
	TArray<FString> Errors;
	for (const TPair<FString, UNiagaraScript*>& Entry : Scripts)
	{
		const UNiagaraScript* Script = Entry.Value;
		if (!Script || Script->GetLastCompileStatus() != ENiagaraScriptCompileStatus::NCS_Error)
		{
			continue;
		}
		const FNiagaraVMExecutableData& Exec = Script->GetVMExecutableData();
		bool bAny = false;
		for (const FNiagaraCompileEvent& Event : Exec.LastCompileEvents)
		{
			if (Event.Severity == FNiagaraCompileEventSeverity::Error)
			{
				Errors.AddUnique(Entry.Key + TEXT(": ") + Event.Message);
				bAny = true;
			}
		}
		if (!bAny)
		{
			Errors.AddUnique(Entry.Key + TEXT(": ") + (Exec.ErrorMsg.IsEmpty() ? FString(TEXT("compile error")) : Exec.ErrorMsg));
		}
	}
	if (Errors.Num() > 0)
	{
		GLastError = FString::Join(Errors, TEXT("\n"));
		return false;
	}
	return true;
}

// ---------------------------------------------------------------------------------------------------------------
// Stack issues: read from the same headless stack view models, refreshed (plus one validation-rule pass) first.

namespace
{
	using FStackIssue = UNiagaraStackEntry::FStackIssue;
	using FStackIssueFix = UNiagaraStackEntry::FStackIssueFix;

	struct FIssueRecord
	{
		FString Id;
		FString Line;
		TArray<FStackIssueFix> Fixes;
	};

	FString OneLine(const FText& Text)
	{
		FString S = Text.ToString();
		S.ReplaceInline(TEXT("\r\n"), TEXT(" "));
		S.ReplaceInline(TEXT("\n"), TEXT(" "));
		S.ReplaceInline(TEXT("\r"), TEXT(" "));
		S.ReplaceInline(TEXT(" | "), TEXT(" / "));
		return S.TrimStartAndEnd();
	}

	const TCHAR* SeverityName(EStackIssueSeverity Severity)
	{
		switch (Severity)
		{
		case EStackIssueSeverity::Error: return TEXT("Error");
		case EStackIssueSeverity::Warning: return TEXT("Warning");
		case EStackIssueSeverity::Info: return TEXT("Info");
		default: return TEXT("None");
		}
	}

	void CollectIssues(UNiagaraStackEntry* Entry, const FString& Owner, const FString& Path, TArray<FIssueRecord>& Out, TSet<FString>& Ids)
	{
		// Error items are the rows the stack UI makes for its parent's issues; their parent already reports them.
		if (!Entry || Entry->IsFinalized() || Entry->IsA<UNiagaraStackErrorItem>())
		{
			return;
		}
		FString Where = Path;
		const FString Name = OneLine(Entry->GetDisplayName());
		if (!Name.IsEmpty())
		{
			Where = Where.IsEmpty() ? Name : Where + TEXT(" / ") + Name;
		}
		for (const FStackIssue& Issue : Entry->GetIssues())
		{
			// Hash the UTF-8 bytes: HashAnsiString would fold non-ASCII emitter / module names together.
			const FTCHARToUTF8 Utf8(*(Where + TEXT("|") + Issue.GetUniqueIdentifier()));
			uint8 Digest[16];
			FMD5 Md5;
			Md5.Update(reinterpret_cast<const uint8*>(Utf8.Get()), Utf8.Length());
			Md5.Final(Digest);
			const FString BaseId = Owner + TEXT(":") + BytesToHex(Digest, 5).ToLower();
			FString Id = BaseId;
			for (int32 Dup = 2; Ids.Contains(Id); ++Dup)      // same issue twice on one entry: keep stack order
			{
				Id = FString::Printf(TEXT("%s#%d"), *BaseId, Dup);
			}
			Ids.Add(Id);

			const FString Short = OneLine(Issue.GetShortDescription());
			const FString Long = OneLine(Issue.GetLongDescription());
			const FString Description = Long.IsEmpty() || Long == Short ? Short : Short + TEXT(": ") + Long;
			TArray<FString> FixTexts;
			for (int32 i = 0; i < Issue.GetFixes().Num(); ++i)
			{
				const FStackIssueFix& Fix = Issue.GetFixes()[i];
				FixTexts.Add(FString::Printf(TEXT("%d: %s%s"), i, *OneLine(Fix.GetDescription()),
					Fix.GetStyle() == UNiagaraStackEntry::EStackIssueFixStyle::Link ? TEXT(" [link]") : TEXT("")));
			}
			FIssueRecord& Record = Out.AddDefaulted_GetRef();
			Record.Id = Id;
			Record.Fixes = Issue.GetFixes();
			Record.Line = FString::Printf(TEXT("%s | %s | %s%s%s | %s | fixes: %s"), *Id, SeverityName(Issue.GetSeverity()), *Owner,
				Where.IsEmpty() ? TEXT("") : TEXT(" / "), *Where, *Description, FixTexts.Num() ? *FString::Join(FixTexts, TEXT("; ")) : TEXT("none"));
		}
		TArray<UNiagaraStackEntry*> Children;
		Entry->GetUnfilteredChildren(Children);
		for (UNiagaraStackEntry* Child : Children)
		{
			CollectIssues(Child, Owner, Where, Out, Ids);
		}
	}

	/** Refresh every stack, run the validation rules once (they cover the whole system), collect the issues. */
	TArray<FIssueRecord> StackIssues(FNiagaraSystemViewModel& ViewModel)
	{
		TArray<TPair<FString, UNiagaraStackViewModel*>> Stacks;
		Stacks.Add({TEXT("System"), ViewModel.GetSystemStackViewModel()});
		for (const TSharedRef<FNiagaraEmitterHandleViewModel>& Handle : ViewModel.GetEmitterHandleViewModels())
		{
			Stacks.Add({Handle->GetName().ToString(), Handle->GetEmitterStackViewModel()});
		}
		for (const TPair<FString, UNiagaraStackViewModel*>& Stack : Stacks)
		{
			if (UNiagaraStackEntry* Root = Stack.Value ? Stack.Value->GetRootEntry() : nullptr)
			{
				Root->RefreshChildren();
			}
		}
		if (UNiagaraStackViewModel* SystemStack = ViewModel.GetSystemStackViewModel())
		{
			SystemStack->RequestValidationUpdate();
			SystemStack->Tick();
		}
		TArray<FIssueRecord> Out;
		TSet<FString> Ids;
		for (const TPair<FString, UNiagaraStackViewModel*>& Stack : Stacks)
		{
			if (UNiagaraStackEntry* Root = Stack.Value ? Stack.Value->GetRootEntry() : nullptr)
			{
				CollectIssues(Root, Stack.Key, FString(), Out, Ids);
			}
		}
		return Out;
	}
}

TArray<FString> UHoudiniAgentNiagaraLibrary::GetStackIssues(UNiagaraSystem* System)
{
	GLastError.Reset();
	TArray<FString> Out;
	if (!System)
	{
		GLastError = TEXT("no Niagara system given");
		return Out;
	}
	TSharedRef<FNiagaraSystemViewModel> ViewModel = MakeViewModel(*System, /*bDataOnly=*/false);
	for (const FIssueRecord& Record : StackIssues(*ViewModel))
	{
		Out.Add(Record.Line);
	}
	return Out;
}

bool UHoudiniAgentNiagaraLibrary::ApplyStackIssueFix(UNiagaraSystem* System, const FString& IssueId, int32 FixIndex)
{
	GLastError.Reset();
	if (!System)
	{
		GLastError = TEXT("no Niagara system given");
		return false;
	}
	FString FixText;
	{
		// The fix delegates are bound to the stack entries, so they run while the view model is alive; the records go
		// first, then the view model, before the compile.
		TSharedRef<FNiagaraSystemViewModel> ViewModel = MakeViewModel(*System, /*bDataOnly=*/false);
		const TArray<FIssueRecord> Records = StackIssues(*ViewModel);
		const FString Wanted = IssueId.TrimStartAndEnd();
		const FIssueRecord* Record = Records.FindByPredicate([&Wanted](const FIssueRecord& R) { return R.Id.Equals(Wanted, ESearchCase::IgnoreCase); });
		if (!Record)
		{
			TArray<FString> Ids;
			for (const FIssueRecord& R : Records)
			{
				Ids.Add(R.Id);
			}
			GLastError = FString::Printf(TEXT("no stack issue %s (issues: %s)"), *IssueId, Ids.Num() ? *FString::Join(Ids, TEXT(", ")) : TEXT("none"));
			return false;
		}
		if (!Record->Fixes.IsValidIndex(FixIndex))
		{
			GLastError = FString::Printf(TEXT("issue %s has no fix %d (it has %d)"), *Record->Id, FixIndex, Record->Fixes.Num());
			return false;
		}
		const FStackIssueFix& Fix = Record->Fixes[FixIndex];
		FixText = OneLine(Fix.GetDescription());
		if (Fix.GetStyle() == UNiagaraStackEntry::EStackIssueFixStyle::Link)
		{
			GLastError = FString::Printf(TEXT("fix %d of %s (%s) only navigates the editor UI; nothing to apply"), FixIndex, *Record->Id, *FixText);
			return false;
		}
		if (!Fix.GetFixDelegate().IsBound())
		{
			GLastError = FString::Printf(TEXT("fix %d of %s (%s) has no action"), FixIndex, *Record->Id, *FixText);
			return false;
		}
		FScopedTransaction Transaction(LOCTEXT("ApplyFix", "Houdini Agent: Apply Niagara Stack Fix"));
		System->Modify();
		Fix.GetFixDelegate().Execute();
	}
	System->MarkPackageDirty();
	if (!CompileSystem(System))
	{
		GLastError = FString::Printf(TEXT("fix '%s' was applied, but the system fails to compile:\n%s"), *FixText, *GLastError);
		return false;
	}
	return true;
}

#undef LOCTEXT_NAMESPACE
