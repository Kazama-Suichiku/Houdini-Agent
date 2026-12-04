#include "HoudiniAgentCodeLibrary.h"

#include "HoudiniAgentError.h"
#include "Dom/JsonObject.h"
#include "Components/ActorComponent.h"
#include "GameFramework/Actor.h"
#include "Misc/Paths.h"
#include "Modules/ModuleManager.h"
#include "Serialization/JsonSerializer.h"
#include "Serialization/JsonWriter.h"
#include "SourceCodeNavigation.h"
#include "UObject/Class.h"
#include "UObject/Package.h"
#include "UObject/UObjectIterator.h"
#if PLATFORM_WINDOWS
#include "ILiveCodingModule.h"
#endif

using HoudiniAgent::GLastError;

namespace
{
	FString ToJson(const TSharedRef<FJsonObject>& Obj)
	{
		FString Out;
		const TSharedRef<TJsonWriter<>> Writer = TJsonWriterFactory<>::Create(&Out);
		FJsonSerializer::Serialize(Obj, Writer);
		return Out;
	}

	UClass* FindNativeClass(FString Name)
	{
		Name.TrimStartAndEndInline();
		if (Name.StartsWith(TEXT("/Script/")))
		{
			return FindObject<UClass>(nullptr, *Name);
		}
		// "AActor" / "UActorComponent" -> UE names have no prefix
		TArray<FString> Candidates = {Name};
		if (Name.Len() > 1 && (Name[0] == TEXT('A') || Name[0] == TEXT('U')) && FChar::IsUpper(Name[1]))
		{
			Candidates.Add(Name.Mid(1));
		}
		for (const FString& C : Candidates)
		{
			for (TObjectIterator<UClass> It; It; ++It)
			{
				if (It->HasAnyClassFlags(CLASS_Native) && !It->HasAnyClassFlags(CLASS_NewerVersionExists) && It->GetName() == C)
				{
					return *It;
				}
			}
		}
		return nullptr;
	}

	/** Code modules of the project (Source/ modules and project plugins) that are loaded now. */
	TArray<FString> LoadedProjectModules()
	{
		TArray<FString> Out;
		TArray<FModuleStatus> Modules;
		FModuleManager::Get().QueryModules(Modules);
		const FString ProjectDir = FPaths::ConvertRelativePathToFull(FPaths::ProjectDir());
		for (const FModuleStatus& M : Modules)
		{
			if (M.bIsLoaded && !M.FilePath.IsEmpty() && FPaths::ConvertRelativePathToFull(M.FilePath).StartsWith(ProjectDir)
				&& !M.Name.StartsWith(TEXT("HoudiniAgent")))
			{
				Out.Add(M.Name);
			}
		}
		Out.Sort();
		return Out;
	}
}

FString UHoudiniAgentCodeLibrary::DescribeClass(const FString& ClassName)
{
	UClass* Class = FindNativeClass(ClassName);
	if (!Class)
	{
		GLastError = FString::Printf(TEXT("no native C++ class named %s"), *ClassName);
		return FString();
	}
	TSharedRef<FJsonObject> Obj = MakeShared<FJsonObject>();
	Obj->SetStringField(TEXT("name"), Class->GetName());
	Obj->SetStringField(TEXT("cpp_name"), FString(Class->GetPrefixCPP()) + Class->GetName());
	Obj->SetStringField(TEXT("path"), Class->GetPathName());
	// Build.cs module name = the /Script/<Module> package (FindClassModuleName gives the DLL name, e.g. UnrealEditor-Niagara)
	Obj->SetStringField(TEXT("module"), FPackageName::GetShortName(Class->GetOutermost()->GetName()));
#if WITH_METADATA
	Obj->SetStringField(TEXT("include"), Class->GetMetaData(TEXT("IncludePath")));
#endif
	FString Header;
	if (FSourceCodeNavigation::FindClassHeaderPath(Class, Header))
	{
		Obj->SetStringField(TEXT("header"), FPaths::ConvertRelativePathToFull(Header));
	}
	TArray<TSharedPtr<FJsonValue>> Parents;
	for (UClass* P = Class->GetSuperClass(); P; P = P->GetSuperClass())
	{
		Parents.Add(MakeShared<FJsonValueString>(FString(P->GetPrefixCPP()) + P->GetName()));
	}
	Obj->SetArrayField(TEXT("parents"), Parents);
	Obj->SetBoolField(TEXT("abstract"), Class->HasAnyClassFlags(CLASS_Abstract));
	Obj->SetBoolField(TEXT("deprecated"), Class->HasAnyClassFlags(CLASS_Deprecated));
	Obj->SetBoolField(TEXT("is_actor"), Class->IsChildOf(AActor::StaticClass()));
	Obj->SetBoolField(TEXT("is_component"), Class->IsChildOf(UActorComponent::StaticClass()));
#if WITH_METADATA
	Obj->SetBoolField(TEXT("blueprintable"), Class->GetBoolMetaDataHierarchical(TEXT("IsBlueprintBase")));
#endif
	Obj->SetBoolField(TEXT("in_project"), FPaths::ConvertRelativePathToFull(Header).StartsWith(FPaths::ConvertRelativePathToFull(FPaths::ProjectDir())));
	return ToJson(Obj);
}

