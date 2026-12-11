# Plugins
<!-- related: skills, mcp-hooks, connect-houdini, unreal -->

Plugins add abilities to the agent. A plugin can bundle skills (written workflows), connectors (MCP servers that provide extra tools) and hooks (commands that run at set moments). Houdini, Unreal Engine, Unity and the core skills are plugins too, and ship with the app.

## Open the Plugins page

Click **Plugins** in the sidebar, or press `Ctrl+K` and choose "Open plugins". The page fills the main area; click any chat in the sidebar to go back.

At the top of the page:

| Control | What it does |
|---------|--------------|
| Search box | Search by name, description, publisher or category |
| All / Apps / Connectors / Skills | Show one kind of plugin |
| Filter button | Installed only, official only, has updates, hide unverified |
| **Add** | Add from GitHub, add from a local folder, refresh the catalog |

Below that, plugins are grouped into sections:

- **Your plugins**: everything installed, including the built-in ones. The ⋯ menu on the right enables or disables a plugin, updates it, opens its folder or uninstalls it.
- **Featured**, **Connectors · verified**, **Connectors · sign in to use**, **Connectors · need your key or app**, **Skills workflows**, **Recently added**: catalog entries you haven't installed. Each section shows a few cards; click **Show all** for the full list.
- **Connectors · need provider approval**: the server is up, but the provider only accepts pre-approved apps and Houdini Agent isn't approved yet, so sign-in won't work. Hidden by default and left out of search results; click **View** to see them.
- **Unverified · from the MCP Registry**: tens of thousands of community servers, searched live in the official MCP Registry and not connection-tested. Only servers that run directly are listed (a remote URL, or an npm or PyPI package), a few per publisher. They never mix into the sections above: plugin search lists them separately after the other results, or click **Search the Registry** to search them on their own. Needs an internet connection.

Each card shows the icon, name, a one-line description, the plugin's kinds (App, Skills, Connector, Hooks) and its publisher. A check mark next to the name means it is official or listed in the catalog. Hover over a card and click **+** to install it.

Connector cards carry a connection-test label:

| Label | Meaning |
|-------|---------|
| **Verified** | Actually started or connected, and its tools were listed. Hover to see the test date and tool count |
| **Needs key to verify** | Starts, but needs your own API key to finish testing |
| **Sign in to use** | Tested: the server is up, and it accepts Houdini Agent's client identity (the public client document on houdini-agent.com, or automatic registration) and its sign-in page works. Sign in with your own account on the details page after installing |
| **Needs provider approval** | The server is up, but the provider only accepts pre-approved apps, so sign-in won't work for now |
| **Needs the app open** | The server runs inside your app (Unreal Editor, Figma desktop); it connects once the app is open with its MCP server started |
| **Unverified** | Listed only, not tested. Only install sources you trust |

## Plugin details

Click a card to open its details:

- **Overview**: what the plugin does and what it contains:
  - **Skills**: each skill's name and purpose. Expand one to read its `SKILL.md`; for plugins you haven't installed, the link opens the file on GitHub.
  - **Connectors**: the MCP servers it starts, with the full command, or the address it connects to.
  - Installed connectors also show **Setup** and **Connection** at the top. Fill in or change API keys under **Setup**. **Connection** shows whether each server is connected and which tools it offers; **Test connection** reconnects right away. Remote servers that need an account show **Sign in**, which opens your browser to authorize and connects once you're done; **Sign out** deletes the token stored on this computer.
  - **Hooks**: which command runs when, for example "Runs a command when a session starts".
- **Files**: every file in an installed plugin's folder. Click a text file to read it.
- **Side panel**: developer (Official / In catalog / Not listed), security and access, source code link, categories, version, license and date added.
- **Related plugins**: others in the same categories.

For app plugins such as Houdini, Unreal Engine and Unity, the details page also shows the connection status. When the app isn't running there's an open button: Houdini asks which version to start, UE lists your recent projects, and Unity lists the recent projects in Unity Hub.

## Install a plugin

Plugins come from three places:

1. **The catalog**: click **+** on a card, or **Add** on the details page.
2. **GitHub**: click **Add › Add from GitHub…** and enter `owner/repo`, `owner/repo/subfolder`, `owner/repo@tag`, or paste a repository link (including `.../tree/branch/subfolder` links).
3. **A local folder**: click **Add › Add from a local folder…** and pick the plugin's folder.

