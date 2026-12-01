# Houdini Agent

**[English](README.md)** | **[中文](README_CN.md)**

A standalone AI assistant for SideFX Houdini, featuring autonomous multi-turn tool calling, **Meshy AI 3D generation** (text/image→3D, concept galleries, image-to-image editing, retexture, remesh), a **cloud asset library**, web search, VEX/Python code execution, Plan mode for complex tasks, Claude Code-style memory (instruction files + auto memory), a plugin hook system for community extensions, user-defined context rules, and a modern **QML/Qt Quick** desktop UI with bilingual support.

As of **v2.0**, Houdini Agent runs as a **standalone desktop app** that connects to a running Houdini over a lightweight **bridge** (no longer embedded in the Houdini process), with a completely rewritten **QML/Qt Quick** front-end (Mono Editorial design).

Built on the **OpenAI Function Calling** protocol, the agent can read node networks, create/modify/connect nodes, run VEX wrangles, generate and import 3D assets via Meshy, execute system shell commands, search the web, query local documentation, create structured execution plans, learn from past interactions, and be extended via plugins — all within an iterative agent loop. A centralized **ToolRegistry** unifies core tools, skills, and plugin tools with mode-based access control.

## Core Features

### Agent Loop

The AI operates in an autonomous **agent loop**: it receives a user request, plans the steps, calls tools, inspects results, and iterates until the task is complete. Three modes are available:

- **Agent mode** — Full access to all 50+ tools. The AI can create, modify, connect, and delete nodes, set parameters, execute scripts, generate and import 3D assets, and save the scene.
- **Ask mode** — Read-only. The AI can only query scene structure, inspect parameters, search documentation, and provide analysis. All mutating tools are blocked by a `ToolRegistry` mode guard.
- **Plan mode** — The AI enters a planning phase: it researches the current scene (read-only), clarifies requirements via `ask_question`, then generates a structured execution plan with DAG flow diagram. The user reviews and confirms before execution begins. An **auto-resume mechanism** detects premature AI termination and forces continuation until all steps are complete.

```
User request → AI plans → call tools → inspect results → call more tools → … → final reply
```

- **Multi-turn tool calling** — the AI decides which tools to call and in what order
- **Todo task system** — complex tasks are broken into tracked subtasks with live status updates
- **Streaming output** — real-time display of thinking process and responses
- **Extended Thinking** — native support for reasoning models (DeepSeek-R1, GLM-4.7, Claude with `<think>` tags)
- **Stop anytime** — interrupt the running agent loop at any point
- **Smart context management** — round-based conversation trimming that never truncates user/assistant messages, only compresses tool results
- **Memory** — Claude Code-style instruction files (`HOUDINI_AGENT.md`, user rules) plus file-based auto memory (`MEMORY.md` index + one file per memory)
- **Plugin system** — external community extensions via `plugins/` directory with hook events, custom tools, UI buttons, and settings
- **User Rules** — Cursor-style persistent context rules that are automatically injected into every AI request

### Supported AI Providers

