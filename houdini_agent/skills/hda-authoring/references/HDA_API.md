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
    default_value=(),              # per-component tuple, e.g. (0.0,)
    min=0.0, max=10.0,             # UI slider range
    min_is_strict=False, max_is_strict=False,
    look=hou.parmLook.Regular,     # Regular / Vector / ColorSquare / HueCircle / Angle / Logarithmic
    naming_scheme=hou.parmNamingScheme.XYZW,   # Base1 / XYZW / RGBA / UVW / MinMax / StartEnd ...
    disable_when=None, help=None, is_hidden=False, is_label_hidden=False,
    join_with_next=False, script_callback=None,
    script_callback_language=hou.scriptLanguage.Hscript,
    tags={}, default_expression=(), default_expression_language=())
```

`naming_scheme=XYZW` names components `tx,ty,tz` (for vectors);
`Base1` names `freq1`, `freq2`, …

## IntParmTemplate

Same shape as Float (`min=0, max=10`) + optional menu: `menu_items`/`menu_labels`
(+ `icon_names`, `item_generator_script`, `menu_type=hou.menuType.Normal`).

## StringParmTemplate

```
hou.StringParmTemplate(name, label, num_components, default_value=("",),
    naming_scheme=hou.parmNamingScheme.Base1,
    string_type=hou.stringParmType.Regular,   # Regular / FileReference / NodeReference / NodeReferenceList
    file_type=hou.fileType.Any, menu_items=(), menu_labels=(), icon_names=(),
    menu_type=hou.menuType.Normal, ...)
```

Common string `tags`: `"opfilter"`, `"oprelative"`, `"opabsolute"`,
`"filechooser"` (`"**/*.*"` patterns), `"editor"` (multi-line code editor),
`"sop_input"`.

## ToggleParmTemplate

```
hou.ToggleParmTemplate(name, label, default_value=False, disable_when=None,
    is_hidden=False, join_with_next=False, ...)
```

## MenuParmTemplate

```
hou.MenuParmTemplate(name, label, menu_items, menu_labels=(), default_value=0,
    icon_names=(), menu_type=hou.menuType.Normal,   # Normal / Mini / ControlNextParameter /
                                                    # StringReplace / StringToggle
    join_with_next=False, menu_use_token=False, ...)
```
`menu_type=StringReplace` substitutes the selected item string into the parm
value; field is read-only in that mode.

## RampParmTemplate

```
hou.RampParmTemplate(name, label, ramp_parm_type,   # hou.rampParmType.Float / .Color
    default_value=2,                 # number of keys in new ramps
    default_basis=hou.rampBasis.Linear, show_controls=True, color_type=None, ...)
```

## FolderParmTemplate

```
hou.FolderParmTemplate(name, label, parm_templates=(),
    folder_type=hou.folderType.Tabs,     # Tabs / Simple / Collapsible / RadioButtons / MultiparmBlock
                                         # / ScrollingMultiparmBlock / TabbedMultiparmBlock / ImportBlock
    is_hidden=False, ends_tab_group=False, tags={}, conditionals={}, tab_conditionals={})
```
A Tabs folder holds child FolderParmTemplates (one per tab).

## hou.ParmTemplateGroup methods

| Method | Purpose |
|---|---|
| `append(t)` / `addParmTemplate(t)` | Append at top level |
| `appendToFolder(folder_label_or_labels, t)` | Add inside a folder (creates none — folder must exist) |
| `insertAfter(anchor, t)` / `insertBefore(anchor, t)` | Positional insert |
| `remove(t)` / `remove(name)` | By template or name |
| `replace(name, t)` | Replace an entry |
| `find(name)` / `findFolder(label_or_labels)` | Lookup (returns template or None) |
| `entries()` / `parmTemplates()` | Top-level entries (folders included — recurse into FolderParmTemplates) |
| `entriesWithoutFolders()` | Flattened real parms, including folder contents |
| `hide(name, on_off)` / `setName` / `setLabel` | Interface tweaks |

## Name conflict rule

`HDADefinition.setParmTemplateGroup(ptg, rename_conflicting_parms=False)`
raises `hou.OperationFailed` if any parm tuple name collides and the flag is
False; `True` auto-renames duplicates. Instances can always add their own
spare parms independently via `node.setParmTemplateGroup` (affects only that
node).
