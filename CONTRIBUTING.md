# Contributing to Houdini Agent

Thanks for helping. Bug reports, docs, translations, Agent Skills and code are all welcome.

## Where to start

- **Questions and ideas:** [Discussions](https://github.com/Kazama-Suichiku/Houdini-Agent/discussions). Show what you built in *Show and tell*.
- **Bugs:** open an issue with the bug template. Paste the diagnostics from the account menu's **Developer › Copy diagnostics**, say what you asked the agent and what happened. Logs (`chat.log`, `launcher.log`, `bridge.log`) are in `%LOCALAPPDATA%\HoudiniAgent`. Sending feedback from inside the app (**Help › Send feedback…**) attaches all of this automatically.
- **First contribution:** issues labelled [`good first issue`](https://github.com/Kazama-Suichiku/Houdini-Agent/labels/good%20first%20issue) are small and self-contained. Comment on the issue before you start so two people don't do the same work.
- **Security problems:** don't open a public issue; see [SECURITY.md](SECURITY.md).

## Running from source

Windows 10/11, Python 3.11 or newer, Node.js 20 or newer.

```bash
pip install pytest markdown PySide6 requests trafilatura PyYAML Pillow numpy beautifulsoup4 cryptography prompt_toolkit wcwidth
cd houdini_agent/ui_web && npm install && npm run build && cd ../..
python launcher.py          # the desktop app
python hagent.py            # the CLI
pytest                      # tests (CI runs them on Windows with Python 3.11–3.13)
```

`npm run dev` in `houdini_agent/ui_web` serves the UI in a browser with mock data, the quickest way to work on the interface.

## Project layout

| Path | What lives there |
|---|---|
| `houdini_agent/core`, `houdini_agent/utils` | agent loop, model providers, context, tools |
| `houdini_agent/bridge` | the process that runs inside Houdini and executes tools |
| `houdini_agent/skills` | Houdini Agent Skills (one `SKILL.md` per folder) |
| `houdini_agent/plugins/unreal` | the Unreal Engine plugin: tools, editor-side Python, C++ helper plugin, UE skills |
| `houdini_agent/ui_web` | the React UI |
| `houdini_agent/cli` | the `hagent` command line |
| `docs/help` | help center sources (`zh` and `en`), built into `website/help` by `tools/build_help_site.py` |

## Pull requests

- One change per pull request, with a short description of what it fixes or adds and how you checked it.
- Add or update tests in `tests/` for behaviour changes; `pytest` must pass.
- User-facing text comes in both Chinese and English: UI strings use `t(lang, "中文", "English")`, and help pages exist under both `docs/help/zh` and `docs/help/en`.
- Skills: follow the format of an existing `SKILL.md` and only use node types, parameters and API names that exist in the Houdini / Unreal version the skill names. `python tools/check_skill_names.py` (Houdini) and `python tools/check_ue_skills.py` (Unreal) check them.
- Open an issue to discuss new dependencies, new network endpoints or changes to telemetry before writing the code.

By contributing you agree that your contribution is licensed under the [MIT License](LICENSE).