FString UHoudiniAgentCodeLibrary::LiveCodingStatus()
{
	TSharedRef<FJsonObject> Obj = MakeShared<FJsonObject>();
	TArray<TSharedPtr<FJsonValue>> Loaded;
	for (const FString& M : LoadedProjectModules())
	{
		Loaded.Add(MakeShared<FJsonValueString>(M));
	}
	Obj->SetArrayField(TEXT("loaded_project_modules"), Loaded);
#if PLATFORM_WINDOWS
	ILiveCodingModule* LC = FModuleManager::GetModulePtr<ILiveCodingModule>(LIVE_CODING_MODULE_NAME);
	Obj->SetBoolField(TEXT("available"), LC != nullptr);
	if (LC)
	{
		Obj->SetBoolField(TEXT("enabled_for_session"), LC->IsEnabledForSession());
		Obj->SetBoolField(TEXT("can_enable"), LC->CanEnableForSession());
		if (!LC->CanEnableForSession())
		{
			Obj->SetStringField(TEXT("why_not"), LC->GetEnableErrorText().ToString());
		}
		Obj->SetBoolField(TEXT("started"), LC->HasStarted());
		Obj->SetBoolField(TEXT("compiling"), LC->IsCompiling());
	}
#else
	Obj->SetBoolField(TEXT("available"), false);
#endif
	return ToJson(Obj);
}

FString UHoudiniAgentCodeLibrary::LiveCodingCompile()
{
#if PLATFORM_WINDOWS
	ILiveCodingModule* LC = FModuleManager::GetModulePtr<ILiveCodingModule>(LIVE_CODING_MODULE_NAME);
	if (!LC)
	{
		GLastError = TEXT("the Live Coding module is not loaded in this editor");
		return FString();
	}
	if (!LC->IsEnabledForSession())
	{
		if (!LC->CanEnableForSession())
		{
			GLastError = FString::Printf(TEXT("Live Coding cannot be enabled: %s"), *LC->GetEnableErrorText().ToString());
			return FString();
		}
		LC->EnableForSession(true);
	}
	ELiveCodingCompileResult Result = ELiveCodingCompileResult::NotStarted;
	LC->Compile(ELiveCodingCompileFlags::WaitForCompletion, &Result);
	switch (Result)
	{
	case ELiveCodingCompileResult::Success: return TEXT("Success");
	case ELiveCodingCompileResult::NoChanges: return TEXT("NoChanges");
	case ELiveCodingCompileResult::InProgress: return TEXT("InProgress");
	case ELiveCodingCompileResult::CompileStillActive: return TEXT("CompileStillActive");
	case ELiveCodingCompileResult::Failure: return TEXT("Failure");
	case ELiveCodingCompileResult::Cancelled: return TEXT("Cancelled");
	default: return TEXT("NotStarted");
	}
#else
	GLastError = TEXT("Live Coding is Windows only");
	return FString();
#endif
}