Whatever the source, the app first downloads or copies the plugin to a temporary folder, then shows a confirmation that lists:

- The source and version, and whether the plugin is official, in the catalog, or not listed.
- How many skills it contains.
- **Every command it will run on your computer**: the full command line of each connector and hook, plus any network services it connects to.
- For connectors that need an API key, the fields to fill in, each with a **Get one** link to where you request the key. You can leave them empty and fill them in later under **Setup** on the details page; a connector doesn't start until its required fields are filled.

Nothing is installed until you confirm. **Cancel** throws the download away.

Keys you enter and tokens from signing in are stored on this computer in `%LOCALAPPDATA%\HoudiniAgent\secrets.bin`, encrypted to your Windows account, so another Windows account can't read them.

When you're signed in to your community account, these credentials follow the account:

- Connector sign-ins are stored encrypted in your community account, and the long-lived credential (the refresh token) stays only on the server. This computer caches a short-lived token and gets a new one from your account when it expires.
- Keys you enter are also stored encrypted in your account, with a copy cached on this computer.
- On a new computer, or after reinstalling, sign in to the same community account: connectors you've authorized work right away and your keys are filled in, with no need to sign in again or re-enter them.
- Not signed in to the community account: credentials stay on this computer only, and the plugin page shows a "sign in to sync" note. They're saved to your account when you sign in.
- Signing out of the community account removes account-synced credentials from this computer; they stay in your account and come back when you sign in again.
- Clicking **Sign out** on a connector also removes its grant from your account, and clearing a key removes it from your account too. Uninstalling a plugin removes its keys from this computer only; your account keeps them for when you reinstall.

Installed plugins live in `%LOCALAPPDATA%\HoudiniAgent\plugins\<plugin id>\` and take effect from your next message, with no need to start a new chat or restart.

> [!WARNING]
> Connectors and hooks run commands as you. Only install plugins you trust, and read the commands in the confirmation before you install.

## Enable, disable, update, uninstall

Use the ⋯ menu next to a plugin under **Your plugins**, or the controls at the top right of its details page:

- **Disable**: the plugin's skills, tools, connectors and hooks are no longer given to the agent. The files stay on disk; **Enable** brings it back.
- **Update** (**Check for updates** when no new version has been found): fetch it again from where it came from, with the same confirmation. Plugins installed from GitHub switch to **Update** when there are new commits. Whether the plugin is enabled doesn't change.
- **Open folder**: open the plugin's folder in Explorer.
- **Uninstall**: delete the plugin's folder. Built-in plugins can't be uninstalled, only disabled, and **Core skills** can't be disabled.

When Houdini is disabled, the app stops looking for and connecting to Houdini; a Houdini that's already open keeps running. When an app plugin is enabled but the app isn't running, the agent asks in the chat before opening it; see [Confirm and undo changes](help:confirm-undo).

Enabled/disabled state is saved in `%LOCALAPPDATA%\HoudiniAgent\plugins.json`.

## Choosing apps on first launch

The first time you open the app, the home page asks **Which apps do you work in?** Check the ones you use, such as Houdini, Unreal Engine or Unity; apps you leave unchecked are disabled. If you use none of them, click **None, just start**: you can still chat, work with files, search the web and generate 3D models with Meshy. You can change this on the Plugins page at any time.

## Security boundaries

- Only the built-in plugins that ship with the app can contain program code. Plugins from the catalog, GitHub or a local folder can contain only three things: skills (plain text), connectors (separate processes) and hooks (commands).
- When installing from GitHub, the app resolves the branch or tag to a specific commit and downloads files one by one from that commit. Symbolic links and submodules are skipped. A plugin can have at most 1000 files and 50 MB, and every file must stay inside the plugin's folder.
- Connector tools are treated like other external MCP tools: with **Ask before each action** on, you approve each call.
- Uninstalling deletes only the plugin's own folder.

## Make your own plugin

A plugin is a folder with a `plugin.json` at its root:

```json
{
  "id": "team-pipeline",
  "name": "团队流程",
  "name_en": "Team pipeline",
  "description": "我们的命名规范、导出检查和资产库查询。",
  "description_en": "Our naming rules, export checks and asset library lookup.",
  "version": "1.0.0",
  "author": {"name": "TD Team", "url": "https://example.com"},
  "license": "MIT",
  "repository": "https://github.com/your-org/team-pipeline",
  "categories": ["pipeline"],
  "icon": "icon.png",
  "skills": "skills",
  "mcpServers": {
    "assets": {"command": "uvx", "args": ["our-asset-mcp"]}
  },
  "hooks": {
    "PostToolUse": [{"matcher": "^write_file$", "command": "python \"${PLUGIN_ROOT}/hooks/check.py\""}]
  }
}
```

Fields:

| Field | Meaning |
|-------|---------|
| `id` | Lowercase letters, digits, `.`, `-`, `_`, up to 64 characters; becomes the folder name when installed |
| `name` / `name_en`, `description` / `description_en` | Display name and one-line description in Chinese and English |
| `overview` / `overview_en` | Longer description for the details page (Markdown); `README.md` is shown if omitted |
| `version`, `license`, `author`, `homepage`, `repository` | Shown in the details side panel |
| `categories` | Categories: `modeling`, `fx`, `rendering`, `animation`, `pipeline`, `game`, `ai3d`, `dev`, `web`, `data`, `productivity`, `design`, `assets`, `communication`, `sales`, `finance`, `commerce`, `legal`, `health`, `education`, `media`, `travel`, or any text |
| `icon` | An image in the plugin (png / svg / jpg / webp, up to 256 KB), an `https://` image URL (downloaded once and cached on this machine), or `lucide:IconName` where IconName is one of Box, Brush, Camera, Clock, Cloud, Code, Cpu, Database, Download, FileText, Film, Frame, Gamepad2, GitBranch, Globe, Image, Layers, ListTree, Mountain, Network, Orbit, Package, Palette, Plug, Puzzle, Shapes, Sparkles, Terminal, Wand2, Wrench; without one, the first letter of the name is shown |
| `skills` | The folder holding the skills, `skills/` by default. Each skill is a subfolder with a `SKILL.md`; see [Use and add skills](help:skills) |
| `mcpServers` | Connectors, in the same format as `mcp_servers.json`; or a path to a JSON file in the plugin, `.mcp.json` by default |
| `hooks` | Hooks, in the same format as `hooks.json`; or a path to a file, `hooks/hooks.json` by default |
| `inputs` | Values the user fills in when installing; see below |