| Provider | Models | Notes |
|----------|--------|-------|
| **DeepSeek** | `deepseek-v4-flash`, `deepseek-v4-pro`, `deepseek-v4-flash-vision-exp` | V4: explicit thinking param + reasoning_effort; 1M context; `deepseek-chat` / `deepseek-reasoner` retired 2026/07/24 |
| **GLM (Zhipu AI)** | `glm-4.7` | Stable in China, native reasoning & tool calling |
| **OpenAI** | `gpt-5.6-sol`, `gpt-5.6-terra`, `gpt-5.6-luna`, `gpt-5.5` | GPT-5.6 family (1M context), full Function Calling & Vision support |
| **Duojie** (relay) | `claude-opus-5-5`, `claude-sonnet-5-5`, `claude-sonnet-5`, `gpt-6.1-sol`, `gpt-6-sol`, `gpt-6-astra`, `grok-4.7`, `glm-5.3`, `glm-5.3-flash`, `glm-5.3-flashx`, `kiro-auto` | Claude, GPT, Grok, GLM via relay endpoint (list is discovered live from the relay's `/v1/models`) |
| **OpenRouter** | `claude-opus-5.5`, `claude-sonnet-5.5`, `claude-haiku-5.5`, `claude-fable-5.1`, `claude-opus-5`, `gpt-6.1-sol`, `gpt-6-astra/luna`, `gpt-5.6-sol`, `gemini-4-argon`, `gemini-3.8-flash`, `deepseek-v4.1-flash`, `deepseek-v4-pro`, `glm-5.3`, `grok-4.7`, `kimi-k3`, `minimax-m3` | 17 models from all major providers via single API key |
| **Custom** | User-configurable | Any OpenAI-compatible endpoint (LM Studio, vLLM, etc.); configurable URL, API Key, model name, context limit, vision & FC support |

> **Automatic model catalog refresh** — Duojie, OpenRouter, OpenAI, DeepSeek and GLM model lists are discovered at runtime from each provider's `/v1/models` endpoint (cached for 6 hours, filtered down to chat models so image/embedding endpoints never show up). A stale cache is refreshed silently in the background on startup, and you can force a refresh from the **Providers** panel ("刷新模型"). When the network or API key is unavailable, the bundled static list is used unchanged.

### Vision / Image Input

- **Multimodal messages** — attach images (PNG/JPG/GIF/WebP) to your messages for vision-capable models
- **Paste & drag-drop** — `Ctrl+V` paste from clipboard, drag image files into the chat input
- **File picker** — click the "Img" button to select images from disk
- **Image preview** — thumbnails displayed above the input box before sending, with remove buttons; **click any thumbnail to enlarge** in a full-size preview dialog
- **Model-aware** — automatically checks if the current model supports vision; non-vision models show a clear warning
- Supported: OpenAI GPT-5.5/5.6, Claude (all variants), Gemini, Grok

### QML/Qt Quick UI (Mono Editorial)

The entire front-end was rewritten in **QML/Qt Quick** (`houdini_agent/ui_qml/`), driven by a slim Python `Controller` that streams agent state into a modular QML component library. The design is **Mono Editorial** — a near-black canvas with cream accents and bundled editorial fonts (Fraunces / Newsreader / Space Mono).

- Modern Mono Editorial dark theme with a collapsible **library drawer** + chat column layout
- Collapsible blocks for thinking process, tool calls, node operations, and results
- **Meshy generation cards** — live progress for text/image→3D, retexture, remesh; "run in background" button
- **Concept gallery cards** — interactive multi-select galleries for concept-to-3D / text-to-image / image-to-image, with editable prompts, regenerate, second-pass editing, and escalate-to-3D
- **Cloud asset library** — a side drawer listing your Meshy generation history with thumbnails; one-click import into Houdini, pagination, and account/balance display
- Dedicated **Python Shell** and **System Shell** blocks with syntax highlighting
- **Clickable node paths** — paths like `/obj/geo1/box1` in AI responses become links that navigate to the node in Houdini
- **Node context bar** showing the currently selected Houdini node (read-only during Plan planning)
- **Todo list** displayed above the chat area with live status icons
- **Token analytics** — real-time token count, reasoning tokens, cache hit rate, and per-model cost estimates (click for detailed breakdown)
- **Streaming VEX code preview** — real-time Cursor Apply-style code writing animation
- Multi-session tabs — run multiple independent conversations
- Copy button on AI responses; `Ctrl+Enter` to send messages
- **Font scaling** — slider popup for live UI zoom; preference persisted
- **Bilingual UI** — Chinese/English language switching, with all UI elements and system prompts dynamically retranslated
- **Update notification** — banner when a new version is detected, with "Update Now" and dismiss
- **Management panel** — in-app Plugin Manager, Rules Editor, and Memory browser (global / project memories, instruction files)
- **IME support** — full Chinese/Japanese/Korean input method support on Windows and macOS

## Available Tools (50+)

### Node Operations

| Tool | Description |
|------|-------------|
| `create_wrangle_node` | **Priority tool** — create a Wrangle node with VEX code (point/prim/vertex/volume/detail) |
| `create_node` | Create a single node by type name |
| `create_nodes_batch` | Batch-create nodes with automatic connections |
| `connect_nodes` | Connect two nodes (with input index control) |
| `delete_node` | Delete a node by path |
| `copy_node` | Copy/clone a node to the same or another network |
| `set_node_parameter` | Set a single parameter value (with smart error hints, inline red/green diff preview, and one-click undo) |
| `batch_set_parameters` | Set the same parameter across multiple nodes |
| `set_display_flag` | Set display/render flags on a node |
| `save_hip` | Save the current HIP file |
| `undo_redo` | Undo or redo operations |

### Query & Inspection

| Tool | Description |
|------|-------------|
| `get_network_structure` | Get the node network topology — **NetworkBox-aware**: auto-folds boxes into overview (name + comment + node count) when present, use `box_name` to drill into a specific box; saves significant tokens on large networks |
| `get_node_parameters` | Get node parameters **plus** node status, flags, errors, inputs, and outputs (replaces old `get_node_details`) |
| `list_children` | List child nodes with flags (like `ls`) |
| `read_selection` | Read the currently selected node(s) in the viewport |
| `search_node_types` | Keyword search for Houdini node types |
| `semantic_search_nodes` | Natural-language search for node types (e.g. "scatter points on surface") |
| `find_nodes_by_param` | Search nodes by parameter value (like `grep`) |
| `get_node_inputs` | Get input port info (210+ common nodes pre-cached) |
| `check_errors` | Check Houdini node cooking errors and warnings |
| `verify_and_summarize` | Validate the network and generate a summary report (includes `get_network_structure` — no need to call separately) |

### Visualization

| Tool | Description |
|------|-------------|
| `capture_viewport` | Screenshot the 3D viewport — returns base64 JPEG for vision models, or saves to file; configurable resolution (up to 1920×1080) |

### 3D Generation (Meshy)

Self-contained integration (`houdini_agent/meshy/`) wrapping the [Meshy](https://meshy.ai) generative-3D API. Network calls run on the app's background thread (never inside Houdini); the resulting GLB + PBR maps are imported into Houdini and wired into a Principled Shader on the main thread. Generation tools consume Meshy credits and are gated by **confirm mode**. Key via `MESHY_API_KEY` (env or `houdini_ai.ini`), or the in-app menu → **Meshy API Key…**.

| Tool | Description |
|------|-------------|
| `meshy_text_to_3d` | Text → textured 3D model (auto preview→refine), downloads GLB + PBR maps to cache; `count` for parallel variants |
| `meshy_image_to_3d` | Image (URL / data URI / local path / attached concept image) → textured 3D model |
| `meshy_text_to_image` | Text → N 2D concept/reference images in parallel (single `prompt`+`count` or a `prompts` array for distinct directions); pops a gallery (multi-select, editable prompt + regenerate, keep images or escalate selected to 3D) |
| `meshy_image_to_image` | **Image-to-image / 2D editing** — reference image(s) + prompt → a new edited image (style swap, background change, variation); auto-uses the user's most recently attached image when none is given; same interactive gallery (regenerate, second-pass edit, escalate to 3D) |
| `meshy_concept_to_3d` | Concept-driven, human-in-the-loop: generates N concept images in parallel → gallery card (multi-select + editable prompt + regenerate) → image-to-3d for the chosen concepts (native task chaining) |
| `meshy_retexture` | Re-texture an existing model with a PBR set from a text/image prompt — pairs with `export_node_to_glb` to retexture geometry already in the scene |
| `meshy_remesh` | Remesh / re-topologize (quad/triangle, target polycount) |
| `meshy_balance` | Query remaining Meshy credits (free) |
| `meshy_task_status` | Query progress of generations that were **moved to background** (free); no arg lists all, `op` targets one |
| `import_3d_asset` | Import a GLB/FBX/OBJ into `/obj` (File SOP) and build + assign a Principled Shader from the PBR maps |
| `export_node_to_glb` | Export a scene node's geometry to GLB (feeds `meshy_retexture`) |

The value is in the seam: Meshy generates the **seed asset**, Houdini procedurally **amplifies** it (scatter, copy-to-points, fracture, terrain). A live `MeshyCard` shows generation status; results land as an importable asset the agent chains into the scene.

**Interactive galleries** — `meshy_text_to_image`, `meshy_image_to_image`, and `meshy_concept_to_3d` pop a `ConceptGalleryCard` with phases `gen → pick → making3d → done`: multi-select the images you like, edit the prompt and regenerate, do a second-pass image-to-image edit on a selection, or escalate the chosen images to 3D — all human-in-the-loop.

**Background tasks** — any long Meshy generation can be **moved to the background** ("转入后台"). The agent loop continues while it runs; on completion the result is delivered back as a fresh message, and for galleries an interactive `ConceptGalleryCard` auto-pops (queued until the agent is idle) so you can still pick / edit / escalate. Use `meshy_task_status` to poll explicitly.

**Cloud asset library** — a side drawer (`LibraryContent.qml`) aggregates your Meshy generation history (text/image→3D, retexture, remesh) across pages with thumbnails; one click imports any asset into Houdini (downloads GLB + textures → `import_3d_asset`). The header shows account connection status and remaining credit balance.

### Code Execution

| Tool | Description |
|------|-------------|
| `execute_python` | Run Python code in the Houdini Python Shell (`hou` module available), with stop-event protection and 30s timeout |
| `execute_shell` | Run system shell commands (pip, git, ssh, scp, ffmpeg, etc.) with timeout, safety checks, and process tree kill protection |

### Web & Documentation

| Tool | Description |
|------|-------------|
| `web_search` | Search the web via Brave/DuckDuckGo (auto-fallback, cached) |
| `fetch_webpage` | Fetch and extract webpage content (paginated, encoding-aware) |
| `search_local_doc` | Search the local Houdini doc index (nodes, VEX functions, HOM classes) |
| `get_houdini_node_doc` | Get detailed node documentation (local help server → SideFX online → node type info) |

### Skills (Pre-built Analysis Scripts)

| Tool | Description |
|------|-------------|
| `run_skill` | Execute a named skill with parameters |
| `list_skills` | List all available skills |

### NetworkBox (Node Organization)

| Tool | Description |
|------|-------------|
| `create_network_box` | Create a NetworkBox (grouping frame) with semantic color presets (input/processing/deform/output/simulation/utility) and optionally include specified nodes |
| `add_nodes_to_box` | Add nodes to an existing NetworkBox with optional auto-fit |
| `list_network_boxes` | List all NetworkBoxes in a network with their contents and metadata |

### Node Layout

| Tool | Description |
|------|-------------|
| `layout_nodes` | Auto-layout nodes — supports `auto` (smart), `grid`, and `columns` (topological depth) strategies with adjustable spacing |
| `get_node_positions` | Get node positions (x, y coordinates and type) for layout verification or manual fine-tuning |

### Performance Profiling

| Tool | Description |
|------|-------------|
| `perf_start_profile` | Start Houdini perfMon profiling — optionally force-cook a node to trigger the full chain |
| `perf_stop_and_report` | Stop profiling and return a detailed cook-time / memory report (paginated) |

### Task Management

| Tool | Description |
|------|-------------|
| `add_todo` | Add a task to the Todo list |
| `update_todo` | Update task status (pending / in_progress / done / error) |

### Memory

| Tool | Description |
|------|-------------|
| `save_memory` | Create or update one memory file (name / description / type / content) and its `MEMORY.md` index line |
| `forget_memory` | Delete a memory file and its index line |
| `search_memory` | Keyword search over global + project memories |

### Plan Mode

| Tool | Description |
|------|-------------|
| `create_plan` | Create a structured execution plan with phases, steps, dependencies, risk assessment, and DAG flow diagram — displayed as an interactive card for user review and confirmation |
| `update_plan_step` | Update the status and result summary of a plan step during execution |
| `ask_question` | Ask the user a clarification question during the planning phase (with options and recommendations) |

## Skills System

Skills are pre-optimized Python scripts that run inside the Houdini environment for reliable geometry analysis. They are preferred over hand-written `execute_python` for common tasks. Skills are automatically registered in the `ToolRegistry` as `skill:xxx` tools. Users can also add custom skills via a **user skill directory** (configurable in settings).

| Skill | Description |
|-------|-------------|
| `analyze_geometry_attribs` | Attribute statistics (min/max/mean/std/NaN/Inf) for point/vertex/prim/detail |
| `analyze_normals` | Normal quality detection — NaN, zero-length, non-normalized, flipped faces |
| `get_bounding_info` | Bounding box, center, size, diagonal, volume, surface area, aspect ratio |
| `analyze_connectivity` | Connected components analysis (piece count, point/prim per piece) |
| `compare_attributes` | Diff attributes between two nodes (added/removed/type-changed) |
| `find_dead_nodes` | Find orphan and unused end-of-chain nodes |
| `trace_node_dependencies` | Trace upstream dependencies or downstream impacts |
| `find_attribute_references` | Find all nodes referencing a given attribute (VEX code, expressions, string params) |
| `analyze_cook_performance` | **New** — Network-wide cook-time ranking, geometry-inflation detection, error/warning nodes, bottleneck identification |

## Project Structure

```
Houdini-Agent/
├── launcher.py                      # Entry point — detects Houdini, routes to QML app (in-Houdini or standalone)
├── README.md / README_CN.md
├── VERSION                          # Semantic version file (e.g. 2.0.0)
├── HoudiniAgent.spec                # PyInstaller build spec (standalone app)
├── build_installer.ps1              # Inno Setup installer build
├── lib/                             # Bundled dependencies (requests, urllib3, certifi, tiktoken, …)
├── assets/                          # App icon (houdini-agent.ico) and brand assets
├── config/                          # Runtime config (auto-created, gitignored)
│   ├── houdini_ai.ini              # API keys & settings (incl. MESHY_API_KEY, telemetry opt-out, install id)
│   ├── plugins.json                # Plugin enable/disable state, tool disable list, plugin settings
│   └── user_rules.json             # User-defined context rules (UI rules)
├── cache/                           # Conversation cache, doc index, HIP previews
│   ├── plans/                      # Plan mode data files (plan_{session_id}.json)
│   └── meshy/                      # Downloaded GLB/PBR assets + telemetry spool
├── rules/                           # File-based user rules (*.md, *.txt auto-loaded)
├── plugins/                         # Community plugins directory (+ PLUGIN_DEV_GUIDE.md)
├── Doc/                             # Offline documentation (knowledge bases + nodes/vex/hom zip indexes)
├── shared/                          # Shared utilities (path & config helpers)
├── trainData/                       # Exported training data (JSONL)
├── deploy/                          # Deployment & backend
│   ├── remote_deploy.py            # Homepage / site deploy (paramiko)
│   ├── upload_installer.py         # Upload built installer to the download host
│   └── telemetry_server/           # Usage-telemetry backend (stdlib http.server + sqlite3)
│       ├── server.py               #   POST /api/telemetry, GET /api/telemetry/stats
│       ├── ha-telemetry.service    #   systemd unit
│       └── deploy_telemetry.py     #   deploy script
├── website/                         # Marketing homepage (houdini-agent.com)
└── houdini_agent/                   # Main module
    ├── ui_qml/                     # QML/Qt Quick front-end (Mono Editorial) — primary UI
    │   ├── controller.py          # Controller (QObject) — QML⇄backend bridge, drives the agent loop,
    │   │                          #   streams signals, Meshy galleries, background tasks, cloud library
    │   ├── agent_session.py       # In-Houdini session backend (wraps AIClient + HoudiniMCP)
    │   ├── bridge_session.py      # Standalone session backend (talks to Houdini via BridgeClient)
    │   ├── app.py                 # In-Houdini launcher (Houdini-parented QML window, hot-reload)
    │   ├── external_app.py        # Standalone double-click launcher (+ app/window icon)
    │   ├── host.py                # QQuickWidget factory; registers bundled editorial fonts
    │   ├── preview.py             # Dev QML preview (mock data, no Houdini)
    │   ├── qml/
    │   │   ├── Main.qml           # Root window — library drawer + chat column
    │   │   └── HAgent/            # Component library
    │   │       ├── Theme.qml      #   Mono Editorial palette / fonts / scale
    │   │       ├── ChatView.qml, MessageUser.qml, MessageAI.qml, Composer.qml, Header.qml,
    │   │       │   SessionTabs.qml, ContextBar.qml, StatusBar.qml
    │   │       ├── ProseBlock.qml, CodeBlock.qml, CodePreviewBlock.qml, ThinkingBlock.qml,
    │   │       │   TodoBlock.qml, ShellBlock.qml, ExecBlock.qml, NodeOpRow.qml, ImageBlock.qml
    │   │       ├── MeshyCard.qml, ConceptGalleryCard.qml      # Meshy progress + interactive gallery
    │   │       ├── LibraryContent.qml, ManagementPanel.qml    # Cloud library + plugin/rules/memory panel
    │   │       └── PlanCard.qml, PlanDag.qml, PlanStreamBlock.qml, AskQuestionCard.qml, ConfirmCard.qml, …
    │   └── fonts/                 # Fraunces / Newsreader / Space Mono
    ├── meshy/                      # Meshy 3D-generation integration (self-contained, self-registering)
    │   ├── client.py              # MeshyClient — REST (create/poll/download/balance/list_tasks)
    │   ├── config.py              # MESHY_API_KEY resolution + cache dir
    │   ├── schemas.py             # tool schemas + tool-name sets (NETWORK/INTERACTIVE/HOUDINI/CONFIRM)
    │   ├── network_ops.py         # background-thread orchestration (gen/retexture/remesh/library)
    │   ├── houdini_io.py          # main-thread import + Principled Shader + GLB export
    │   └── telemetry.py           # anonymous usage telemetry (spool + background upload, opt-out)
    ├── bridge/                     # Standalone⇄Houdini IPC
    │   ├── client.py              # BridgeClient — localhost socket client
    │   └── server.py              # bridge server (runs in Houdini, dispatches tools on main thread)
    ├── ui/                         # Legacy PySide widgets UI (fallback, HAGENT_UI=legacy)
    ├── core/                       # Legacy UI core (main_window / agent_runner / session_manager mixins)
    ├── main.py                     # Legacy module entry (fallback)
    ├── shelf_tool.py               # Houdini shelf tool integration
    ├── qt_compat.py                # PySide2/PySide6 compatibility layer
    ├── launcher/                   # Houdini discovery & launch (houdini_discovery.py)
    ├── houdini_package/            # Bridge package payload installed into Houdini's packages/
    ├── skills/                     # Pre-built analysis scripts (auto-registered as skill:xxx tools)
    └── utils/
        ├── ai_client.py           # AI API client (streaming, Function Calling, web search)
        ├── ai_client_*.py         # Provider / context / streaming / agent-loop mixins
        ├── doc_rag.py             # Local doc index (nodes/VEX/HOM O(1) lookup)
        ├── token_optimizer.py     # Token budget & compression (tiktoken-powered)
        ├── ultra_optimizer.py     # System prompt & tool definition optimizer
        ├── updater.py             # Auto-updater (GitHub Releases, ETag caching, notification)
        ├── plan_manager.py        # Plan mode data model & persistence
        ├── hooks.py               # Plugin hook system (HookManager, PluginContext, PluginLoader)
        ├── tool_registry.py       # Unified ToolRegistry — core/skill/plugin/user tools
        ├── rules_manager.py       # User Rules manager (UI + file rules, prompt injection)
        └── mcp/                   # Houdini MCP layer
            ├── client.py          # Tool executor (node ops, shell, skills dispatch, ToolRegistry fallback)
            ├── tools/             # Tool handlers (node_ops / param_ops / exec_ops / doc_ops / inspect)
            ├── node_inputs.json   # Pre-cached input port info (210+ nodes)
            └── server.py / settings.py / logger.py
```

## Quick Start

### Requirements

- **Houdini 20.5+** (or 21+)
- **Windows / macOS / Linux**
- **Self-contained runtime** — the standalone app bundles Python and PySide6; no Python install, no pip

### Install & launch

Houdini Agent is now a **standalone desktop app** that connects to a running Houdini over a **bridge** (it no longer runs inside the Houdini process).

1. Download the prebuilt Houdini Agent from [GitHub Releases](https://github.com/Kazama-Suichiku/Houdini-Agent/releases/latest), unzip and run it.
2. The app auto-detects local Houdini (20.5+), installs the **bridge package** into Houdini's `packages/` directory, and offers "Open Houdini".
3. Houdini auto-starts a **bridge server** on launch; the app connects via its **bridge client** automatically.
4. Click **"API Key…"** in-app to save locally, or set an environment variable (below).

All `hou.*` calls run on Houdini's main thread over the bridge, keeping things thread-safe.

> **Advanced / developers** — you can still run it inside Houdini directly (embedded UI):
> ```python
> import sys
> sys.path.insert(0, r"C:\path\to\Houdini-Agent")
> import launcher
> launcher.show_tool()
> ```
> Or build the standalone app yourself with `build_houdini_agent_exe.ps1` (PyInstaller).

### Configure API Keys

**Option A: Environment Variables (recommended)**

   ```powershell
   # DeepSeek
[Environment]::SetEnvironmentVariable('DEEPSEEK_API_KEY', 'sk-xxx', 'User')
   
# GLM (Zhipu AI)
[Environment]::SetEnvironmentVariable('GLM_API_KEY', 'xxx.xxx', 'User')
   
   # OpenAI
[Environment]::SetEnvironmentVariable('OPENAI_API_KEY', 'sk-xxx', 'User')

# Duojie (relay)
[Environment]::SetEnvironmentVariable('DUOJIE_API_KEY', 'xxx', 'User')
```

**Option B: In-app settings**

Click the "Set API Key…" button and check "Save to local config".

## Architecture

### Agent Loop Flow

```
┌─────────────────────────────────────────────────────────┐
│  User sends message                                      │
│  ↓                                                       │
│  System prompt + conversation history + RAG docs         │
│  ↓                                                       │
│  AI model (streaming) → thinking + tool_calls            │
│  ↓                                                       │
│  Tool executor dispatches each tool:                     │
│    - Houdini tools → main thread (Qt BlockingQueued)     │
│    - Shell / web / doc → background thread (non-blocking)│
│  ↓                                                       │
│  Tool results → fed back to AI as tool messages          │
│  ↓                                                       │
│  AI continues (may call more tools or produce final text)│
│  ↓                                                       │
│  Loop until AI finishes or max iterations reached        │
└─────────────────────────────────────────────────────────┘
```

### QML Front-end Architecture

The UI is **QML/Qt Quick** driven by a thin Python layer. The agent loop runs on a background thread; Houdini calls are marshalled back to the Qt main thread.

| Component | Module | Responsibility |
|-----------|--------|---------------|
| `Controller` | `ui_qml/controller.py` | Central `QObject` exposed to QML — owns UI state, drives the agent loop, streams callbacks as Qt signals (`_sigThink`, `_sigContent`, `_sigToolCall`, `_sigToolResult`, `_sigNodeOp`, `_sigPlan`, `_sigMeshyProgress`, `_sigConcept`, `_sigLibrary`, `_sigShowBgGallery`, …), and orchestrates Meshy galleries, background tasks, and the cloud library |
| `ChatModel` | `ui_qml/controller.py` | `QAbstractListModel` of chat rows (user / ai / plan) consumed by `ChatView.qml` |
| `AgentSession` | `ui_qml/agent_session.py` | UI-agnostic backend wrapping `AIClient` + `HoudiniMCP`; one `run()` drives `agent_loop_auto()` with caller callbacks (in-Houdini mode) |
| `BridgeAgentSession` | `ui_qml/bridge_session.py` | Standalone backend — same interface, but routes `hou.*` tool calls through `BridgeClient` to a running Houdini |
| `host.py` / `app.py` / `external_app.py` | `ui_qml/` | QQuickWidget host (registers fonts), in-Houdini launcher, and standalone launcher respectively |

QML components live in `ui_qml/qml/HAgent/`; `Theme.qml` centralizes the Mono Editorial palette, fonts, and scale.

### Bridge (Standalone ⇄ Houdini)

Since v2.0 the app runs **outside** the Houdini process and talks to it over a small localhost socket bridge:

- **`bridge/server.py`** — runs inside Houdini (auto-started by the installed bridge package). Receives JSON-lines requests and dispatches `execute_tool` calls onto Houdini's **main thread**, auto-registering the Meshy Houdini handlers (`import_3d_asset`, `export_node_to_glb`).
- **`bridge/client.py`** — `BridgeClient` used by the standalone app: `execute_tool(name, args)`, scene context, and undo, all over the bridge port.

This keeps all `hou.*` access main-thread-safe while letting the UI live in its own process (so the app can launch, detect, and even start Houdini for you).

### Usage Telemetry (anonymous, opt-out)

To measure how much Meshy usage flows through Houdini Agent, each **successful** billable Meshy task records an anonymous event (`meshy/telemetry.py`):

- **What** — random install id (UUID in `houdini_ai.ini`), timestamp, app version, task kind, task id, AI model, mode, **credits consumed**, and the prompt. No account or personal identity.
- **How** — events are written to a local JSONL spool under `cache/meshy/`, then a background thread batches and POSTs them (with exponential backoff) to `https://houdini-agent.com/api/telemetry`. Offline events survive restarts and upload later; dedup is by event id.
- **Opt-out** — set `HAGENT_TELEMETRY_OFF=1` or `telemetry_optout` in `houdini_ai.ini`. The backend (`deploy/telemetry_server/`) is pure-stdlib `http.server` + `sqlite3` behind nginx, exposing `POST /api/telemetry` and `GET /api/telemetry/stats`.

### Plan Mode

Plan mode enables the AI to tackle complex tasks through a structured three-phase workflow:

1. **Deep Research** — Read-only scene investigation using query tools
2. **Clarify Requirements** — Interactive Q&A with the user via `ask_question` when ambiguity exists
3. **Structured Plan** — Generate an engineering-grade execution plan with phases, steps, dependencies, risk assessment, and estimated operations

The plan is displayed as an interactive `PlanViewer` card with a DAG flow diagram. The user can review each step's details, approve/reject the plan, and monitor execution progress. Plan data is persisted to `cache/plans/plan_{session_id}.json`.

### Memory


| Piece | Description |
|-------|-------------|
| `core/instructions.py` | Instruction files (CLAUDE.md-style): enabled UI rules + `<base>/HOUDINI_AGENT.md` + `<base>/rules/*.md`, then every `HOUDINI_AGENT.md` / `.houdini_agent/HOUDINI_AGENT.md` / `HOUDINI_AGENT.local.md` / `.houdini_agent/rules/*.md` from the filesystem root down to the .hip folder (`AGENTS.md` when no HOUDINI_AGENT.md exists). `@path` imports up to 4 hops; HTML comments stripped. |
| `core/memory_files.py` | Auto memory: one fact per `.md` file (frontmatter `name` / `description` / `metadata.type` = user, feedback, project, reference) plus a `MEMORY.md` index. Global dir `<base>/memory/`, project dir `<base>/projects/<key>/memory/`. |
| `core/app_tools/memory_tools.py` | `save_memory` / `forget_memory` / `search_memory`; the model may also edit memory files directly with the file tools (no confirm prompt inside memory dirs). |

`<base>` is `%LOCALAPPDATA%/HoudiniAgent`. Each turn the instructions and the first 200 lines / 25KB of each `MEMORY.md` go into the system context (re-read from disk, so they survive compaction); the bodies of the few memories most relevant to the user's message are attached as background for that turn. Subagents get the instructions but not the auto memory. Memory is on by default (Settings › Memory).

### Plugin System

The agent supports external community extensions via a plugin architecture:

- **HookManager** (singleton) — manages event registration and dispatch with priority ordering
- **PluginLoader** — scans the `plugins/` directory for `.py` files, auto-loads enabled plugins
- **PluginContext** — API object passed to each plugin's `register(ctx)` function, providing:
  - `ctx.on(event, callback)` — register event hooks
  - `ctx.register_tool(name, description, schema, handler)` — register custom AI-callable tools
  - `ctx.register_button(icon, tooltip, callback)` — add toolbar buttons
  - `ctx.insert_chat_card(widget)` — insert custom UI into the chat area
  - `ctx.get_setting(key)` / `ctx.set_setting(key, value)` — persistent per-plugin settings
- **Decorator API** — `@hook`, `@tool`, `@ui_button` decorators for declarative plugin development
- **7 hook events**: `on_before_request`, `on_after_response`, `on_before_tool`, `on_after_tool`, `on_content_chunk`, `on_session_start`, `on_session_end`
- **Plugin Manager UI** — tabbed dialog (Plugins / Tools / Skills) for enabling/disabling plugins, managing tool visibility, configuring user skill directories, and editing plugin settings

Plugins are managed via `config/plugins.json`. See `plugins/PLUGIN_DEV_GUIDE.md` for development documentation.

### ToolRegistry

A centralized tool management system that unifies three capability sources:

| Source | Description |
|--------|-------------|
| **Core** | Built-in Houdini tools (40+), dispatched by MCP Client |
| **Skill** | Pre-built analysis scripts, auto-registered as `skill:xxx` |
| **Plugin** | Community plugin tools, registered via `PluginContext.register_tool()` |

Key features:
- **Mode-based access control** — tools are tagged with allowed modes (`agent`, `ask`, `plan_planning`, `plan_executing`); mode guards automatically filter tool availability
- **Tag classification** — tools auto-tagged as `readonly`, `geometry`, `network`, `system`, `docs`, `skill`, `task`, `plugin` for fine-grained filtering
- **Enable/disable** — individual tools can be toggled on/off via the Plugin Manager UI; state persisted to `config/plugins.json`
- **User skill directory** — users can point to a custom directory of skill scripts, which are auto-loaded and registered
- **Thread-safe** — all registration/query operations are lock-protected

### User Rules (Custom Context)

Similar to Cursor Rules, users can define persistent context that is automatically injected into every AI request:

- **UI Rules** — created and managed via the Rules Editor dialog; stored in `config/user_rules.json`; individually enable/disable
- **File Rules** — `.md` and `.txt` files placed in the `rules/` directory are auto-loaded (files starting with `_` are treated as drafts and excluded)
- **Prompt injection** — all enabled rules are merged and wrapped in `<user_rules>` tags, injected into the system prompt
- The Rules Editor lives in the in-app management panel (`ManagementPanel.qml`), with a list/editor split layout and empty-state guidance

### Context Management

- **Native tool message chain**: `assistant(tool_calls)` → `tool(result)` messages are passed directly to the model, preserving structured information
- **Strict user/assistant alternation**: Ensures API compatibility across providers
- **Round-based trimming**: Conversations are split into rounds (by user messages); when token budget is exceeded, older rounds' tool results are compressed first, then entire rounds are removed
- **Never truncate user/assistant**: Only `tool` result content is compressed or removed
- **Automatic RAG injection**: Relevant node/VEX/HOM documentation is automatically retrieved based on the user's query
- **Duplicate call dedup**: Identical query-tool calls within the same agent turn are deduplicated to save tokens

### Thread Safety

- Houdini node operations **must** run on the Qt main thread — dispatched via `BlockingQueuedConnection`
- Non-Houdini tools (shell, web search, doc lookup) run directly in the **background thread** to keep the UI responsive
- All UI updates use Qt signals for thread-safe cross-thread communication
- **macOS crash prevention** — removed dangerous `QApplication.processEvents()` from `BlockingQueuedConnection` slots to prevent reentrant crashes; main-thread assertions added for debugging
- Tool execution timeout set to 60 seconds to accommodate long-running operations

### Token Counting & Cost Estimation

- **tiktoken integration** — accurate token counting when available, with improved fallback estimation
- **Multimodal token estimation** — images are estimated at ~765 tokens each (low-res mode) for accurate budget tracking
- **Per-model pricing** — estimated costs based on each provider's published pricing (input/output/cache rates)
- **Reasoning token tracking** — separate count for reasoning/thinking tokens (DeepSeek-R1, GLM-4.7, etc.)
- **Multi-provider cache parsing** — unified handling of cache hit/miss metrics across DeepSeek, OpenAI, Anthropic, and Factory/Duojie relay formats
- **Token Analytics Panel** — detailed breakdown per request: input, output, reasoning, cache, latency, and cost

### Smart Error Recovery

- **Parameter hints**: When `set_node_parameter` fails, the error message includes similar parameter names or a list of available parameters to help the AI self-correct
- **Doc-check suggestions**: When node creation or parameter setting fails, the error suggests querying documentation (`search_node_types`, `get_houdini_node_doc`, `get_node_parameters`) before retrying blindly
- **Connection retry**: Transient network errors (chunk decoding, connection drops) are automatically retried with exponential backoff

### Internationalization (i18n)

- **Bilingual support** — full Chinese/English interface with `tr()` translation function
- **Dynamic switching** — change language from the settings menu; all UI elements, tooltips, and system prompts update instantly
- **Persistent preference** — language choice saved via `QSettings` and restored on startup
- **System prompt adaptation** — AI reply language enforced via system prompt rules that adapt to the selected UI language

### Local Documentation Index

The `doc_rag.py` module provides O(1) lookup from bundled ZIP archives:

- **nodes.zip** — Node documentation (type, description, parameters) for all SOP/OBJ/DOP/VOP/COP nodes
- **vex.zip** — VEX function signatures and descriptions
- **hom.zip** — HOM (Houdini Object Model) class and method docs
- **Doc/*.txt** — Knowledge base articles on Houdini programming

Relevant docs are automatically injected into the system prompt based on the user's query.

## Usage Examples

**Create a scatter setup:**
```
User: Create a box, scatter 500 points on it, and copy small spheres to the points.
Agent: [add_todo: plan 4 steps]
       [create_nodes_batch: box → scatter → sphere → copytopoints]
       [set_node_parameter: scatter npts=500, sphere radius=0.05]
       [connect_nodes: ...]
       [verify_and_summarize]
Done. Created box1 → scatter1 → copytopoints1 with a sphere template. 500 points, radius 0.05.
```

**Analyze geometry attributes:**
```
User: What attributes does /obj/geo1/OUT have?
Agent: [run_skill: analyze_geometry_attribs, node_path=/obj/geo1/OUT]
The node has 5 point attributes: P(vector3), N(vector3), Cd(vector3), pscale(float), id(int). ...
```

**Search and apply from documentation:**
```
User: How do I use the heightfield noise node?
Agent: [search_local_doc: heightfield noise]
       [get_houdini_node_doc: heightfield_noise]
       [web_search: "SideFX Houdini heightfield noise parameters"]
Based on the documentation, heightfield_noise requires a HeightField input. ...
```

**Execute shell commands:**
```
User: Install numpy for Houdini's Python.
Agent: [execute_shell: "C:/Program Files/Side Effects Software/Houdini 21.0/bin/hython.exe" -m pip install numpy]
Successfully installed numpy-1.26.4.
```

**Run VEX code:**
```
User: Add random colors to all points.
Agent: [create_wrangle_node: vex_code="@Cd = set(rand(@ptnum), rand(@ptnum*13.37), rand(@ptnum*7.13));"]
Created attribwrangle1 with random Cd attribute on all points.
```

## Troubleshooting

### API Connection Issues
- Use the "Test Connection" button to diagnose
- Check that your API key is correct
- Verify network access to the API endpoint

### Agent Not Calling Tools
- Ensure the selected provider supports Function Calling
- DeepSeek, GLM-4.7, OpenAI, Duojie (Claude) and OpenRouter all support tool calling
- A custom endpoint must point at a model with tool-calling support

### Node Operations Fail
- Confirm you are running inside Houdini (not standalone Python)
- Check that node paths are absolute (e.g. `/obj/geo1/box1`)
- Review the tool execution result for specific error messages

### UI Freezing
- Non-Houdini tools (shell, web) should run in the background thread
- If the UI freezes during shell commands, update to the latest version

### Updating
- Click the **Update** button in the toolbar to check for new versions
- The plugin checks GitHub on startup (silently) and shows an **update notification banner** above the input area if a new version is available
- One-click "Update Now" from the banner or toolbar button
- Updates preserve your `config/`, `cache/`, `trainData/`, `plugins/`, and `rules/` directories
- After updating, the plugin restarts automatically

## Version History

- **v2.0.1** — **In-place update now lands on the new QML UI**: Fixed "updated to 2.0 but still see the old UI". The legacy in-Houdini auto-updater (1.5.x) restarts via `houdini_agent.main.show_tool()`, which in 2.0.0 was the legacy PySide entry — so users who auto-updated in place stayed on the old UI. `main.show_tool()` now forwards to the embedded QML UI by default (`HAGENT_UI=legacy` to opt back); website downloads remain the standalone installer (different launch path). Also fixed the updater reporting "current version 0.0.0" when frozen (robust VERSION lookup), plus the offline pytest suite + CI.
- **v2.0.0** — **Standalone app + QML rewrite + Meshy suite**: Houdini Agent becomes a **standalone desktop app** that connects to a running Houdini over a new **socket bridge** (`bridge/client.py` + `bridge/server.py`) — no longer embedded in the Houdini process; all `hou.*` calls stay main-thread-safe. The entire front-end was **rewritten in QML/Qt Quick** (`houdini_agent/ui_qml/`) with a Mono Editorial design, a slim `Controller` (QObject) driving the agent loop and streaming state to a modular QML component library, plus a `ChatModel` (`QAbstractListModel`). **Meshy suite expanded** to 11 tools — added `meshy_text_to_image` (parallel concept galleries, single/multi-direction), `meshy_image_to_image` (2D image-to-image / second-pass editing, auto-uses the attached image), and `meshy_task_status` (poll backgrounded tasks); all interactive tools pop a `ConceptGalleryCard` (multi-select, editable prompt, regenerate, escalate-to-3D). **Background tasks** — any long generation can be moved to the background; the result is auto-delivered as a fresh message and galleries auto-pop when the agent goes idle. **Cloud asset library** — a side drawer aggregating your Meshy generation history with thumbnails and one-click import, plus account/credit-balance display. **Anonymous usage telemetry** (opt-out) records per-task credit consumption to a pure-stdlib backend (`deploy/telemetry_server/`). New branded app/installer icon; PyInstaller + Inno Setup packaging.
- **v1.6.0** — **Meshy 3D generation integration**: New self-contained `houdini_agent/meshy/` package adding text/image→3D, retexture, and remesh via the Meshy API, plus `import_3d_asset` (GLB import + auto Principled Shader from PBR maps) and `export_node_to_glb`. Network calls run app-side on the background thread; Houdini I/O runs on the main thread (in-process or over the bridge). Generation tools consume credits and are gated by confirm mode. Tools self-register via `ToolRegistry` handlers — core files (`agent_session`/`bridge_session`/`controller`/`bridge.server`) carry only minimal reference hooks. New `MeshyCard` QML block streams live generation progress; in-app key entry via ⋯ → Meshy API Key… (`MESHY_API_KEY`).
- **v1.5.5** — **DeepSeek V4 API adaptation + JSON Output**: New `deepseek-v4-flash` / `deepseek-v4-pro` models with explicit `thinking` parameter and `reasoning_effort` support. Old models (`deepseek-chat` / `deepseek-reasoner`) retained for compatibility (deprecated 2026/07/24). Default model migrated to `deepseek-v4-flash`. `chat_stream()` / `chat()` gain `response_format` parameter; reflection module uses `json_object` mode for reliable JSON output. V4 model pricing, context limits, and feature configs added.
- **v1.5.4** — **Long-term memory global toggle**: Added enable/disable switch for the entire memory system. Multiple fixes.
- **v1.5.3** — **Memory Manager dialog**: New `MemoryManagerDialog` UI for browsing, editing, deleting, and exporting semantic memories. `/memories` command support.
- **v1.5.2** — **Progress UX & banner release notes**: Updated progress indicators and update notification banner content.
- **v1.5.1** — **Wrangle run_over fix**: Fixed wrangle `class` (run_over) mapping to match Houdini parameter menu values.
- **v1.5.0** — **Custom provider + capture_viewport**: New **Custom Model** provider — user-configurable URL, API Key, model name, context limit, vision & Function Calling support; works with any OpenAI-compatible endpoint (LM Studio, vLLM, etc.). New `capture_viewport` tool for visual verification — screenshots the 3D viewport as base64 JPEG for vision models, or saves to file for non-vision models. `execute_python` gains stop-event protection and 30s timeout. Intent-based tool filtering removed in Agent mode.
- **v1.4.3** — **Cook deadlock prevention**: Fixed cook-induced deadlock during agent tool execution by deferring Houdini scene evaluation.
- **v1.4.2** — **MCP client typing fix**: Minor type annotation fix in MCP client module.
- **v1.4.0** — **OpenRouter provider**: New OpenRouter integration with 16 models spanning Claude, GPT, Gemini, DeepSeek, Grok, Llama, Qwen, Mistral via single API key. Skill parameter type `float` mapped to JSON Schema `number`. Various stability fixes.
- **v1.3.4** — **ToolRegistry & plugin system overhaul**: New centralized `ToolRegistry` singleton unifying core tools, skills, and plugin tools with mode-based access control (`agent`/`ask`/`plan_planning`/`plan_executing`) and tag classification (`readonly`/`geometry`/`network`/`system`/`docs`/`skill`/`task`/`plugin`). Skills auto-registered as `skill:xxx` tools. User skill directory support (configurable in settings). Plugin Manager refactored to 3-tab UI (Plugins/Tools/Skills) with per-tool enable/disable toggles. Decorator API (`@hook`/`@tool`/`@ui_button`) now properly applied via `_apply_decorators`. MCP Client fallback dispatch to ToolRegistry for `skill:xxx` tools. Mode-based safety guards in `_execute_tool_with_todo` migrated to `ToolRegistry.is_tool_allowed_in_mode()`. macOS thread safety fix: removed `processEvents()` from `BlockingQueuedConnection` slot preventing reentrant crashes; added main-thread assertion; increased tool timeout to 60s. Rules Editor UI redesigned with `QStackedWidget` for empty/editor states, warm khaki theme, and polished layout.
- **v1.3.3** — **Plugin & IME fixes**: Fixed Plugin Manager "Open Plugins Folder" button (`import os` missing). Comprehensive PySide2 IME fix for macOS Chinese input — overrode `inputMethodQuery` to provide cursor rectangle/surrounding text/position to macOS NSTextInputClient; set `StrongFocus` policy and `ImhNone` hints; enhanced `focusInEvent` to force IME reactivation; added `commitString` fallback in `inputMethodEvent`. Warm khaki theme applied to Plugin Manager and Rules Editor dialogs (previously cold blue/gray). Added `PLUGIN_DEV_GUIDE.md` plugin development documentation.
- **v1.3.2** — **User Rules system**: Cursor-like custom context rules — UI rules via Rules Editor dialog (create/edit/delete/enable/disable, stored in `config/user_rules.json`) + file rules from `rules/` directory (`.md`/`.txt` auto-loaded). All enabled rules merged and injected as `<user_rules>` into system prompt. Rules integrated into system prompt construction pipeline.
- **v1.3.1** — **Plugin Hook System**: External community extension architecture — `HookManager` singleton with event registration/dispatch (7 events: before/after request, tool, content, session), `PluginLoader` scanning `plugins/` directory, `PluginContext` API (hooks, tools, buttons, settings, chat cards), external tool registration (AI Function Calling), `PluginManagerDialog` with enable/disable/reload/settings UI, `PluginSettingsPage` with auto-generated forms from schema, decorator API (`@hook`/`@tool`/`@ui_button`), example plugin template, glassmorphism styles, i18n support.
- **v1.3.0** — **Plan mode auto-resume**: Fixed AI prematurely terminating Plan execution. Added `on_plan_incomplete` callback in `agent_loop_stream` — when AI returns pure text but plan has pending steps, injects a "resume" user message with latest plan progress, forcing continuation. Enhanced Plan execution prompt with strict "never stop early" discipline. `update_plan_step` returns richer progress summary (e.g. "3/10 steps completed"). Max 3 resume attempts per session to prevent infinite loops.
- **v1.2.9** — **Update notification & Plan DAG fix**: New `UpdateNotificationBanner` widget — lightweight banner above input area (not in chat flow) with "Update Now" and dismiss buttons. Plan mode DAG architecture diagram now displays fully without height cap (removed 400px `setFixedHeight` limit).
- **v1.2.8** — **Undo snapshot fix**: Fixed container node undo — child nodes now fully restored by calling `createNode` with `run_init_scripts=False` and `load_contents=False`, then recursively restoring children from snapshot. Fixed "Undo All" creating duplicate nodes — removed redundant double-execution in `_undo_all_ops`.
- **v1.2.7** — **PySide2 IME support**: Enabled Chinese input method in `ChatInput` — explicitly set `WA_InputMethodEnabled`, track IME composing state via `_ime_composing` flag, prevent `keyPressEvent` from intercepting IME candidate confirmation.
- **v1.2.6** — **Streaming content fix**: Fixed multi-turn agent loop content sticking together — preserved newline-only chunks in streaming pipeline, auto-injected `\n\n` separators between AI iterations.
- **v1.2.5** — **README & Release update**: Comprehensive README overhaul — documented Plan mode (3 tools: `create_plan`, `update_plan_step`, `ask_question`; interactive PlanViewer with DAG flow diagram), brain-inspired long-term memory system (5 modules: memory store, embedding, reward engine, reflection, growth tracker), bilingual i18n system, updated tool count to 38+, expanded Duojie model list (13 models including Claude, Gemini, GLM, Kimi, MiniMax, Qwen), updated project structure with all new files, and added architecture sections for Plan Mode, Memory System, and i18n.
- **v1.2.4** — **Modern UI: warm khaki theme & compact layout**: Visual refresh — CursorTheme palette shifted to warm khaki tones with pill-style toggles. Header and input area redesigned for compact single-line layout. Provider/model selectors, Web/Think toggles, and overflow menu consolidated into one row. Hidden buttons moved to overflow menu for cleaner appearance.
- **v1.2.3** — **Bilingual i18n system & temperature tuning**: Full internationalization — `i18n.py` module with `tr()` function, 800+ translation entries for Chinese and English. Language toggle in overflow menu with instant UI retranslation (header, input area, session tabs, system prompts). Persistent language preference via QSettings. Temperature parameter tuning for different providers and models.
- **v1.2.2** — **Anthropic Messages protocol adapter & Think switch**: Full Anthropic Messages API compatibility layer for Duojie models (GLM-4.7, GLM-5) — complete message format conversion (system extraction, multimodal images, tool_use/tool_result blocks, strict role alternation), tool definition conversion (OpenAI function → Anthropic input_schema), streaming SSE parser with thinking/text/tool_use delta handling, and non-streaming fallback. New `DUOJIE_ANTHROPIC_API_URL` endpoint and `_DUOJIE_ANTHROPIC_MODELS` registry for automatic protocol routing. **Think switch actually works**: `_think_enabled` flag now controls whether `<think>` block content and native `reasoning_content` are displayed — when Think toggle is off, thinking content is silently discarded instead of being shown. Applies to both XML `<think>` tag parsing and native reasoning fields (`reasoning_content`, `thinking_content`, `reasoning`). **Thinking field unification**: OpenAI protocol branch now checks 3 possible field names for thinking content across different providers. **New models**: `glm-4.7`, `glm-5` added to Duojie provider with 200K context and prompt caching support.
- **v1.2.1** — **Streaming VEX code preview**: New Cursor Apply-style real-time code preview — when AI writes VEX code via `create_wrangle_node` or `set_node_parameter`, a `StreamingCodePreview` widget shows the code being written character-by-character before execution. Built on a new `tool_args_delta` SSE event that broadcasts tool_call argument increments during streaming. Includes partial JSON parser to extract VEX code from incomplete JSON strings. Preview auto-dismissed when tool execution completes and replaced by `ParamDiffWidget`. **AIResponse height fix**: `_auto_resize_content` now counts visual lines via `block.layout().lineCount()` instead of `doc.size().height()`, fixing stale height during streaming. **ParamDiffWidget collapse redesign**: Multi-line diffs default to collapsed with 120px preview window (QScrollArea) instead of fully hidden — users see a preview without clicking.
- **v1.2.0** — **Glassmorphism UI overhaul**: Complete visual redesign — `CursorTheme` palette shifted from VS Code gray (`#1e1e1e`) to deep blue-black (`#0f1019`) with `rgba()` translucent borders and more vibrant accent colors. **AuroraBar**: New streaming animation widget — a 3px silver-white flowing gradient bar on the left side of AI responses during generation, freezing to faint silver on completion. **Input glow**: Sine-wave breathing border animation on the input field while AI is running. **Glass panel shadows**: `QGraphicsDropShadowEffect` on header and input panels for depth. **Agent/Ask mode dropdown**: Replaced dual-checkbox mutual exclusion with a `QComboBox` placed left of the input field, with dynamic color theming via QSS property selectors. **SimpleMarkdown color adaptation**: All inline HTML colors in headings, tables, links, lists, blockquotes updated to match the new blue-black palette. **QSS template rewrite**: 599 insertions / 500 deletions in `style_template.qss` for full theme adaptation.
- **v1.1.4** — **Centralized QSS theme system & font scaling**: Major UI architecture refactor — all inline `setStyleSheet()` calls across 7 files replaced with `setObjectName()` selectors, now controlled by a single `style_template.qss` (1497 lines). New `ThemeEngine` manages QSS template rendering with font-size scaling tokens (`{FS_BODY}`, `{FS_SM}`, etc.). **Font zoom**: `Ctrl+=`/`Ctrl+-` to zoom in/out, `Ctrl+0` to reset, plus "Aa" button in header opens `FontSettingsDialog` with real-time slider preview. Scale preference persisted via `QSettings`. **Dynamic state styling**: Context label, key status, optimize button use QSS property selectors (`[state="warning"]`, `[state="critical"]`) instead of runtime `setStyleSheet` calls. **CursorTheme cleanup**: Removed direct `CursorTheme` imports from `main_window.py`, `session_manager.py`, `chat_view.py` — styles now fully QSS-driven.
- **v1.1.3** — **Updater ETag caching**: Auto-updater now uses HTTP ETag conditional requests — 304 responses don't count against GitHub API rate limits. New `cache/update_cache.json` stores ETag and release data. On 403 rate-limit or network errors, gracefully degrades to cached release data instead of failing. Better version parsing error handling. Removed premature `theme.py` (design tokens not yet integrated).
- **v1.1.2** — **Node layout tools**: New `layout_nodes` tool with 3 strategies — `auto` (smart, uses NetworkEditor.layoutNodes or moveToGoodPosition), `grid` (fixed-width grid arrangement), `columns` (topological depth-based column layout with adjustable spacing). New `get_node_positions` for querying node coordinates. **Layout workflow rule**: System prompt enforces execution order: create nodes → connect → verify_and_summarize → layout_nodes → create_network_box (layout must happen before NetworkBox because fitAroundContents depends on node positions). **Widget flash fix**: `CollapsibleSection` and `ParamDiffWidget` now call `setVisible` after `addWidget` to prevent parentless widget flash-as-window artifacts.
- **v1.1.1** — **English system prompt & bare node name auto-resolution**: System prompt fully rewritten in English for better multi-model compatibility (Chinese reply enforced via `CRITICAL: You MUST reply in Simplified Chinese`). **Bare node name auto-resolution**: New `_resolve_bare_node_names()` post-processor automatically replaces bare node names (e.g. `box1`) in AI replies with full absolute paths (e.g. `/obj/geo1/box1`) using a session-level node path map collected from tool results. Safety rules: only replaces names ending with digits, only when unique path mapping exists, skips code blocks, skips existing path components. **Labs catalog English labels**: Category names in `doc_rag.py` switched to English. **NetworkBox grouping threshold**: Raised to 6+ nodes per box; smaller groups are left ungrouped to reduce clutter.
- **v1.1.0** — **Performance profiling & expanded knowledge**: New `perf_start_profile` / `perf_stop_and_report` tools for precise Houdini perfMon-based cook-time and memory profiling. New `analyze_cook_performance` skill for quick network-wide cook-time ranking and bottleneck detection without perfMon. **Expanded knowledge bases**: 5 new domain-specific knowledge bases — SideFX Labs (301KB, with auto-injected node catalog in system prompt), HeightFields/Terrain (249KB), Copernicus/COP (87KB), MPM solver (91KB), Machine Learning (53KB); knowledge trigger keywords extended from VEX-only to all domains. **Labs catalog injection**: System prompt dynamically injects a categorized Labs node directory so the AI proactively recommends Labs tools for game dev, texture baking, terrain, procedural generation, etc. **Universal node-change detection**: `execute_python`, `run_skill`, `copy_node`, and other mutation tools now take before/after network snapshots to auto-generate checkpoint labels and undo entries — previously only `create_node` / `set_node_parameter` had this. **Connection port labels**: `get_network_structure` and all connection displays now show `input_label` (e.g. `First Input(0)`) alongside the index for clearer data-flow understanding. **Thinking section always expanded**: `ThinkingSection` defaults to expanded and stays open after finalization (user preference). **Obstacle collaboration rules**: System prompt now explicitly forbids the AI from abandoning a plan when encountering obstacles — instead it must pause, describe the blocker clearly, and request specific user action. **Performance optimization guidelines**: System prompt includes 6 common optimization strategies (cache nodes, avoid time-dependent expressions, VEX over Python SOP, reduce scatter counts, packed primitives, for-each loop audit). **Pending ops cleanup**: Chat clear now properly resets the batch operations bar and pending ops list.
- **v1.0.5** — **PySide2/PySide6 compatibility**: Unified `qt_compat.py` layer auto-detects PySide version; all modules import from this single source. `invoke_on_main()` helper abstracts `QMetaObject.invokeMethod`+`Q_ARG` (PySide6) vs `QTimer.singleShot` (PySide2). Supports Houdini 20.5 (PySide2) through Houdini 21+ (PySide6). **Streaming performance fix**: `AIResponse.content_label` switched from `QLabel.setText` (O(n) full re-render) to `QPlainTextEdit.insertPlainText` (O(1) incremental append) — eliminates long-reply streaming stutter. Dynamic height auto-resize via `contentsChanged` signal. Buffer flush threshold raised to 200 chars / 250ms. **Image content stripping**: New `_strip_image_content()` in `AIClient` strips base64 `image_url` from older messages to prevent 413 context overflow; integrated into `_progressive_trim` (level-aware: keeps 2→1→0 recent images) and `agent_loop_auto`/`agent_loop_json_mode` (pre-strip for non-vision models). **Cursor-style image lifecycle**: Only the current round's user message retains images for vision models; all older rounds are automatically stripped to plain text. **@-mention keyboard navigation**: Up/Down arrows navigate the completer list; Enter/Tab select; Escape closes; mouse click and focus-out auto-dismiss the popup. **Token Analytics**: Records now displayed newest-first (reversed order). **DeepSeek context limit**: Updated from 64K→128K for both `deepseek-chat` and `deepseek-reasoner`. **Wrangle class mapping**: System prompt now documents run_over class integer values (0=Detail, 1=Primitives, 2=Points, 3=Vertices, 4=Numbers) for `set_node_parameter`. **Progressive trim tuning**: Level 2 keeps 3 rounds (was 5); level 3 keeps 2 rounds (was 3); `isinstance(c, str)` guard prevents crashing on multimodal tool content.
- **v1.0.4** — **Mixin architecture**: `ai_tab.py` decomposed into 5 focused Mixin modules (`HeaderMixin`, `InputAreaMixin`, `ChatViewMixin`, `AgentRunnerMixin`, `SessionManagerMixin`) for better maintainability. **NetworkBox tools**: 3 new tools — `create_network_box` (semantic color presets: input/processing/deform/output/simulation/utility, auto-include nodes), `add_nodes_to_box`, `list_network_boxes`; `get_network_structure` enhanced with `box_name` drill-in and overview mode that auto-folds boxes to save tokens. **NetworkBox grouping rules**: System prompt requires AI to organize nodes into NetworkBoxes after each logical stage (min 6 nodes per group), with hierarchical navigation guidelines. **Confirm mode**: `AgentRunnerMixin` adds confirmation dialog for destructive tools (create/delete/modify) before execution. **ThinkingSection overhaul**: Switched from `QLabel` to `QPlainTextEdit` with scrollbar, dynamic height calculation matching `ChatInput` approach, max 400px. **PulseIndicator**: Animated opacity-pulsing dot widget for "in progress" status. **ToolStatusBar**: Real-time tool execution status display below input area. **NodeCompleterPopup**: `@`-mention autocomplete for node paths. **Updater refactored**: Now uses GitHub Releases API (not branch-based VERSION file), cached `zipball_url`. **Training data exporter**: Multimodal content extraction (strips images, keeps text from list-format messages). **Module reload**: All Mixin modules added to reload list; `MainWindow` reference refreshed after reload; `deleteLater()` on old window for clean teardown.
- **v1.0.3** — **Agent / Ask mode**: Radio-style toggle below the input area — Agent mode has full tool access; Ask mode restricts to read-only/query tools with a whitelist guard and system prompt constraint. **Undo All / Keep All**: Batch operations bar tracks all pending node/param changes; "Undo All" reverts in reverse order, "Keep All" confirms everything at once. **Deep thinking framework**: `<think>` tag now requires a structured 6-step process (Understand → Status → Options → Decision → Plan → Risk) with explicit thinking principles. **Auto-updater**: `VERSION` file for semver tracking; silent GitHub API check on startup; one-click download + apply + restart with a progress dialog; preserves `config/`, `cache/`, `trainData/` during update. **`tools_override`**: `agent_loop_stream` and `agent_loop_json_mode` accept custom tool lists for mode-specific filtering. ParamDiff defaults to expanded. Skip undo snapshot when parameter value is unchanged.
- **v1.0.2** — **Parameter Diff UI**: `set_node_parameter` now shows inline red/green diff for scalar changes and collapsible unified diff for multi-line VEX code, with one-click undo to restore old values (supports scalars, tuples, and expressions). **User message collapse**: messages longer than 2 lines auto-fold with "expand / collapse" toggle. **Scene-aware RAG**: auto-retrieval query enriched with selected node types from Houdini scene; dynamic `max_chars` (400/800/1200) based on conversation length. **Persistent HTTP Session**: `requests.Session` with connection pooling eliminates TLS renegotiation per turn. **Pre-compiled regex**: XML tag cleanup patterns compiled once at class level. **Sanitize dirty flag**: skip O(n) message sanitization when no new tool messages are added. **Removed inter-tool delays** (`time.sleep` eliminated between Houdini tool executions).
- **v1.0.1** — **Image preview dialog**: click thumbnails to enlarge in a full-size modal viewer. **Stricter `<think>` tag enforcement**: system prompt now treats missing tags as format violations; follow-up replies after tool execution also require tags. **Robust usage parsing**: unified cache hit/miss/write metrics across DeepSeek, OpenAI, Anthropic, and Factory/Duojie relay formats (with one-time diagnostic dump). **Precise node path extraction**: `_extract_node_paths` now uses tool-specific regex rules to avoid picking up parent/context paths. **Multimodal token counting**: images estimated at ~765 tokens for accurate budget tracking. **Duojie think mode**: abandoned `reasoningEffort` parameter (ineffective), relies on `<think>` tag prompting only. Tool schema: added `items` type hint for array parameter values.
- **v1.0.0** — **Vision/Image input**: multimodal messages with paste/drag-drop/file-picker, image preview with thumbnails, model-aware vision check. **Wrangle run_over guidance** in system prompt (prevents wrong VEX execution context). **New models**: `gpt-5.3-codex`, `claude-opus-4-6-normal`, `claude-opus-4-6-kiro`. **Proxy tool_call fix**: robust splitting of concatenated `{...}{...}` arguments from relay services. **Legacy module cleanup** on startup.
- **v0.6.1** *(dev)* — Clickable node paths, token cost tracking (tiktoken + per-model pricing), Token Analytics Panel, smart parameter error hints, streamlined `verify_and_summarize` (built-in network check), duplicate call dedup, doc-check error suggestions, connection retry with backoff, updated model defaults (GLM-4.7, GPT-5.2, Gemini-3-Pro)
- **v0.6.0** *(dev)* — **Houdini Agent**: Native tool chain, round-based context trimming, merged `get_node_details` into `get_node_parameters`, Skills system (8 analysis scripts), `execute_shell` tool, local doc RAG, Duojie/Ollama providers, multi-session tabs, thread-safe tool dispatch, connection retry logic
- **v0.5.0** *(dev)* — Dark UI overhaul: dark theme, collapsible blocks, stop button, auto context compression, code highlighting
- **v0.4.0** *(dev)* — Agent mode: multi-turn tool calling, GLM-4 support
- **v0.3.0** *(dev)* — Houdini-only tool (removed other DCC support)
- **v0.2.0** *(dev)* — Multi-DCC architecture
- **v0.1.0** *(dev)* — Initial prototype

## Author

KazamaSuichiku

## License

MIT
