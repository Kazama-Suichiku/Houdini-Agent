# Connect your Meshy account and check credits
<!-- related: meshy-generate, asset-library, telemetry, subscription -->

Before you generate 3D assets with Meshy, connect your Meshy account. All it takes is a Meshy API key; once connected, your library and balance sync automatically.

## Connect your account

1. Press `Ctrl+,` to open Settings and choose **Models & providers**.
2. Under **Meshy (3D generation)**, click **Sign in / add key**.
3. In the **Connect Meshy** window, paste your key (it starts with `msy_`) and click **Save**.

No key yet? Click **Get an API key** in the window to get one on the Meshy website.

You can open the same window from other places too:

- **Sign in / add key** in the account bar at the top of the Meshy library; see [Use the Meshy library](help:asset-library).
- `/key meshy` in the CLI.
- Or put the key in the user environment variable `MESHY_API_KEY`.

The key is stored only on this computer.

## Check your balance and top up

Once connected, **Settings › Models & providers › Meshy (3D generation)** shows **Connected**, the last characters of the key and your remaining credits, next to these buttons:

| Button | What it does |
|--------|--------------|
| Top up | Opens Meshy's top-up page |
| Switch key | Uses a different Meshy key |
| Sign out | Disconnects this Meshy account |

The top of the library also shows **Meshy connected** and your **Balance**. When the balance drops below 20 credits, the **Top up** button is highlighted. In the CLI, type `/meshy`.

> [!WARNING]
> Meshy generation doesn't go through confirmation before actions and spends credits directly. When each generation finishes, the card's summary states how many credits it used.

## Choose the model for concept images

When the agent draws concept images, it uses the model selected under **Settings › Image generation › Default image model**:

- One of Meshy's image models.
- After signing in to a ChatGPT subscription, a model under **ChatGPT subscription (Codex)**; click **Sync models** to update the list. See [Sign in with a ChatGPT, Claude or Google account](help:subscription).

## Usage statistics

The app anonymously records how many credits each Meshy job started from Houdini Agent used. It never includes the prompt text or your key, and you can turn it off at any time. See [Anonymous usage statistics and how to turn them off](help:telemetry).
