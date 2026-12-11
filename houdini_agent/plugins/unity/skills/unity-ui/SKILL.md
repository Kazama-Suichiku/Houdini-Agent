---
name: unity-ui
description: Unity game UI with uGUI (Canvas render modes, CanvasScaler, RectTransform anchors / pivots / offsets, layout groups, EventSystem and input modules, TextMeshPro vs legacy Text, sprites and 9-slicing, UnityEvent wiring) and UI Toolkit (UXML / USS with a working example, PanelSettings, UIDocument, querying elements from a MonoBehaviour, binding), when to use which, pitfalls, and how to verify with unity_ui_edit / unity_ui_toolkit / unity_ui_inspect / unity_capture_view. Load before building or changing any in-game UI.
license: Proprietary
metadata:
  author: houdini-agent
  version: "1.0"
  version_unity: "2022.3"
---

# Unity UI (uGUI and UI Toolkit)

## Which system
| | uGUI (Canvas) | UI Toolkit (UIDocument) |
|---|---|---|
| Package | `com.unity.ugui` (in every template; Unity 6 also ships TextMeshPro inside it) | built-in module, no package |
| Authoring | GameObjects + components in the scene → `unity_ui_edit` | UXML (structure) + USS (style) files you write → `unity_ui_toolkit` creates the UIDocument |
| World-space UI (health bars over heads, diegetic screens) | yes (`render_mode="world"`) | runtime world space only in Unity 6.2+; use uGUI |
| Animations / Animator / per-element shaders | yes | limited (USS transitions) |
| Large data-driven screens, lists, menus with CSS-like styling | workable | better (flexbox, styles, `ListView`) |

Default: follow what the project already uses (`unity_ui_inspect(action="describe")` lists Canvases and UIDocuments). New simple game menus/HUDs: either works; uGUI is what most tutorials and assets expect.

## Tools
- `unity_ui_edit(ops=[...])` — uGUI batch: `create_canvas`, `event_system`, `add`, `modify`, `wire`, `import_tmp_essentials`. One Undo step per call; per-op errors in `results`. `$N` refers to the object made by op N of the same batch.
- `unity_ui_toolkit(action="create_document", uxml=..., panel_settings=...)` — UIDocument + PanelSettings (+ default theme).
- `unity_ui_inspect(action="describe")` — read-only tree of Canvases (resolved rects) and UIDocuments (laid out at the reference resolution); `action="validate", paths=[...]` — reimport UXML / USS and report errors.
- `unity_capture_view(source="camera")` — renders Screen Space Overlay canvases and UI Toolkit panels into the picture (normal camera captures cannot see them). Scene-view captures skip them unless `ui=true`.

## uGUI essentials

### Canvas and scaling
- `render_mode`: **overlay** (drawn on top of everything, no camera needed — default), **camera** (placed `plane_distance` in front of a camera; 3D objects can sit in front of it, post-processing applies), **world** (a quad in the scene; set `size` in canvas units and `world_scale` ≈ 0.001–0.01 m per unit).
- `CanvasScaler`: use **ScaleWithScreenSize** with `reference_resolution` (e.g. 1920×1080) and `match` 0.5 (0 = keep width, 1 = keep height; landscape games often 1, portrait 0). All sizes you give are in reference pixels.
- Sorting: `sort_order` between canvases; inside one canvas, later siblings draw on top.
- Every interactive UI needs exactly one **EventSystem** with the right input module: `InputSystemUIInputModule` when Active Input Handling includes the new Input System (com.unity.inputsystem), else `StandaloneInputModule`. `create_canvas` / `op=event_system` handle this; a wrong module is a common "buttons don't click" cause (StandaloneInputModule throws when only the new Input System is enabled).

### RectTransform
- **Anchors** (`anchor_min` / `anchor_max`, 0–1 of the parent) say what the element is attached to; **pivot** is the element's own origin (also rotation/scale centre); **position** (`anchoredPosition`) is pivot offset from the anchor point, Y up.
- Anchors together (a point): `size` is the real size. Anchors apart (stretched): the element follows the parent; `margins=[left, top, right, bottom]` set the distances to the parent edges and `size` does nothing on that axis.
- Presets: `top-left`, `top`, `top-right`, `left`, `center`, `right`, `bottom-left`, `bottom`, `bottom-right`, `top-stretch`, `middle-stretch`, `bottom-stretch`, `left-stretch`, `center-stretch`, `right-stretch`, `stretch`. The tool moves the pivot with the preset (like Shift in the inspector), so `{"anchor":"bottom-right","position":[-24,16]}` puts the element 24 px from the right and 16 px from the bottom.
- Full-screen background: `{"anchor":"stretch"}` (margins 0).
- Inside a layout group the group owns position (and size on controlled axes): set size via `layout_element` (`preferred_height`, `flexible_width`) instead of `rect`.

