"""
Houdini Agent - Shelf Tool
Paste this into a Houdini shelf tool (Python) to open the agent inside Houdini.
Set tool_path to the folder that contains launcher.py.
"""

import importlib
import sys

tool_path = r"C:\path\to\Houdini-Agent"
if tool_path not in sys.path:
    sys.path.insert(0, tool_path)

try:
    import launcher
    importlib.reload(launcher)
    launcher.launch_houdini_agent()
except Exception as e:
    import traceback
    import hou
    traceback.print_exc()
    hou.ui.displayMessage("Failed to launch Houdini Agent:\n\n%s" % e,
                          severity=hou.severityType.Error, title="Houdini Agent Error")
