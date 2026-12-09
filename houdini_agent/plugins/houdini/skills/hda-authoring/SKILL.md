---
name: hda-authoring
description: HDA (Houdini Digital Asset) API reference — createDigitalAsset signature, HDADefinition methods, parameter promotion, library install, lock/unlock semantics, per official SideFX HOM docs. Use when creating, editing, saving, inspecting, or installing HDAs.
license: Proprietary
metadata:
  author: houdini-agent
  version: "1.0"
  version_houdini: "20+"
compatibility: Requires hou (HOM) via execute_python
---

# HDA API Reference (SideFX HOM official)

A digital asset definition defines a node type inside an `.hda` file; the node
type is implemented as nodes wired inside a subnet (the definition's
"contents"). New instances are **locked** (read-only, auto-sync to definition);
unlock to edit, save back, re-lock.

## Creating a definition — `hou.OpNode.createDigitalAsset`

Official signature:

```
createDigitalAsset(name=None, hda_file_name=None, description=None,
                   min_num_inputs=0, max_num_inputs=0, compress_contents=False,
                   comment=None, version=None, save_as_embedded=False,
                   ignore_external_references=False, compile_asset=False,
                   change_node_type=True, create_backup=True,
                   install_path=None) -> Node
```

- Call on the (sub)network node whose children become the contents.
- `name`: node-type name. `hda_file_name`: target `.hda` file (None →
  `$HOME/houdiniX.Y/hda/OPcustom.hda`). `save_as_embedded=True` embeds in the
  hip file instead (ignores `hda_file_name`; equivalent to
  `hda_file_name="Embedded"`).
- `min_num_inputs`: instances **error** if fewer inputs are wired — generators
  use 0. `max_num_inputs` ≥ 5 gives merge-style unlimited inputs.
- `change_node_type=False` leaves the node unchanged (definition only).
- `install_path`: where to install ("Current HIP File" /
  "Scanned Asset Library Directories" when unspecified).
- There are NO `category`, `author`, `copyright_text`, or
  `save_as_embedding` parameters (common hallucinations). Category is implied
  by the node you call it on.

```python
node = subnet.createDigitalAsset(
    name="agent::river_carver",
    hda_file_name="<project>/hda/river_carver.hda",
    description="River Carver",
    min_num_inputs=1, max_num_inputs=1,
    comment="Created by Houdini Agent", version="1.0.0",
    save_as_embedded=False,
)
definition = node.type().definition()
```

## Definition metadata — `hou.HDADefinition`

| Method | Purpose |
|---|---|
| `setDescription(str)` / `description()` | TAB-menu label (operator label) |
| `setIcon(str)` / `icon()` | Icon name (search-path) or path |
| `setVersion(str)` / `version()` | Free-form; drives Sync Node Version event handler |
| `setComment(str)` / `comment()` | Free-form |
| `setUserInfo(str)` / `userInfo()` | Arbitrary extra info |
| `libraryFilePath()` | Source `.hda` path; `"Embedded"` when hip-embedded |
| `modificationTime()` / `setModificationTime(ts=-1)` | POSIX timestamp |
| `isInstalled()` / `isCurrent()` / `isPreferred()` / `setIsPreferred(bool)` | Definition resolution among same-type definitions (multi-library conflicts) |
| `nodeType()` / `nodeTypeCategory()` / `nodeTypeName()` | The defined type |
| `minNumInputs()` / `setMinNumInputs(0..4)` | Minimum wired-input enforcement |
| `maxNumInputs()` / `setMaxNumInputs()` | ≥5 → unlimited merge-style input |
| `maxNumOutputs()` / `setMaxNumOutputs()` | Extra outputs via subnet output markers |
| `destroy()` | Uninstall AND delete from the file (instances then warn) |

## Parameters — `setParmTemplateGroup` (official entry point)

```python
ptg = definition.parmTemplateGroup()          # hou.ParmTemplateGroup
ptg.append(hou.FloatParmTemplate("freq", "Frequency", 1,
                                 default_value=(2.0,),
                                 min=0.0, max=20.0))
definition.setParmTemplateGroup(ptg, rename_conflicting_parms=True)
```

- `addParmTuple` / `addParmFolder` / `replaceParmTuple` / `removeParmTuple` /
  `addParmFolder` are **deprecated** — all route through `setParmTemplateGroup`
  (batch, atomic, one file write).
- `rename_conflicting_parms=False` (default) raises `OperationFailed` on
  duplicate parm names.
