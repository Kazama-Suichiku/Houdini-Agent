# Generate 3D assets with Meshy
<!-- related: meshy-account, asset-library, tasks-panel, composer -->

Describe an object in the chat, and the agent uses Meshy AI to draw concept images, generate a textured 3D model and import it into Houdini.

## Before you start

Connect your Meshy account; see [Connect your Meshy account and check credits](help:meshy-account).

## Generate an asset

Just ask, for example: "Make a stylized wooden barrel and put it in the scene." A typical run goes like this:

1. **Concept images**: the agent generates several reference images from your description in parallel, looks at them itself to pick one, and refines the prompt if needed.
2. **To 3D**: it turns the chosen image into a textured model.
3. **Import**: it imports the model into `/obj` and builds a material from the textures.

You can also start in other ways:

- The **Meshy 3D** topic on a new chat's home page has ready-made starter prompts.
- **Generate with Meshy** in the library fills in the start of a request in the composer.
- Attach your own image and ask for a 3D model from it; several views of the same object work even better.

> [!WARNING]
> Meshy generation doesn't go through confirmation before actions and spends credits directly, so keep that in mind before you ask.

## What else the agent can do

| You want to | Say something like |
|-------------|--------------------|
| Change the material | "Make this model look like rusty metal" |
| Reduce polygons / remesh | "Bring it down to 5000 faces, quads" |
| Add a skeleton | "Auto-rig this humanoid character" |
| Apply an animation | "Make it walk", picked from the preset motion library |
| Edit a reference image | "Turn this image into a night scene" |
| Export for other software | "Export this node as GLB" |

## Track progress and run it in the background

Each generation shows a Meshy card in the reply with a progress percentage and the current stage. For images it lays out one slot per image and fills them as they arrive; click an image to enlarge it.

When a job takes a while, the card offers **Run in background**:

1. Click **Run in background**, and the chat can carry on with other things.
2. Follow its progress in the tasks panel; see [Track background work in the tasks panel](help:tasks-panel).
3. When the job finishes, the result is handed to the agent as a new message, and it continues from there.

A finished card shows a thumbnail of the result and a summary that states the credits used.

## Where the files go

Generated models and textures are downloaded to this computer and listed in the Meshy library, where you can import or export them again at any time. See [Use the Meshy library](help:asset-library).
