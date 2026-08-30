#include "Modules/ModuleManager.h"

// Nothing to do at load time: the whole plugin is a static function library
// that Python calls through reflection. Keeping the module empty means there
// is no engine state to go wrong when it is loaded into the shipped modkit.
IMPLEMENT_MODULE(FDefaultModuleImpl, BRMKBridge);
