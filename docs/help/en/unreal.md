# Unreal Engine

With the Unreal Engine plugin on, the assistant can work in a running Unreal Editor the same way it works in Houdini.

## Getting set up

1. Make sure **Unreal Engine** is switched on in **Settings › Plugins** (it is on by default).
2. Tell the assistant what you want, for example "open my PCG test project" or "connect to the running UE".

The assistant checks UE's state first, then picks a way in:

| Situation | What the assistant does |
|------|------------|
| UE isn't running | Lists the projects you opened recently and opens one with its matching engine version. The connection is loaded only into that editor process; nothing is written into the engine or project |
| You want every UE you open yourself to connect | Adds the connection to your user `UE_PYTHONPATH` environment variable; an Epic Games Launcher that is already open needs one restart |
| Several editors are open | Asks which one to work in |
| You need a new project | Creates and opens one from the engine's Blueprint templates (Blank, Third Person and so on); C++ templates, which need compiling, are not supported |

The plugin has been verified on UE 5.5 and 5.7.

## The helper plugin

Some operations (landscapes, Level Instances, Blueprint and Animation Blueprint graphs, Niagara, frame stats and others) need a small C++ helper plugin. It loads automatically when the assistant opens UE. If you opened UE yourself and the helper is missing or outdated, the assistant tells you and, once you agree, copies it into the project's `Plugins` folder. Restart UE for it to take effect.

## What it can do

- List, inspect, spawn, change, select and delete actors; inspect assets; open and save levels.
- Import FBX, OBJ, glTF and textures.
- Capture the viewport so the assistant can see the result. Captures render off-screen and don't touch your viewport.
- Read and edit material graphs and Blueprint graphs; work with landscapes, PCG, World Partition, Sequencer and Niagara.
- Create and compile C++ classes; enable or disable UE plugins.
- Run Python in the editor.

## Undo and safety

- The assistant's changes in UE are **not on UE's undo stack**; `Ctrl+Z` won't revert them.
- Material and Blueprint graphs: a checkpoint is saved before the first edit in each turn, and the assistant can roll back to it. Each successful C++ build also saves a checkpoint.
- With **Ask before each action** on, UE tools that change things need your approval, just like Houdini tools.
- Console commands that would crash or close the editor are refused.
- **Stop** also interrupts Python running inside UE.

## Bringing Houdini results over

UE uses centimeters with Z up. Export the files from Houdini first, then ask the assistant to import them into UE.

While UE compiles shaders or imports assets it shows as busy, not disconnected; wait for it to finish.

Related: [Plugins](help:plugins), [Confirm and undo](help:confirm-undo).