`${PLUGIN_ROOT}` in commands and paths is replaced with the plugin's folder, a `${KEY}` declared in `inputs` with the value the user filled in, and any other `${NAME}` with the environment variable of that name. Hook commands run in the plugin's folder. For how connectors and hooks are written, see [Connect external MCP servers and hooks](help:mcp-hooks).

A connector that needs an API key declares it in `inputs` and refers to it as `${KEY}` in `mcpServers`:

```json
{
  "inputs": [{"key": "BRAVE_API_KEY", "label": "Brave Search API Key",
              "url": "https://api-dashboard.search.brave.com/app/keys",
              "description": "Free from the Brave Search API dashboard."}],
  "mcpServers": {"brave": {"command": "npx", "args": ["-y", "@brave/brave-search-mcp-server"],
                           "env": {"BRAVE_API_KEY": "${BRAVE_API_KEY}"}}}
}
```

Each entry can have `key`, `label` / `label_en`, `description` / `description_en`, `url` (where to get it), `secret` (default `true`, masked while typing), `required` (default `true`), `default` and `placeholder`. Values are taken from what the user entered, then an environment variable of the same name, then `default`.

### Claude Code plugins work too

Claude Code plugin repositories with a `.claude-plugin/plugin.json` can be added as they are. `skills/`, `.mcp.json` and `hooks/hooks.json` are recognized, and `${CLAUDE_PLUGIN_ROOT}` is replaced as well. Hooks support only the five events in the table above; others are ignored. Claude Code slash commands and subagents aren't loaded.

Folders and repositories without a `plugin.json` can also be added:

- A `SKILL.md` at the root: installed as a single skill.
- A `skills/` folder, or first-level subfolders containing `SKILL.md`: installed as a set of skills.
- Only a `.mcp.json`: installed as a connector.

### Get listed in the catalog

The catalog is [`houdini_agent/plugins/catalog.json`](https://github.com/Kazama-Suichiku/Houdini-Agent/blob/main/houdini_agent/plugins/catalog.json) in the public repository. The app refreshes it in the background once a day, or right away with **Add › Refresh catalog**. To get your plugin listed, open a pull request that adds it to that file.
