using UnrealBuildTool;

public class HoudiniAgentUE : ModuleRules
{
	public HoudiniAgentUE(ReadOnlyTargetRules Target) : base(Target)
	{
		PCHUsage = PCHUsageMode.UseExplicitOrSharedPCHs;
		PublicDependencyModuleNames.AddRange(new string[] { "Core", "CoreUObject", "Engine", "Landscape" });
		PrivateDependencyModuleNames.AddRange(new string[] { "UnrealEd", "Foliage", "RHI", "RenderCore", "BlueprintGraph", "Niagara", "NiagaraCore", "NiagaraEditor", "NiagaraShader", "AnimGraph", "AnimGraphRuntime", "KismetCompiler", "Sequencer", "Json", "AssetRegistry", "Kismet", "GraphEditor", "Slate", "SlateCore", "UMG", "UMGEditor", "ImageCore" });
		if (Target.Platform == UnrealTargetPlatform.Win64)
		{
			PrivateDependencyModuleNames.Add("LiveCoding");
		}
	}
}
