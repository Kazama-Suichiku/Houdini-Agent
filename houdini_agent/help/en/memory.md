# Long-term memory

Long-term memory lets the agent remember your preferences and project facts across sessions. It is stored on this computer, and you can view, edit and delete it in Settings.

## Turning it on or off

Press `Ctrl+,` and choose "Memory" under "Extensions" on the left. The "Long-term memory" switch at the top controls whether memory is used; it is on by default. When it is off, the agent neither reads memories nor saves new ones.

You can also open this page from "Memory" in the menu at the bottom left of the sidebar, or by typing `/memory`.

## Asking the agent to remember

Just say it in the chat, for example:

- "Remember: I work in meters and render with Karma."
- "Remember that this project's output folder is D:/proj/out."
- "Forget the memory about Redshift."

With long-term memory on, the agent also curates memories by itself when it makes sense, for example after you correct how it did something.

## Global and project memory

| Tab | Contents | Location |
|-----|----------|----------|
| Global | Your personal preferences, habits and feedback for the agent; applies to every scene | `%LOCALAPPDATA%\HoudiniAgent\memory\` |
| Project | Facts and conventions of one project; applies only to that project's scenes | `%LOCALAPPDATA%\HoudiniAgent\projects\<project>\memory\` |

The project comes from the current .hip: starting at the .hip's folder, the app looks upward for a folder containing `.git`, `HOUDINI_AGENT.md` or `.houdini_agent`; if none is found, the .hip's own folder is the project. A scene that has never been saved has no project memory, and the "Project" tab asks you to save it first.

Each memory is a Markdown file, and a `MEMORY.md` index lists them all.

## How memory is used

- At the start of each conversation, the memory index is given to the agent as background.
- When you send a message, the few memories most relevant to it are attached in full.
- Memory counts toward "Memory files" in the context popover.

## View and edit

On the "Global" and "Project" tabs of Settings › Memory:

1. Each memory shows its title, a summary, its type and when it was last changed.
2. Click "View / edit" to open it in the app's editor, change it, and click "Save" or press `Ctrl+S`. If you close it with unsaved changes, you are asked first.
3. To use your own editor, click "Open in external editor" at the bottom left of the window.
4. Click "Delete" to remove a memory; after you confirm, it is also removed from the index.
5. "Open folder" opens the matching folder in Explorer.

Standing rules for the agent (naming conventions, units, folder layout and so on) are better kept in an instruction file; see [Instruction files: HOUDINI_AGENT.md](help:instructions).
