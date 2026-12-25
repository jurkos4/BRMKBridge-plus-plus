using UnrealBuildTool;

public class BRMKDev : ModuleRules
{
	public BRMKDev(ReadOnlyTargetRules Target) : base(Target)
	{
		PCHUsage = ModuleRules.PCHUsageMode.UseExplicitOrSharedPCHs;
		// Every module here MUST also be in MODULES in build.ps1 (import libraries from the ModKit DLLs).
		PublicDependencyModuleNames.AddRange(new string[] { "Core", "CoreUObject", "Engine", "UnrealEd", "BlueprintGraph", "InputCore", "Slate", "SlateCore", "Json", "UMG" });
	}
}
