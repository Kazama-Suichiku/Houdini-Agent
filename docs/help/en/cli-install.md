# Install and start the hagent CLI
<!-- related: cli-interactive, cli-print, cli-reference, install-launch -->

`hagent` is the command-line version of Houdini Agent. It shares models and sign-ins with the desktop app and has the same Agent / Ask / Plan modes, confirmation before actions, checkpoints and undo, skills, Meshy, the Unreal plugin, long-term memory and session history. It just runs in a terminal instead of a window.

## Get hagent

| Platform | How to get it |
|----------|---------------|
| Windows (with the desktop app) | The installer includes `hagent.exe`. The wizard option **Add the hagent command-line tool to PATH** is checked by default, so you can type `hagent` in any terminal after installing |
| Windows (CLI only) | Download [HoudiniAgent-CLI-win64.zip](https://houdini-agent.com/download/HoudiniAgent-CLI-win64.zip) and extract it to any folder |
| Linux | Download [HoudiniAgent-CLI-linux-x64.tar.gz](https://houdini-agent.com/download/HoudiniAgent-CLI-linux-x64.tar.gz) |
| From source | Run `python hagent.py` in the repository root; it takes exactly the same arguments as `hagent` |

These are permanent links to the latest version. Versioned packages (for example `HoudiniAgent-CLI-2.1.8-win64.zip`) are on the website's past versions page.

### Install on Linux

The Linux package bundles its own Python runtime and needs glibc 2.28 or later (Rocky / RHEL 8+, Ubuntu 20.04+).

1. Extract it:

```bash
tar xzf HoudiniAgent-CLI-linux-x64.tar.gz
```

2. This creates a `HoudiniAgent-CLI/` folder containing the `hagent` launcher script. Run `install.sh` to link `hagent` into `~/.local/bin`:

```bash
cd HoudiniAgent-CLI
./install.sh
```

3. Make sure `~/.local/bin` is on your PATH; then you can type `hagent` directly.

> [!NOTE]
> On servers without a graphical desktop, hagent runs in offscreen mode automatically. On Linux, data is kept in `~/.local/share/HoudiniAgent`.

## Check that it runs

```bash
hagent --version
```

If it prints `Houdini Agent CLI <version>`, you're set. `hagent --help` lists every option.

> [!TIP]
> If Windows says it can't find `hagent`, either the PATH option wasn't checked during install or the terminal was opened before installing. Open a new terminal, or use the full path to `hagent.exe` (by default in `%LOCALAPPDATA%\Programs\Houdini Agent`).

## First use

1. **Set up a model**: on the same computer, hagent uses the providers, API keys and subscription sign-ins already set up in the desktop app. If none are set up yet, use `/key` in hagent to enter an API key, or `/login` to sign in to a subscription.
2. **Connect Houdini**: once Houdini is open, hagent discovers and connects to it just like the desktop app. You can also type `/houdini launch` in hagent to start one. Type `/houdini` to see the connection.
3. **Start chatting**: run `hagent` for interactive mode, type your request and press `Enter`.

On startup, the first line shows the version and the second shows the current provider, model, mode and session ID. Type `/help` for every command.

## Three ways to use it

| Use | Command | Details |
|-----|---------|---------|
| Interactive chat | `hagent` | [Use hagent in interactive mode](help:cli-interactive) |
| Send one message and exit (scripts) | `hagent -p "check /obj for errors"` | [Run hagent non-interactively with -p and JSON output](help:cli-print) |
| Call Houdini directly, without the AI | `hagent tool …`, `hagent py "…"` | [Call Houdini tools directly without the AI](help:cli-direct) |

If your terminal doesn't support color, or you're writing the output to a log, add `--no-color`.
