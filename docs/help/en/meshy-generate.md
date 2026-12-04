# Generate 3D with Meshy

Describe an object in the chat and the agent uses Meshy AI to draft concept images, generate a textured 3D model and import it into Houdini.

## Connect your Meshy account

3D generation needs a Meshy API key:

1. Press `Ctrl+,` and choose "Image generation".
2. Under "Meshy account", click "Sign in / add key".
3. In the "Connect Meshy" window, paste the key and click "Save". No key yet? Click "Get an API key" to get one on the Meshy site.

Once connected it shows "Connected" and your remaining credits, with "Top up", "Switch key" and "Sign out". You can also sign in from the Meshy library panel; see [Meshy library](help:asset-library).

## Generate an asset

Just ask, for example: "Make a stylized wooden barrel and put it in the scene." A typical run:

1. Concept images: the agent generates several reference images from your description in parallel, looks at them itself, and refines the prompt if needed.
2. To 3D: it turns the chosen image into a textured model.
3. Import: it imports the model into `/obj` and builds a material from the textures.

Other ways to start:

- The "Meshy 3D" topic on a new chat's home page has ready-made starter prompts.
- "Generate with Meshy" in the library panel fills in the start of the request.
- Attach your own image and ask for a 3D model from it; several views of the same object work even better.

## What else the agent can do

| You want | Say something like |
|----------|--------------------|
| New materials | "Make this model look like rusty metal" |
| Fewer polygons / remesh | "Bring it down to 5000 faces, quads" |
| A skeleton | "Auto-rig this humanoid character" |
| An animation | "Make it walk", picked from the preset motion library |
| Edit a reference image | "Turn this image into a night scene" |

## Progress and background

Each generation shows a Meshy card in the reply with a progress percentage and the current stage. For images it lays out one slot per image and fills them as they arrive; click an image to enlarge it.

When it takes a while, the card offers "Run in background": click it and the chat can carry on; when the job finishes the result is handed to the agent as a new message. A finished card shows a thumbnail and a summary that states the credits used.

Meshy generation does not go through confirmation and spends credits directly, so keep that in mind before you ask.

## Which model draws the concept images

Concept images use the model chosen in Settings › Image generation › "Default image model": one of Meshy's models, or, after signing in to ChatGPT, a model under "ChatGPT subscription (Codex)". See [Subscriptions](help:subscription).

## Where the files go

Generated models and textures are downloaded to this computer and listed in the Meshy library, where you can import or export them again at any time. See [Meshy library](help:asset-library).
