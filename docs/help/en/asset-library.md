# Use the Meshy library
<!-- related: meshy-generate, meshy-account, tasks-panel -->

The library lists the models and images generated with your Meshy account. Import them into Houdini in one click, export the files, or hand them to the agent for more work.

## Open the library

Any of these works:

- Click **Meshy library** in the sidebar.
- Type `/library`.
- Open the **Library** tab of the right-hand panel.

The account bar at the top shows **Meshy connected** and your **Balance**. If you're not connected, click **Sign in / add key**; see [Connect your Meshy account and check credits](help:meshy-account).

## Find an asset

- **Search prompts or id** filters by prompt or job ID.
- Filters: **All**, **3D**, **Images**, **Downloaded**.
- Each card shows its kind at the top left (Text→3D, Image→3D, Multi-image→3D, Retexture, Remesh, Text→Image, Image→Image), with the date and credits used below.
- For long lists, click **Show more** at the bottom.

Badges at the top right of a card:

| Badge | Meaning |
|-------|---------|
| Downloaded | The model is on this computer |
| Expires in Nh | The cloud copy expires soon |
| Expired | Gone from the cloud and not on this computer |

## Import an asset or hand it to the agent

- **Import to Houdini**: downloads it if needed, then imports it into the current scene with its material.
- **Use in chat**: puts a reference to the asset in the composer so the agent can carry on, for example import it elsewhere, retexture, remesh, or regenerate using it as a reference. This is the main button for image assets.
- **Regenerate**: for assets that expired in the cloud and aren't on this computer; hands them to the agent to generate again.

## Export for other software

1. Click **More** at the bottom right of a card.
2. Choose **Export GLB to…** or another format (image assets have **Export images to…**).
3. Pick a folder, and the model and textures are copied there.

**Open local folder** in the **More** menu opens the asset's folder in Explorer.

## How syncing works

The list appears as soon as the library opens: the app keeps an index of your assets on this computer and syncs it in the background, so you don't have to wait.

- The app syncs once after it starts, then about every 30 minutes in the background.
- Opening the library also starts a background sync if the last one was more than a few minutes ago.
- To sync right now, click **Sync now**. If some items couldn't be fetched, it shows **partly failed**.

Syncing only fetches asset details and thumbnails; model files are downloaded when you use them.

> [!NOTE]
> Meshy keeps cloud files for only about 3 days. During sync, the app downloads models that are about to expire and aren't on this computer yet, so they aren't lost.

## Generate a new asset

Click **Generate with Meshy** next to the search box. The composer gets the start of a request; add what you want and send it. **Meshy workspace** opens the Meshy website. For the generation flow, see [Generate 3D assets with Meshy](help:meshy-generate).