- Parm template classes: `FloatParmTemplate`, `IntParmTemplate`,
  `StringParmTemplate`, `ToggleParmTemplate`, `MenuParmTemplate`,
  `RampParmTemplate`, `SeparatorParmTemplate`, `LabelParmTemplate`,
  `FolderParmTemplate`, `DataParmTemplate`.
- `hou.ParmTemplateGroup` ops: `append`, `addParmTemplate`,
  `appendToFolder`, `insertBefore`, `insertAfter`, `remove`, `replace`,
  `findFolder`, `find`, `entries`, `parmTemplates`.
- Instance-only visibility: `hou.ParmTuple.hide(bool)` (doesn't touch the
  definition).

Inner-node wiring to promoted params:

```python
inner.parm("freq").setExpression('ch("../freq")')
```

## Lock semantics — the instance lifecycle

| Call | Effect |
|---|---|
| `node.allowEditingOfContents(propagate=False)` | Unlock contents for editing |
| `node.type().definition().updateFromNode(node)` | Save unlocked contents back into the definition (= Save Operator Type). **Requires unlocked instance** |
| `node.matchCurrentDefinition()` | Revert contents to definition + re-lock (param values kept) |
| `node.matchesCurrentDefinition()` | True when contents match |
| `node.isLockedHDA()` | Instance lock state (False for non-HDA nodes) |
| `node.isInsideLockedHDA()` / `isEditableInsideLockedHDA()` | Containment checks |
| `node.syncNodeVersionIfNeeded(from_version)` | Run version-sync handler |
| `hou.hda.reloadHDAModule(node.hdaModule())` | Reload edited PythonModule section |

## Saving / copying / sections

- `definition.save(file_name, template_node=None, options=None,
  black_box=False, create_backup=True)` — write definition to a file;
  `template_node` (unlocked instance) updates contents in the same step.
  `black_box=True` compiles contents unreadable/unlockable (needs
  `template_node`).
- `definition.copyToHDAFile(file_name, new_name=None, new_menu_name=None)` —
  copy into another `.hda` (creates the file; overwrites same-type def there).
- `definition.enableCreateBackups(bool)` — backup `.hda` on each modification.
- Sections: `definition.sections()` → dict of `hou.HDASection`;
  `addSection(name, contents)` (str or bytes; names may contain `/`),
  `removeSection(name)`, `section.contents()`. Don't remove Houdini's own
  sections (`Contents`, `DialogScript`, `PythonModule`, …).
- PythonModule code: `node.hdaModule()` (shortcut `hou.phm()`); reload via
  `hou.hda.reloadHDAModule`. Extra file options mark sections as Python:
  `definition.setExtraFileOption("OnCreated/IsPython", True)`.

## Library install — `hou.hda` module

| Function | Purpose |
|---|---|
| `definitionsInFile(path)` | All definitions in one `.hda` file |
| `installFile(path, oplibraries_file=None, change_oplibraries_file=True, force_use_assets=False)` | Install into session. `oplibraries_file=None` → "Current HIP File" (path recorded in hip). `"Scanned Asset Library Directories"` = the install-dialog behavior |
| `uninstallFile(path)` / `uninstallFile("Embedded")` | Uninstall (file on disk untouched); instances keep parms as spares + warn |
| `reloadFile(path)` / `reloadFiles(paths)` / `reloadAllFiles(rescan=True)` | Pick up external edits |
| `loadedFiles()` | All currently loaded `.hda` paths |
| `hou.hdaDefinition(category, name, lib_path)` (top-level `hou`, not `hou.hda`) | Look up one definition |
| `componentsFromFullNodeTypeName("ns::name::1.0")` → `("scope", "ns", "name", "ver")` / `fullNodeTypeNameFromComponents(...)` | Namespaced-name math |
| `expandToDirectory(file, dir)` / `collapseFromDirectory(file, dir)` | Unpack/repack for external editing |
| `safeguardHDAs()` / `setSafeguardHDAs(bool)` | Global read-only switch for definitions |
| `addEventCallback((hou.hdaEventType.AssetCreated,), cb)` | Session-only callbacks (`library_path` / `asset_definition` kwargs) |

Licensing: Apprentice saves carry restrictions (`.hdanc`); commercial seats
save portable `.hda`.

## Cross-reference

- Save a subnet as an HDA from the agent: the `save_as_hda` tool. Inspect an
  existing definition with `execute_python` (`node.type().definition()`,
  `hou.hda.definitionsInFile(path)`).
- Docs: https://www.sidefx.com/docs/houdini/hom/hou/hda.html ·
  …/hou/HDADefinition.html · …/OpNode.html#createDigitalAsset ·
  digital assets book: …/assets/index.html