### Layout
- `layout: {type: vertical|horizontal|grid, spacing, padding: [l, r, t, b], child_alignment, control_child_size: [w, h], child_force_expand: [w, h]}`. Typical menu column: vertical, `control_child_size [true, false]`, `child_force_expand [true, false]` → children fill the width and keep their own height.
- `ContentSizeFitter` (`fitter: {vertical: "preferred"}`) makes a container grow with its content (scroll view content, auto-sized text). Never put a ContentSizeFitter on a child that a parent layout group already controls (Unity warns, sizes fight).
- Scroll views: `add type=scroll_view` already gives the Content a vertical layout + fitter; add items with `parent` = the scroll view.

### Text: TextMeshPro vs legacy
- TextMeshPro (`TextMeshProUGUI`) is the standard: sharp at any size, rich text, font assets. It needs **TMP Essential Resources** in `Assets/TextMesh Pro`; without them TMP opens an import dialog. `unity_ui_edit` never triggers that dialog: it falls back to legacy `UnityEngine.UI.Text` and says so in `notes`. Import with `ops=[{"op":"import_tmp_essentials"}]` (no dialog), then new text uses TMP (`text_mode` auto / tmp / legacy).
- 2022.3: package `com.unity.textmeshpro` 3.0.x, namespace `TMPro`. Unity 6: TMP lives in `com.unity.ugui` 2.x (same namespace; `enableWordWrapping` → `textWrappingMode`).
- Legacy Text clips or wraps silently when the rect is too small — check `rect` sizes in `describe`; TMP has `auto_size`.
- Fonts: legacy needs a `Font` (.ttf), TMP a `TMP_FontAsset` (create from a .ttf via Window > TextMeshPro > Font Asset Creator, or `TMP_FontAsset.CreateFontAsset(font)` in C#). CJK text needs a font that contains the glyphs (TMP: a dynamic font asset with a CJK .ttf as source).

### Sprites and images
- Textures must be imported as **Sprite (2D and UI)** (`TextureImporter.textureType = Sprite`) to use in `Image`; `RawImage` takes any texture.
- 9-slice: set the sprite's border in the importer (`spriteBorder`), then `image_type: "sliced"` (the tool picks sliced automatically for bordered sprites). Built-in skins: `builtin:UISprite`, `builtin:Background`, `builtin:InputFieldBackground`, `builtin:Knob`, `builtin:Checkmark`, `builtin:DropdownArrow`, `builtin:UIMask`.
- `preserve_aspect` for icons; `image_type: "filled"` + `fill_amount` for radial / bar meters.

### Events (UnityEvent wiring)
- `{"op":"wire","target":"Canvas/Menu/PlayButton","object":"GameManager","component":"MenuController","method":"OnPlay"}` adds a **persistent** listener (saved in the scene, visible in the inspector). Method must be `public void` with 0 or 1 parameter.
- Fixed argument: `"argument": "level_1"` (int / float / string / bool / asset path). Dynamic value (slider float, toggle bool, input string, dropdown int): omit `argument` and give a method whose parameter type matches the event.
- Write the receiving MonoBehaviour first (`unity-scripting`), `unity_compile`, add it to an object, then wire. `describe` lists listeners per control.
- Runtime-only wiring (`button.onClick.AddListener`) in scripts is fine too, but is invisible in the editor.

### Pitfalls
- Overlay canvases do not show in camera renders or in scene-view captures; use `unity_capture_view(source="camera")` (it renders them) and `describe` for exact rects.
- Full-screen images with `raycast_target` on block clicks to everything behind them: set `raycast_target: false` on decorative images and text.
- A UI element outside any Canvas renders nothing; a Canvas child that is not under a RectTransform hierarchy breaks layout.
- Multiple EventSystems → warning spam and only one works. Missing EventSystem → no clicks at all.
- `Screen Space - Camera` with no camera assigned behaves like Overlay.
- Changing UI in Play mode is lost on exit; the tools refuse in Play mode.
- Keep Canvases split by update frequency (static menu vs. per-frame HUD): any change rebuilds the whole canvas mesh.

## UI Toolkit essentials

### Files
UXML (structure) — `Assets/UI/HUD.uxml`:
```xml
<ui:UXML xmlns:ui="UnityEngine.UIElements" xmlns:uie="UnityEditor.UIElements">
    <Style src="HUD.uss" />
    <ui:VisualElement name="hud" class="hud">
        <ui:VisualElement name="top-bar" class="bar">
            <ui:Label name="score" text="Score: 0" class="title" />
            <ui:Label name="timer" text="02:30" class="title" />
        </ui:VisualElement>
        <ui:VisualElement name="spacer" style="flex-grow: 1;" />
        <ui:VisualElement name="bottom-bar" class="bar">
            <ui:ProgressBar name="health" title="Health" value="72" class="health" />
            <ui:Button name="pause" text="Pause" class="btn" />
        </ui:VisualElement>
    </ui:VisualElement>
</ui:UXML>
```
USS (style) — `Assets/UI/HUD.uss`:
```css
.hud { flex-grow: 1; padding: 24px; }
.bar { flex-direction: row; justify-content: space-between; align-items: center;
       background-color: rgba(10, 14, 30, 0.75); border-radius: 8px; padding: 12px 20px; }
.title { font-size: 36px; color: rgb(255, 213, 74); -unity-font-style: bold; }
.health { width: 480px; }
.btn { width: 160px; height: 56px; font-size: 26px; }
```
- Layout is flexbox: `flex-direction` (column default), `flex-grow`, `justify-content`, `align-items`, `position: absolute` + `left/top/right/bottom` for overlays. Units: `px`, `%`; no `em`/`rem`/`vh`.
- USS is a subset of CSS: selectors by type, `.class`, `#name`, `:hover` / `:active` / `:checked` pseudo-classes, `>` child; properties prefixed `-unity-` for Unity-specific ones (`-unity-font-style`, `-unity-text-align`, `-unity-background-scale-mode`). Unknown properties are warnings, not errors — run validate.
- `<Style src="...">` paths are relative to the UXML; reuse UXML with `<ui:Template name="Row" src="Row.uxml" />` + `<ui:Instance template="Row" />`.

### Scene setup
1. Write the .uxml / .uss with the file tools.
2. `unity_ui_inspect(action="validate", paths=["Assets/UI"])` — fix every error (bad XML, `Element '...Labell' has no registered factory method`, unknown USS properties).
3. `unity_ui_toolkit(action="create_document", name="HUD", uxml="Assets/UI/HUD.uxml")` — creates PanelSettings (ScaleWithScreenSize 1920×1080) and a default theme if the project has none. Several documents can share one PanelSettings (one panel; `sort_order` orders them).
4. `unity_ui_inspect(action="describe", object="HUD")` — element tree with resolved rects at the reference resolution (`size=[w,h]` to test other screens); `unity_capture_view(source="camera")` to see it.

### Script access
```csharp
using UnityEngine;
using UnityEngine.UIElements;

public class HudController : MonoBehaviour
{
    Label _score;
    ProgressBar _health;

    void OnEnable()                                   // the tree is rebuilt when the UIDocument is enabled
    {
        var root = GetComponent<UIDocument>().rootVisualElement;
        _score = root.Q<Label>("score");
        _health = root.Q<ProgressBar>("health");
        root.Q<Button>("pause").clicked += () => Time.timeScale = Time.timeScale > 0 ? 0 : 1;
    }

    public void SetScore(int s) => _score.text = "Score: " + s;
    public void SetHealth(float v) => _health.value = v;
}
```
- Query in `OnEnable` (not `Awake`/`Start` only): disabling and re-enabling the UIDocument recreates the elements.
- `Q<T>("name")` first match, `Query<T>(className: "btn").ForEach(...)` all matches; classes: `AddToClassList` / `RemoveFromClassList` / `EnableInClassList` to switch styles.
- Binding: runtime data binding (`dataSource`, `SetBinding`) exists only in Unity 6; on 2022.3 update elements from code as above (or `bindingPath` + `Bind(SerializedObject)` in editor UI only).
- Input: UI Toolkit needs an EventSystem only when uGUI is also present; with the new Input System it uses it automatically.

## Verify (always)
1. `unity_ui_inspect(action="describe")`: hierarchy, `rect` (top-left origin in reference pixels) inside the canvas, no `warnings` (missing EventSystem, TMP resources).
2. `unity_capture_view(source="camera")` at the target resolution(s) — e.g. `width=1920,height=1080` and a narrow `1280x1024` to check anchors.
3. `unity_read_console(level="warning")` for layout / import warnings; for events, `unity_play(action="enter")` and simulate with a script or check the listener list.
4. `unity_save` when done.
