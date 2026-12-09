---
name: houdini-python-common
description: HOM (hou Python) correctness reference — exceptions vs return codes, parm tuple vs parm, isAtDefault semantics, cook protection, undo groups, thread-safety rules, geometry read API levels, per official SideFX HOM docs. Use when writing execute_python code or debugging HOM errors.
license: Proprietary
metadata:
  author: houdini-agent
  version: "1.0"
  version_houdini: "20+"
compatibility: hou (HOM) — applies to execute_python and hython
---

# HOM Python Correctness (SideFX official)

## Lookup & None-guard (mandatory pattern)

`hou.node(path)` returns `None` for missing paths — every use needs a guard.
Same for `hou.parm`, `parmTuple`, `node.parm(name)`, `hou.fileReferences`
lookups, `hou.node(...).type().definition()`.

```python
node = hou.node("/obj/geo1")
if node is None:
    raise hou.OperationFailed("not found: /obj/geo1")
```

## Exceptions (official exception classes)

| Exception | Raised when |
|---|---|
| `hou.OperationFailed` | Generic catch-all: setName conflicts, parm.set(None), illegal ops |
| `hou.InvalidInput` | setInput with invalid input |
| `hou.ObjectWasDeleted` | Using a Node/parm object whose Houdini counterpart was deleted |
| `hou.GeometryPermissionError` | Modifying SOP geometry outside a Python SOP |
| `hou.LoadWarning` | hip load produced warnings |
| `hou.TypeConflict` | Registration conflicts (python states etc.) |
| `hou.NodeError` | Raise INSIDE a python node to signal error |
| `hou.NodeWarning` | Raise INSIDE a python node to signal warning |
| `hou.LicenseError` | Licensing failures |

Catch specific classes; bare `except Exception` around HOM calls hides which
operation failed and why.

## Parameters: parm vs parmTuple

- `node.parm("tx")` → single channel; `node.parmTuple("t")` → the 3-vector
  tuple. A name can exist at either level — check both.
- `parmTuple.set(value)` requires a **list/tuple of exactly len(parmTuple)
  values**; scalars must be broadcast explicitly. `parm.set(None)` raises
  OperationFailed — validate values first.
- `parm.isAtDefault(compare_temporary_defaults=True, compare_expressions=True)`
  compares against the default; with `compare_expressions=True` (default) a
  parm with a default expression is compared by expression text.
- `parm.parmTemplate().defaultValue()` returns the TEMPLATE default (may be a
  tuple) — do NOT compare it against `parm.eval()` (scalar) for
  changed-detection; use `isAtDefault()`.
- Expressions: `parm.setExpression(expr, lang)` with
  `hou.exprLanguage.Hscript` / `.Python`; read via `parm.expression()`
  (raises OperationFailed when there is none — guard with
  `parm.keyframes()` checks in bulk scans).
- Keyframes: `parm.keyframes()` returns list; `parm.isTimeDependent()`
  means expression-driven ($F etc.), NOT "has keyframes" — the two are
  independent.

## Geometry read API (three levels)

1. `node.geometry()` — read-mostly Geometry object (raises
   `hou.InvalidGeometry` if cook failed). **Triggers a cook if dirty** — see
   cook protection below.
2. `node.geometry().iterPrims()/points()/prims()` — object-level HOM
   iteration (slow: Python round-trip per element).
3. Bulk arrays — `geo.pointFloatAttribValues("P")`,
   `primIntAttribValues("class")`, etc. — orders of magnitude faster; prefer
   for anything over ~10k elements. Bulk reads+numpy beats per-element
   `prim.attribValue()` loops (O(n) vs O(n·m) mistakes are common).

## Cook protection

- `node.cook(force=True)` forces re-cook. `node.cookCount()` = 0 means never
  cooked — reading `.geometry()` on a heavy un-cooked sim chain can hang the
  session: check `cookCount()` first and make heavy analysis opt-in.
- `node.errors()` / `node.warnings()` — cook errors only surface after a
  cook; a freshly created wrangle with garbage VEX may still read clean until
  cooked.
- `node.isTimeDependent()` (node-level) vs parm-level — different things.

## Undo / batching

```python
with hou.undos.group("agent: build tower"):   # one Ctrl+Z undoes the whole block
    ...
```

`hou.undos.group(label)` is the only grouping API (a context manager);
`beginGroup` / `endGroup` do not exist. Each `execute_python` call is already
one undo group, and a call that raises is rolled back automatically.
Never call `hou.undos.performUndo()` from agent code — it undoes whatever is on
TOP of the stack, often the user's own edits.

## Viewport camera

- To capture from a camera's point of view use `capture_viewport(camera=...)`;
  it restores the viewport afterwards. Don't rewire the viewport for a screenshot.
- `vp = hou.ui.paneTabOfType(hou.paneTabType.SceneViewer).curViewport()`;
  `vp.setCamera(node)` looks through a camera; `vp.camera()` is that node or None.
- While looking through a camera, `vp.defaultCamera()` belongs to it and editing
  it raises "Cannot change an unlocked camera". Detach first with
  `vp.useDefaultCamera()` (the view stays where it was), then
  `v = vp.defaultCamera(); v.setPivot(...); vp.setDefaultCamera(v)`.

## Thread-safety

HOM is not thread-safe: call hou.* from the main thread (or the app's
marshaled queue). Background threads must not touch hou directly.

## Scene / session

- `hou.pwd()` = current node context (inside evaluating parm = owner).
- `hou.hipFile.path()` / `.basename()` / `.save()`; `hou.setUpdateMode()`
  for cook mode; `hou.applicationVersionString()`.
- `hou.selectedNodes()`; `hou.copyNodesTo(nodes, dest)`;
  `hou.moveNodesTo(...)`.
- `hou.undos.group(label)`; `hou.InterruptableOperation` for
  long python loops (gives progress + cancel).

## Node creation specifics

- `parent.createNode(nodetype, name)` — `run_init_scripts=False`,
  `load_contents=False` for subnet/HDA internals to avoid default children.
- `createNode` picks nearest type-name match but NEVER guesses across
  contexts — SOP vs OBJ type names are separate namespaces. On failure call
  `search_node_types` instead of retrying.
- `node.setPosition(hou.Vector2(x, y))`; `moveToGoodPosition()` for auto
  placement; `setCurrent()`/`setDisplayFlag`/`setRenderFlag`.
- Inputs: `node.setInput(idx, upstream_node, output_idx=0)`;
  `node.setFirstInput(n)` / `node.setNextInput(n)`; `node.inputAncestors()`.

## Cross-references

- Python skill `run_skill("hda-authoring")` — HDA-specific HOM (definitions,
  parmTemplateGroup, hda module).
- Exec environment: `execute_python` runs with a single namespace (defs see
  module-level vars); guard `hou.node` for None before use.
- Docs: sidefx.com/docs/houdini/hom/ · hou/exceptions · hou/Node · hou/Parm.
