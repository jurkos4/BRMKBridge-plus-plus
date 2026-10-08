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
			// Reading a previously captured frame: FImageUtils only compresses;
			// it is this module that decodes PNG.
			"ImageWrapper",
			// Foliage (AInstancedFoliageActor, FFoliageInfo, FPotentialInstance)
			// and landscape splines (ULandscapeSplinesComponent, ApplySplines).
			// In the ModKit both modules match stock 4.27 byte for byte in their
			// exports, so their classes are safe, unlike those of Engine.
			// Every module here MUST also be in MODULES in make_implibs.py.
			"Foliage",
			"Landscape",
			// Widget trees (BRMKWidgetTools): widgets/slots in UMG, the widget
			// blueprint class in UMGEditor.
			"UMG",
			"UMGEditor",
		});
	}
}
