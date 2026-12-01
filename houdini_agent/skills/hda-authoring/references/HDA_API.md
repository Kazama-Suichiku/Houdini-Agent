# ParmTemplate & group — constructor details (official HOM)

Companion to SKILL.md. Verified against sidefx.com/docs/houdini/hom.

## Doc URLs

- hou.hda module: https://www.sidefx.com/docs/houdini/hom/hou/hda.html
- hou.HDADefinition: https://www.sidefx.com/docs/houdini/hom/hou/HDADefinition.html
- hou.OpNode (createDigitalAsset / allowEditingOfContents / matchCurrentDefinition):
  https://www.sidefx.com/docs/houdini/hom/hou/OpNode.html
- ParmTemplateGroup: https://www.sidefx.com/docs/houdini/hom/hou/ParmTemplateGroup.html
- Digital assets book: https://www.sidefx.com/docs/houdini/assets/index.html
- HDADefinition.updateFromNode example (save all unlocked assets):
  …/hou/HDADefinition.html#updateFromNode

## FloatParmTemplate

```
hou.FloatParmTemplate(name, label, num_components,
    default_value=(0.0,),          # per-component
    min_value=0.0, max_value=10.0, # None = unrestricted
    min_is_strict=False, max_is_strict=True,
    look=hou.parmLook.Regular,     # Regular / Vector3 / Color3 / Rotation / Scale...
    naming_scheme=hou.parmNamingScheme.Base1,   # Base1 / XYZComponent / RGBAComponent / UVWComponent
    disable_when="", help="", hidden=False, is_label_hidden=False,
    join_with_next=False, script_callback="", script_callback_language="hscript",
    tags={})
```

`naming_scheme=XYZComponent` names components `tx,ty,tz` (for vectors);
`Base1` names `freq1`.

## IntParmTemplate

Same shape as Float + `enum_menu`-style options: regular ints or menus via
`menu_items`/`menu_labels` (set `menu_type=hou.menuType.Normal` for a plain
menu).

## StringParmTemplate

```
hou.StringParmTemplate(name, label, num_components, default_value=("",),
    icon_names=(), choices=[], ...)
```

Common string `tags`: `"opfilter"`, `"oprelative"`, `"opabsolute"`,
`"filechooser"` (`"**/*.*"` patterns), `"editor"` (multi-line code editor),
`"sop_input"`.

## ToggleParmTemplate

```
hou.ToggleParmTemplate(name, label, default_value=False, disable_when="", ...)
```
(Toggles may also use `True/False` string enums via MenuParmTemplate with
`hou.menuType.ControlLineBreak` grouping.)

## MenuParmTemplate

```
hou.MenuParmTemplate(name, label, items, labels=None, default_value=0,
    menu_type=hou.menuType.Normal,   # Normal / Mini / ControlLineBreak /
                                     # StringReplace / StringSubmit
    join_with_next=False, ...)
```
`menu_type=StringReplace` substitutes the selected item string into the parm
value; field is read-only in that mode.

## RampParmTemplate

```
hou.RampParmTemplate(name, label, num_keys=2, default_type=hou.rampBasis.Linear,
    default_keys=(0.0, 1.0), default_values=(0.0, 1.0), ...)
```

## FolderParmTemplate

```
hou.FolderParmTemplate(name, label, parm_templates=(),
    folder_type=hou.folderType.Simple,   # Simple / Collapsible / Tabs / MultiparmFolder
                                         # / ScrollMultiparmFolder / TableMultiparmFolder
    multiparm_label="", multiparm_handling=hou.folderMultiparmHandling.IndividualParameters, ...)
```
A Tabs folder holds child FolderParmTemplates (one per tab).

## hou.ParmTemplateGroup methods

| Method | Purpose |
|---|---|
| `addTemplate(t)` / `addTemplateAfter(t, after)` | Append / insert |
| `appendToFolder(t, folder_names)` | Add inside a folder (creates none — folder must exist) |
| `insertAfter/before(t, anchor)` | Positional insert |
| `remove(t)` / `remove(name)` | By template or name |
| `replace(t)` | Replace same-named |
| `find(name)` / `findFolder(folder_names)` | Lookup (returns template or None) |
| `entries()` / `parmTemplates()` | Top-level entries (folders included — recurse into FolderParmTemplates) |
| `entriesWithoutFolders()` | Flattened real parms, including folder contents |
| `hide(name, on_off)` / `setName` / `setLabel` | Interface tweaks |

## Name conflict rule

`HDADefinition.setParmTemplateGroup(ptg, rename_conflicting_parms=False)`
raises `hou.OperationFailed` if any parm tuple name collides and the flag is
False; `True` auto-renames duplicates. Instances can always add their own
spare parms independently via `node.setParmTemplateGroup` (affects only that
node).
