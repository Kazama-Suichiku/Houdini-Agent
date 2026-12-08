# What the agent can do in Unreal
<!-- related: unreal, unreal-safety, skills -->

Once connected to Unreal Editor, you can ask the agent in plain language to place and change actors, import assets, edit material and Blueprint graphs, work with landscapes and PCG, and even create and compile C++ classes.

## What it can do

| Area | Examples |
|------|----------|
| Scene and assets | List, inspect, spawn, change, select and delete actors; inspect assets; open and save levels |
| Import | Import FBX, OBJ, glTF and textures |
| See the result | Capture the viewport so the agent can see the result; captures render off-screen and don't touch your viewport. It can draw a world grid and number the actors on the image, so you can say "move 3 to x = 5 m on the grid" |
| Play-testing and debugging | Start and stop Play In Editor and capture the player's view; read errors and warnings from the editor log (for example Blueprint errors and Accessed None) |
| Scene panels | Turn key light, material, effect and post-process settings into sliders and toggles in the side bar; see [Adjust parameters with scene panels](scene-panels.md) |
| Materials | Read and edit material and material function graphs; after edits it recompiles and reports shader errors |
| Blueprints | Read and edit Blueprint graphs (variables, events, function calls, branches, connections and more); after edits it compiles and reports errors |
| Game UI (UMG) | Create and edit Widget Blueprints: HUDs, main and pause menus, health bars and more; add widgets, lay them out (anchors, margins, alignment), change text, colours, fonts and images, hook up button clicks, then render a screenshot of the UI to check it |
| Levels and worlds | Landscapes and paint layers, PCG, World Partition, Level Instances, Sequencer, Niagara (including the warnings and errors in an effect's stack, and the editor's one-click fixes for them) |
| C++ | Create and compile C++ classes; when only `.cpp` files changed, it hot-patches with Live Coding so the editor doesn't need a restart |
| UE plugins | Enable or disable UE plugins and reopen the editor |
| Python | Run Python in the editor |

## How to ask

- "Place a row of street lights along this spline in the level"
- "Turn the selected actors into a Level Instance"
- "Why does this material look black? Take a screenshot and check"
- "Add logic to this Blueprint that opens the door when E is pressed"
- "Play the game and check the log for errors when the door opens"
- "Make a main menu with a title and Play and Quit buttons; Play opens L_Game"
- "Create a C++ Actor class that rotates"

Before writing UE code, the agent reads the Unreal skills that come with the plugin (landscape, PCG, World Partition, Geometry Script, lighting, Sequencer, Blueprints, game UI, C++, animation, Niagara and more) and follows the tested approaches in them.

## Bring Houdini results into UE

1. Export a file from Houdini, for example by asking the agent to "export this node as FBX".
2. Then ask the agent to import that file into UE.

> [!NOTE]
> UE uses centimeters with Z up; Houdini uses meters with Y up by default. Mind the scale and orientation when importing, or just ask the agent to handle it.

## Next step

The agent's changes in UE don't go on UE's undo stack. Before you start, learn how to roll them back; see [Undo, checkpoints and safety limits in Unreal](help:unreal-safety).
