// BRMK Bridge - editor-only module that exposes Blueprint graph authoring to Python.

using UnrealBuildTool;

public class BRMKBridge : ModuleRules
{
	public BRMKBridge(ReadOnlyTargetRules Target) : base(Target)
	{
		PCHUsage = ModuleRules.PCHUsageMode.UseExplicitOrSharedPCHs;

		PublicDependencyModuleNames.AddRange(new string[]
		{
			"Core",
			"CoreUObject",
			"Engine",
		});

		// Everything below is editor-only. The module type in the .uplugin is
		// "Editor", so this module never ships in a cooked build.
		PrivateDependencyModuleNames.AddRange(new string[]
		{
			"UnrealEd",          // FKismetEditorUtilities, asset editing
			"BlueprintGraph",    // K2Node types referenced by pasted text
			"KismetCompiler",    // blueprint compilation
			"Kismet",            // FBlueprintEditorUtils helpers
			"GraphEditor",       // FEdGraphUtilities
			"Slate",
			"SlateCore",
			"EditorStyle",
			"AssetTools",
			// Читання раніше знятого кадру: FImageUtils уміє лише стискати,
			// розпаковує PNG саме цей модуль.
			"ImageWrapper",
			// Фоліедж (AInstancedFoliageActor, FFoliageInfo, FPotentialInstance)
			// і ландшафтні сплайни (ULandscapeSplinesComponent, ApplySplines).
			// Обидва модулі в модкіті побайтово збігаються за експортами зі
			// стоковим 4.27, тому їхні класи безпечні на відміну від Engine.
			// Кожен модуль тут МУСИТЬ бути і в MODULES у make_implibs.py.
			"Foliage",
			"Landscape",
		});
	}
}
