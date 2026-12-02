#include "HoudiniAgentNiagaraLibrary.h"

#include "HoudiniAgentError.h"
#include "NiagaraCommon.h"
#include "NiagaraComponent.h"
#include "NiagaraDataInterface.h"
#include "NiagaraParameterStore.h"
#include "NiagaraSystem.h"
#include "NiagaraTypes.h"
#include "NiagaraVariant.h"
#include "ScopedTransaction.h"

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

#undef LOCTEXT_NAMESPACE
