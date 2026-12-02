#pragma once

#include "CoreMinimal.h"

namespace HoudiniAgent
{
	/** Why the last helper call failed; read from Python with HoudiniAgentLandscapeLibrary.get_last_error(). */
	extern FString GLastError;
}
