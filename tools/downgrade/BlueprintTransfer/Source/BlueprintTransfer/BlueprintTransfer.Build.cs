using UnrealBuildTool;

public class BlueprintTransfer : ModuleRules
{
	public BlueprintTransfer(ReadOnlyTargetRules Target) : base(Target)
	{
		PCHUsage = PCHUsageMode.UseExplicitOrSharedPCHs;
		PublicDependencyModuleNames.AddRange(new[] { "Core", "CoreUObject", "Engine" });
		PrivateDependencyModuleNames.AddRange(new[]
		{
			"AssetRegistry", "BlueprintGraph", "Json", "Kismet", "UnrealEd",
		});
	}
}
