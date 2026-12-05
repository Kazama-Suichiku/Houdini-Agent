---
name: ue-3c
description: "Playable characters in UE (3C: character, camera, controls) from Python and the helper plugin — Enhanced Input actions and mapping contexts (WASD / mouse / gamepad with Negate, Swizzle and Dead Zone modifiers), a Character Blueprint with spring-arm camera, skeletal mesh and Character Movement tuning (third- or first-person), input wiring in the Event Graph (mapping context on BeginPlay, move relative to the camera, look, jump), attack montages on an input, sprint (hold Shift) and crouch, Game Mode with the default pawn and the level's game mode override, an Animation Blueprint that reads speed / falling / crouching / aim from the character (Idle / Walk / Fall / Crouch state machine, Slot for montages, Aim Offset), camera lag, camera shakes on events, first-person arms. Verified on UE 5.7."
license: Proprietary
metadata:
  author: houdini-agent
  version: "1.0"
  version_ue: "5.7"
---

# 3C: character, camera, controls

## When to use / prerequisites
- "Make a character I can control", third- / first-person setup, key bindings, camera distance and lag, walk speed /
  jump height / air control, which pawn the level spawns, locomotion animation for a controlled character.
- Load `ue-editor-core` first. Graph editing details (ops, pins, compile errors): `ue-blueprint`. Importing and
  retargeting characters / animations: `ue-animation`.
- Graph nodes need the Houdini Agent helper plugin (`ue_status` says when it is missing); montage sections, Blend
  Space samples and Aim Offsets need helper 1.8. Existing graphs: read with
  `ue_blueprint_graph`, change with `ue_blueprint_edit` — the same nodes as below (Enhanced Input events are
  `node {class: '/Script/InputBlueprintNodes.K2Node_EnhancedInputAction', props: {InputAction: '<asset path>'}}`,
  or find them with `ue_blueprint_node_types`).
- Input cannot be tested from the agent: the user presses Play (PIE). Check what you can: assets and mappings,
  component defaults, compile result without errors, the exec outline from `ue_blueprint_graph`.

## How the pieces fit
| Piece | Asset | Job |
|---|---|---|
| Input Action | `InputAction` (`IA_Move` Axis2D, `IA_Look` Axis2D, `IA_Jump` Boolean) | what the player wants, independent of keys |
| Mapping Context | `InputMappingContext` (`IMC_Default`) | keys → actions, with modifiers |
| Character | Blueprint of `Character` | capsule + skeletal mesh + Character Movement; camera boom and camera; reacts to input actions |
| Game Mode | Blueprint of `GameModeBase` | `default_pawn_class` = the character; the level's World Settings use it |
| Anim Blueprint | `AnimBlueprint` on the mesh's skeleton | reads velocity / falling / crouch / aim from the pawn, plays Idle / Walk / Fall / Crouch, montages through a Slot, Aim Offset on top |
| Montage, Blend Space, Aim Offset | `AnimMontage`, `BlendSpace(1D)`, `AimOffsetBlendSpace` | one-shot actions (attack, roll), speed / direction blends, aiming (create them: `ue-animation` 5c) |
| Camera Shake | Blueprint of `DefaultCameraShakeBase` | a pattern (Perlin noise …) started on the player's camera manager |

Axis convention (same as the UE templates): `IA_Move` X = right (D +, A −), Y = forward (W +, S −); `IA_Look` X = yaw,
Y = pitch. Swizzle (YXZ) moves a key's 1D value to Y; Negate flips it.

## Recipes

### 1. Enhanced Input: actions and a mapping context
```python
ASSET_TOOLS = unreal.AssetToolsHelpers.get_asset_tools()
EAL = unreal.EditorAssetLibrary


def create_asset(name, folder, cls, factory):
    """New asset; an existing one at that path is returned unchanged."""
    path = folder + "/" + name
    if EAL.does_asset_exist(path):
        return unreal.load_asset(path)
    return ASSET_TOOLS.create_asset(name, folder, cls, factory)


def create_input_action(name, folder, value_type="Axis2D"):
    """value_type: 'Boolean' (buttons), 'Axis1D', 'Axis2D' (move / look), 'Axis3D'. Set it BEFORE placing the
    action's event node in a graph: the node's Action Value pin takes this type."""
    ia = create_asset(name, folder, unreal.InputAction, unreal.InputAction_Factory())
    ia.set_editor_property("value_type", getattr(unreal.InputActionValueType, value_type.upper()))
    return ia


def _modifier(imc, spec):
    """'negate', 'negate_x', 'negate_y', 'swizzle' (YXZ), 'deadzone'. Built transient (an object created inside the
    context is a template whose settings cannot be edited), configured, then moved into the context so it saves."""
    cls = {"negate": unreal.InputModifierNegate, "swizzle": unreal.InputModifierSwizzleAxis,     # swizzle: YXZ
           "deadzone": unreal.InputModifierDeadZone}[spec.split("_")[0]]
    m = unreal.new_object(cls)
    if spec.startswith("negate_"):
        for axis in "xyz":
            m.set_editor_property(axis, spec.endswith(axis))
    m.rename(None, imc)
    return m


def set_mappings(imc, mappings, append=False):
    """Replace all mappings of a context (append=True: add to them). mappings: [(action, key_name, [modifier specs])];
    key names are the engine's: W A S D C SpaceBar LeftShift LeftMouseButton Mouse2D Gamepad_Left2D Gamepad_Right2D
    Gamepad_FaceButton_Bottom Gamepad_RightTrigger Gamepad_LeftThumbstick …"""
    data = imc.get_editor_property("default_key_mappings")
    out = list(data.get_editor_property("mappings")) if append else []
    for action, key_name, mods in mappings:
        key = unreal.Key()
        key.import_text(key_name)
        m = unreal.EnhancedActionKeyMapping()
        m.set_editor_property("action", action)
        m.set_editor_property("key", key)
        m.set_editor_property("modifiers", [_modifier(imc, s) for s in mods])
        out.append(m)
    data.set_editor_property("mappings", out)
    imc.set_editor_property("default_key_mappings", data)


def create_default_input(folder):
    """IA_Move / IA_Look / IA_Jump + IMC_Default with keyboard, mouse and gamepad. Returns dict of the assets."""
    move = create_input_action("IA_Move", folder, "Axis2D")
    look = create_input_action("IA_Look", folder, "Axis2D")
    jump = create_input_action("IA_Jump", folder, "Boolean")
    imc = create_asset("IMC_Default", folder, unreal.InputMappingContext, unreal.InputMappingContext_Factory())
    set_mappings(imc, [
        (move, "W", ["swizzle"]), (move, "S", ["swizzle", "negate"]), (move, "D", []), (move, "A", ["negate"]),
        (move, "Gamepad_Left2D", ["deadzone"]),
        (look, "Mouse2D", ["negate_y"]), (look, "Gamepad_Right2D", ["deadzone", "negate_y"]),
        (jump, "SpaceBar", []), (jump, "Gamepad_FaceButton_Bottom", []),
    ])
    for a in (move, look, jump, imc):
        EAL.save_loaded_asset(a)
    return {"move": move, "look": look, "jump": jump, "imc": imc}


def describe_mappings(imc):
    """['W -> IA_Move [InputModifierSwizzleAxis]', …]"""
    return ["%s -> %s %s" % (m.get_editor_property("key").export_text(), m.get_editor_property("action").get_name(),
                             [type(x).__name__ for x in m.get_editor_property("modifiers")])
            for m in imc.get_editor_property("default_key_mappings").get_editor_property("mappings")]
```
<!-- ue-check:
R = "/Game/SkillTest/ue-3c"
inp = create_default_input(R + "/Input")
rows = describe_mappings(inp["imc"])
print("\n".join(rows))
assert len(rows) == 9 and inp["move"].get_editor_property("value_type") == unreal.InputActionValueType.AXIS2D
assert inp["jump"].get_editor_property("value_type") == unreal.InputActionValueType.BOOLEAN
assert rows[1] == "S -> IA_Move ['InputModifierSwizzleAxis', 'InputModifierNegate']"
neg = inp["imc"].get_editor_property("default_key_mappings").get_editor_property("mappings")[5].get_editor_property("modifiers")[0]
assert (neg.get_editor_property("x"), neg.get_editor_property("y")) == (False, True)
assert neg.get_outer() == inp["imc"]
-->

### 2. Character Blueprint: mesh, camera boom, movement
Native components of `Character` (`CapsuleComponent`, `Mesh`, `CharacterMovement`) are edited on the class default
object; components you add (boom, camera) are edited on their Blueprint templates. Both survive compiling and saving.

```python
BEL = unreal.BlueprintEditorLibrary
SDS = unreal.get_engine_subsystem(unreal.SubobjectDataSubsystem)
SOD = unreal.SubobjectDataBlueprintFunctionLibrary


def bp_components(bp):
    """{variable name: (handle, component template)} — native ones are the class default object's components."""
    out = {}
    for h in SDS.k2_gather_subobject_data_for_blueprint(bp):
        d = SOD.get_data(h)
        name = str(SOD.get_variable_name(d))
        if name != "None":
            out[name] = (h, SOD.get_object(d))
    return out


def bp_add_component(bp, parent_name, cls, name):
    parent = bp_components(bp)[parent_name][0]
    h, fail = SDS.add_new_subobject(unreal.AddNewSubobjectParams(parent_handle=parent, new_class=cls, blueprint_context=bp))
    if not str(fail) == "":
        raise RuntimeError("add %s: %s" % (name, fail))
    SDS.rename_subobject(h, unreal.Text(name))
    return SOD.get_object(SOD.get_data(h))


def create_character_blueprint(folder, name, mesh=None, view="third_person", arm_length=400.0, mesh_offset_z=-90.0,
                               mesh_yaw=-90.0):
    """Character Blueprint like the UE templates. view='third_person': CameraBoom (SpringArm, follows the control
    rotation) + FollowCamera, the character turns toward its movement. view='first_person': camera at eye height on
    the capsule, the character turns with the mouse. mesh: SkeletalMesh (feet at the capsule bottom: offset -90 for a
    96 cm half-height capsule; yaw -90 for meshes facing +Y, the usual for UE mannequins)."""
    path = folder + "/" + name
    if EAL.does_asset_exist(path):
        raise RuntimeError(path + " exists")
    f = unreal.BlueprintFactory()
    f.set_editor_property("parent_class", unreal.Character)
    bp = ASSET_TOOLS.create_asset(name, folder, unreal.Blueprint, f)
    cdo = unreal.get_default_object(bp.generated_class())
    if mesh is not None:
        cdo.mesh.set_skinned_asset_and_update(mesh)
        cdo.mesh.set_editor_property("relative_location", unreal.Vector(0, 0, mesh_offset_z))
        cdo.mesh.set_editor_property("relative_rotation", unreal.Rotator(yaw=mesh_yaw))
    mv = cdo.character_movement
    if view == "third_person":
        boom = bp_add_component(bp, "CapsuleComponent", unreal.SpringArmComponent, "CameraBoom")
        boom.set_editor_property("target_arm_length", arm_length)
        boom.set_editor_property("use_pawn_control_rotation", True)       # boom follows the mouse / right stick
        boom.set_editor_property("relative_location", unreal.Vector(0, 0, 60))
        cam = bp_add_component(bp, "CameraBoom", unreal.CameraComponent, "FollowCamera")
        cam.set_editor_property("use_pawn_control_rotation", False)
        cdo.set_editor_property("use_controller_rotation_yaw", False)     # body turns toward movement instead
        mv.set_editor_property("orient_rotation_to_movement", True)
        mv.set_editor_property("rotation_rate", unreal.Rotator(yaw=500))
    else:
        cam = bp_add_component(bp, "CapsuleComponent", unreal.CameraComponent, "FirstPersonCamera")
        cam.set_editor_property("relative_location", unreal.Vector(0, 0, 64))
        cam.set_editor_property("use_pawn_control_rotation", True)
        cdo.set_editor_property("use_controller_rotation_yaw", True)
        mv.set_editor_property("orient_rotation_to_movement", False)
    tune_movement(bp, max_walk_speed=500, jump_z_velocity=700, air_control=0.35, braking_deceleration_walking=2000)
    BEL.compile_blueprint(bp)
    return bp


def tune_movement(bp, **props):
    """Character Movement defaults: max_walk_speed, max_walk_speed_crouched, jump_z_velocity, air_control,
    gravity_scale, braking_deceleration_walking, ground_friction, max_acceleration, rotation_rate (Rotator),
    orient_rotation_to_movement, nav_agent_props …"""
    mv = unreal.get_default_object(bp.generated_class()).character_movement
    for k, v in props.items():
        mv.set_editor_property(k, v)


def tune_camera(bp, arm_length=None, lag=None, rotation_lag=None, socket_offset=None, fov=None):
    """Spring arm / camera feel. lag: camera position lag speed (0 = off, ~10 smooth); socket_offset: (x, y, z) for an
    over-the-shoulder view, e.g. (0, 50, 30); fov in degrees."""
    comps = bp_components(bp)
    boom = comps.get("CameraBoom", (None, None))[1]
    if boom is not None:
        if arm_length is not None:
            boom.set_editor_property("target_arm_length", arm_length)
        if lag is not None:
            boom.set_editor_property("enable_camera_lag", lag > 0)
            boom.set_editor_property("camera_lag_speed", lag)
        if rotation_lag is not None:
            boom.set_editor_property("enable_camera_rotation_lag", rotation_lag > 0)
            boom.set_editor_property("camera_rotation_lag_speed", rotation_lag)
        if socket_offset is not None:
            boom.set_editor_property("socket_offset", unreal.Vector(*socket_offset))
    if fov is not None:
        cam = next(c for _, c in comps.values() if isinstance(c, unreal.CameraComponent))
        cam.set_editor_property("field_of_view", fov)
```
<!-- ue-check:
R = "/Game/SkillTest/ue-3c"
TUT = "/Engine/Tutorial/SubEditors/TutorialAssets/Character/"
mesh = unreal.load_asset(TUT + "TutorialTPP")
bp = create_character_blueprint(R, "BP_Hero", mesh)
tune_camera(bp, arm_length=350, lag=12, socket_offset=(0, 50, 30), fov=80)
tune_movement(bp, max_walk_speed=420.0)
fp = create_character_blueprint(R, "BP_FirstPerson", None, view="first_person")
BEL.compile_blueprint(bp)
comps = bp_components(bp)
boom, cam = comps["CameraBoom"][1], comps["FollowCamera"][1]
parent = lambda n: str(SOD.get_variable_name(SOD.get_data(SOD.get_parent_handle(SOD.get_data(comps[n][0])))))
cdo = unreal.get_default_object(bp.generated_class())
print(sorted(comps), parent("CameraBoom"), parent("FollowCamera"), boom.get_editor_property("target_arm_length"),
      cdo.character_movement.get_editor_property("max_walk_speed"), cdo.mesh.get_skinned_asset().get_name())
assert parent("CameraBoom") == "CapsuleComponent" and parent("FollowCamera") == "CameraBoom"
assert boom.get_editor_property("target_arm_length") == 350 and boom.get_editor_property("enable_camera_lag")
assert cam.get_editor_property("field_of_view") == 80 and not cdo.get_editor_property("use_controller_rotation_yaw")
assert cdo.character_movement.get_editor_property("max_walk_speed") == 420 and cdo.character_movement.get_editor_property("orient_rotation_to_movement")
assert cdo.mesh.get_skinned_asset() == mesh and cdo.mesh.get_editor_property("relative_location").z == -90
fcdo = unreal.get_default_object(fp.generated_class())
assert "FirstPersonCamera" in bp_components(fp) and fcdo.get_editor_property("use_controller_rotation_yaw")
for a in (bp, fp):
    EAL.save_loaded_asset(a)
-->

### 3. Input logic in the Event Graph (helper)
Builds what the UE templates have: BeginPlay adds the mapping context to the local player; Move adds movement
relative to the camera's yaw; Look turns the controller; Jump / StopJumping on press / release. For an existing
character, read its graph first (`ue_blueprint_graph`) and only add what is missing.

```python
def _bp_lib():
    lib = getattr(unreal, "HoudiniAgentBlueprintLibrary", None)
    if lib is None:
        raise RuntimeError('Houdini Agent helper plugin not loaded: reopen UE with ue_setup(action="launch")')
    return lib


def _ok(result, what):
    if not result:
        raise RuntimeError("%s: %s" % (what, unreal.HoudiniAgentLandscapeLibrary.get_last_error()))
    return result


class Graph:
    """Small wrapper over the helper for one graph: nodes by class or function, pins as 'node.pin' wiring."""

    def __init__(self, bp, graph=None):
        self.bp, self.g = bp, graph or BEL.find_event_graph(bp)
        self.B, self.G = _bp_lib(), unreal.HoudiniAgentBlueprintGraphLibrary

    def event(self, name, x, y):
        return _ok(self.B.add_event_node(self.bp, self.g, name, unreal.Vector2D(x, y)), "event " + name)

    def call(self, owner, fn, x, y, **defaults):
        n = _ok(self.B.add_function_call_node(self.g, owner, fn, unreal.Vector2D(x, y)), "call " + fn)
        for pin, v in defaults.items():
            _ok(self.B.set_pin_default(n, pin, str(v)), "default " + pin)
        return n

    def node(self, class_path, x, y, **props):
        cls = _ok(unreal.load_class(None, class_path), "class " + class_path)
        return _ok(self.G.add_node_of_class(self.g, cls, {k: str(v) for k, v in props.items()}, unreal.Vector2D(x, y)), class_path)

    def var(self, name, x, y, set_=False):
        return _ok(self.B.add_variable_node(self.g, name, set_, unreal.Vector2D(x, y)), "variable " + name)

    def link(self, a, a_pin, b, b_pin):
        return _ok(self.B.connect_pins(a, a_pin, b, b_pin), "link %s -> %s" % (a_pin, b_pin))

    def out_pin(self, node, prefix):
        """Output pin whose name starts with prefix: cast outputs are named after the class in the editor's
        language ('AsPlayerController', 'As玩家控制器'), so never hard-code them."""
        for row in self.B.get_node_pins(node):
            name, rest = row.split(": ", 1)
            if rest.startswith("out") and name.startswith(prefix):
                return name
        raise RuntimeError("no output pin %s* on %s" % (prefix, node.get_name()))

    def chain(self, *nodes):
        for a, b in zip(nodes, nodes[1:]):
            self.link(a, "then", b, "execute")


def input_event(gr, action, x, y):
    """Enhanced Input event node for an action (pins: Triggered, Started, Completed …, ActionValue)."""
    return gr.node("/Script/InputBlueprintNodes.K2Node_EnhancedInputAction", x, y, InputAction=action.get_path_name())


def wire_character_input(bp, imc, move, look, jump):
    """Mapping context on BeginPlay + move / look / jump. Compiles; raises with the compiler errors."""
    gr, M = Graph(bp), unreal.MathLibrary
    # BeginPlay: Controller -> PlayerController -> EnhancedInputLocalPlayerSubsystem.AddMappingContext(imc)
    begin = gr.event("ReceiveBeginPlay", 0, -600)
    ctrl = gr.call(None, "GetController", 0, -450)
    cast = gr.node("/Script/BlueprintGraph.K2Node_DynamicCast", 250, -600, TargetType="/Script/Engine.PlayerController")
    sub = gr.node("/Script/BlueprintGraph.K2Node_GetSubsystemFromPC", 500, -450,
                  CustomClass="/Script/EnhancedInput.EnhancedInputLocalPlayerSubsystem")
    add = gr.call(unreal.EnhancedInputLocalPlayerSubsystem, "AddMappingContext", 750, -600)
    gr.link(ctrl, "ReturnValue", cast, "Object")
    gr.link(cast, gr.out_pin(cast, "As"), sub, "PlayerController")
    gr.link(sub, "ReturnValue", add, "self")
    _ok(gr.B.set_pin_default(add, "MappingContext", imc.get_path_name()), "mapping context")
    gr.chain(begin, cast, add)
    # Move: forward / right of the control rotation's yaw, scaled by the action value
    mv = input_event(gr, move, 0, 0)
    xy = gr.call(M, "BreakVector2D", 250, 150)
    rot = gr.call(None, "GetControlRotation", 0, 300)
    brk = gr.call(M, "BreakRotator", 250, 300)
    yaw = gr.call(M, "MakeRotator", 500, 300)
    fwd = gr.call(M, "GetForwardVector", 750, 250)
    right = gr.call(M, "GetRightVector", 750, 400)
    add_f = gr.call(None, "AddMovementInput", 1000, 0)
    add_r = gr.call(None, "AddMovementInput", 1300, 0)
    gr.link(mv, "ActionValue", xy, "InVec")
    gr.link(rot, "ReturnValue", brk, "InRot")
    gr.link(brk, "Yaw", yaw, "Yaw")
    gr.link(yaw, "ReturnValue", fwd, "InRot")
    gr.link(yaw, "ReturnValue", right, "InRot")
    gr.link(fwd, "ReturnValue", add_f, "WorldDirection")
    gr.link(xy, "Y", add_f, "ScaleValue")
    gr.link(right, "ReturnValue", add_r, "WorldDirection")
    gr.link(xy, "X", add_r, "ScaleValue")
    gr.link(mv, "Triggered", add_f, "execute")
    gr.chain(add_f, add_r)
    # Look: yaw from X, pitch from Y (the mapping already negates mouse Y)
    lk = input_event(gr, look, 0, 700)
    lxy = gr.call(M, "BreakVector2D", 250, 850)
    yaw_in = gr.call(None, "AddControllerYawInput", 500, 700)
    pitch_in = gr.call(None, "AddControllerPitchInput", 800, 700)
    gr.link(lk, "ActionValue", lxy, "InVec")
    gr.link(lxy, "X", yaw_in, "Val")
    gr.link(lxy, "Y", pitch_in, "Val")
    gr.link(lk, "Triggered", yaw_in, "execute")
    gr.chain(yaw_in, pitch_in)
    # Jump: Started -> Jump, Completed -> StopJumping
    jp = input_event(gr, jump, 0, 1100)
    gr.link(jp, "Started", gr.call(None, "Jump", 300, 1050), "execute")
    gr.link(jp, "Completed", gr.call(None, "StopJumping", 300, 1200), "execute")
    _ok(gr.B.compile_blueprint(bp), "compile " + bp.get_name())
    return bp
```
<!-- ue-check:
R = "/Game/SkillTest/ue-3c"
bp = unreal.load_asset(R + "/BP_Hero")
imc, move, look, jump = (unreal.load_asset(R + "/Input/" + n) for n in ("IMC_Default", "IA_Move", "IA_Look", "IA_Jump"))
wire_character_input(bp, imc, move, look, jump)
import json
g = json.loads(unreal.HoudiniAgentBlueprintGraphLibrary.describe_graph(BEL.find_event_graph(bp)))
fns = sorted({n["function"].split(".")[-1] for n in g["nodes"] if "function" in n})
linked = {n["name"]: [p["name"] for p in n["pins"] if p.get("links")] for n in g["nodes"]}
print(fns)
for bad in (lambda: Graph(bp).node("/Script/BlueprintGraph.K2Node_NoSuchNode", 0, 0),
            lambda: Graph(bp).call(None, "NoSuchFunction", 0, 0)):
    try:
        bad()
        raise AssertionError("accepted")
    except RuntimeError as e:
        print("error ->", str(e)[:80])
assert {"AddMappingContext", "AddMovementInput", "AddControllerYawInput", "AddControllerPitchInput", "Jump", "StopJumping"} <= set(fns)
cast = next(n for n in g["nodes"] if n["class"] == "DynamicCast")
assert len(linked[cast["name"]]) == 4, linked[cast["name"]]           # execute, then, Object, As<class>
assert sum(n["class"] == "EnhancedInputAction" for n in g["nodes"]) == 3
EAL.save_loaded_asset(bp)
-->

### 4. Game Mode and the level
```python
def create_game_mode(folder, name, pawn_bp, controller_class=None):
    """GameModeBase Blueprint whose default pawn is pawn_bp (a Blueprint or class)."""
    f = unreal.BlueprintFactory()
    f.set_editor_property("parent_class", unreal.GameModeBase)
    gm = create_asset(name, folder, unreal.Blueprint, f)
    cdo = unreal.get_default_object(gm.generated_class())
    pawn = pawn_bp.generated_class() if isinstance(pawn_bp, unreal.Blueprint) else pawn_bp
    cdo.set_editor_property("default_pawn_class", pawn)
    if controller_class is not None:
        cdo.set_editor_property("player_controller_class", controller_class)
    BEL.compile_blueprint(gm)
    EAL.save_loaded_asset(gm)
    return gm


def use_game_mode_in_level(gm, player_start=(0, 0, 100)):
    """World Settings > GameMode Override of the open level, plus a Player Start when the level has none.
    Save the level afterwards (an unsaved new level opens a Save As dialog: create it with a path)."""
    world = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_editor_world()
    ws = world.get_world_settings()
    ws.set_editor_property("default_game_mode", gm.generated_class())
    actors = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
    if not [a for a in actors.get_all_level_actors() if isinstance(a, unreal.PlayerStart)]:
        actors.spawn_actor_from_class(unreal.PlayerStart, unreal.Vector(*player_start))
    return ws
```
<!-- ue-check:
R = "/Game/SkillTest/ue-3c"
gm = create_game_mode(R, "GM_Hero", unreal.load_asset(R + "/BP_Hero"))
ws = use_game_mode_in_level(gm)
starts = [a for a in unreal.get_editor_subsystem(unreal.EditorActorSubsystem).get_all_level_actors() if isinstance(a, unreal.PlayerStart)]
pawn = unreal.get_default_object(gm.generated_class()).get_editor_property("default_pawn_class")
print(pawn, ws.get_editor_property("default_game_mode"), len(starts))
assert pawn == unreal.load_asset(R + "/BP_Hero").generated_class() and ws.get_editor_property("default_game_mode") == gm.generated_class()
assert len(starts) == 1
use_game_mode_in_level(gm)
assert len([a for a in unreal.get_editor_subsystem(unreal.EditorActorSubsystem).get_all_level_actors() if isinstance(a, unreal.PlayerStart)]) == 1
-->

### 5. Locomotion: Anim Blueprint driven by the character
The Anim Blueprint's Event Graph reads the pawn every frame (Event Blueprint Update Animation → Try Get Pawn Owner →
velocity length → `Speed`, movement component → `IsFalling` / `IsCrouching` → `bIsFalling` / `bIsCrouched`, base aim
rotation relative to the actor → `AimPitch` / `AimYaw`); its AnimGraph uses those variables (state machine API:
`ue-animation` recipe 5b). The pose runs state machine → **Slot** (montages play here; without a Slot node of the
montage's slot name `Play Anim Montage` does nothing) → Aim Offset (optional) → Output Pose. Blend Spaces, Aim Offsets
and montages themselves: `ue-animation` recipe 5c.

```python
def create_locomotion_anim_blueprint(folder, name, mesh, idle, walk, fall=None, walk_speed=10.0, crouch=None,
                                     aim_offset=None, slot="DefaultSlot"):
    """Anim Blueprint for mesh's skeleton: Speed / bIsFalling read from the owning pawn, state machine
    Idle <-> Walk (Speed > walk_speed) and Fall while bIsFalling. idle / walk / fall / crouch: AnimSequence or
    BlendSpace (a speed Blend Space as `walk` also covers idle). crouch: adds bIsCrouched and a Crouch state.
    aim_offset: Aim Offset asset (Yaw = X, Pitch = Y) fed by AimYaw / AimPitch. slot: the Slot node montages play in."""
    f = unreal.AnimBlueprintFactory()
    f.set_editor_property("target_skeleton", mesh.get_editor_property("skeleton"))
    f.set_editor_property("parent_class", unreal.AnimInstance)
    f.set_editor_property("preview_skeletal_mesh", mesh)
    abp = create_asset(name, folder, unreal.AnimBlueprint, f)
    variables = [("Speed", "real"), ("bIsFalling", "bool")]
    variables += [("bIsCrouched", "bool")] if crouch else []
    variables += [("AimPitch", "real"), ("AimYaw", "real")] if aim_offset else []
    for var, t in variables:
        BEL.add_member_variable(abp, var, BEL.get_basic_type_by_name(t))
    _ok(_bp_lib().compile_blueprint(abp), "compile")
    # Event Graph: update the variables from the pawn
    gr, M = Graph(abp), unreal.MathLibrary
    upd = gr.event("BlueprintUpdateAnimation", 0, 0)
    pawn = gr.call(unreal.AnimInstance, "TryGetPawnOwner", 0, 200)
    valid = gr.call(unreal.SystemLibrary, "IsValid", 250, 200)
    branch = gr.node("/Script/BlueprintGraph.K2Node_IfThenElse", 450, 0)
    vel = gr.call(unreal.Actor, "GetVelocity", 250, 350)
    length = gr.call(M, "VSize", 500, 350)
    set_speed = gr.var("Speed", 750, 0, set_=True)
    mvc = gr.call(unreal.Pawn, "GetMovementComponent", 250, 500)
    falling = gr.call(unreal.NavMovementComponent, "IsFalling", 500, 500)
    set_fall = gr.var("bIsFalling", 1000, 0, set_=True)
    gr.link(pawn, "ReturnValue", valid, "Object")
    gr.link(valid, "ReturnValue", branch, "Condition")
    gr.link(pawn, "ReturnValue", vel, "self")
    gr.link(vel, "ReturnValue", length, "A")
    gr.link(length, "ReturnValue", set_speed, "Speed")
    gr.link(pawn, "ReturnValue", mvc, "self")
    gr.link(mvc, "ReturnValue", falling, "self")
    gr.link(falling, "ReturnValue", set_fall, "bIsFalling")
    gr.chain(upd, branch)
    gr.link(branch, "then", set_speed, "execute")
    gr.chain(set_speed, set_fall)
    last = set_fall
    if crouch:
        crouching = gr.call(unreal.NavMovementComponent, "IsCrouching", 500, 650)
        set_crouch = gr.var("bIsCrouched", 1250, 0, set_=True)
        gr.link(mvc, "ReturnValue", crouching, "self")
        gr.link(crouching, "ReturnValue", set_crouch, "bIsCrouched")
        gr.chain(last, set_crouch)
        last = set_crouch
    if aim_offset:
        aim = gr.call(unreal.Pawn, "GetBaseAimRotation", 250, 800)
        facing = gr.call(unreal.Actor, "K2_GetActorRotation", 250, 950)
        delta = gr.call(M, "NormalizedDeltaRotator", 500, 850)
        parts = gr.call(M, "BreakRotator", 750, 850)
        set_pitch = gr.var("AimPitch", 1500, 0, set_=True)
        set_yaw = gr.var("AimYaw", 1750, 0, set_=True)
        gr.link(pawn, "ReturnValue", aim, "self")
        gr.link(pawn, "ReturnValue", facing, "self")
        gr.link(aim, "ReturnValue", delta, "A")
        gr.link(facing, "ReturnValue", delta, "B")
        gr.link(delta, "ReturnValue", parts, "InRot")
        gr.link(parts, "Pitch", set_pitch, "AimPitch")
        gr.link(parts, "Yaw", set_yaw, "AimYaw")
        gr.chain(last, set_pitch, set_yaw)
    # AnimGraph: state machine -> Slot -> (Aim Offset) -> Output Pose
    A = unreal.HoudiniAgentAnimGraphLibrary
    ag = _ok(A.get_anim_graph(abp), "anim graph")
    sm = _ok(A.add_state_machine(ag, "Locomotion", unreal.Vector2D(-900, 0), False), "state machine")
    slot_node = _ok(A.add_anim_node(ag, unreal.AnimGraphNode_Slot, None, unreal.Vector2D(-550, 0)), "slot")
    if slot != "DefaultSlot":
        _ok(gr.B.set_node_property(slot_node, "Node.SlotName", slot), "slot name")
    gr.link(sm, "Pose", slot_node, "Source")
    pose = slot_node
    if aim_offset:
        ao = _ok(A.add_anim_node(ag, None, aim_offset, unreal.Vector2D(-250, 0)), "aim offset")
        gr.link(slot_node, "Pose", ao, "BasePose")
        gr.link(_ok(gr.B.add_variable_node(ag, "AimYaw", False, unreal.Vector2D(-500, 200)), "AimYaw"), "AimYaw", ao, "X")
        gr.link(_ok(gr.B.add_variable_node(ag, "AimPitch", False, unreal.Vector2D(-500, 300)), "AimPitch"), "AimPitch", ao, "Y")
        pose = ao
    gr.link(pose, "Pose", A.get_result_node(ag), "Result")
    states = [("Idle", idle), ("Walk", walk), ("Fall", fall or idle)] + ([("Crouch", crouch)] if crouch else [])
    st = {s: _ok(A.add_state(sm, s, anim, unreal.Vector2D(350 * i, 200 * (i % 2))), "state " + s)
          for i, (s, anim) in enumerate(states)}
    rules = [("Idle", "Walk", "Speed > %g" % walk_speed), ("Walk", "Idle", "Speed <= %g" % walk_speed),
             ("Idle", "Fall", "bIsFalling"), ("Walk", "Fall", "bIsFalling"), ("Fall", "Idle", "!bIsFalling")]
    if crouch:
        rules += [("Idle", "Crouch", "bIsCrouched"), ("Walk", "Crouch", "bIsCrouched"), ("Crouch", "Idle", "!bIsCrouched")]
    for a, b, rule in rules:
        _ok(A.add_transition(st[a], st[b], rule, 0.2), "%s -> %s" % (a, b))
    _ok(_bp_lib().compile_blueprint(abp), "compile " + name)
    EAL.save_loaded_asset(abp)
    return abp


def set_character_anim_blueprint(bp, abp):
    """The character's Mesh plays this Anim Blueprint."""
    mesh = unreal.get_default_object(bp.generated_class()).mesh
    mesh.set_animation_mode(unreal.AnimationMode.ANIMATION_BLUEPRINT)
    mesh.set_anim_instance_class(abp.generated_class())
    BEL.compile_blueprint(bp)
```
<!-- ue-check:
R = "/Game/SkillTest/ue-3c"
TUT = "/Engine/Tutorial/SubEditors/TutorialAssets/Character/"
mesh = unreal.load_asset(TUT + "TutorialTPP")
idle, walk = unreal.load_asset(TUT + "Tutorial_Idle"), unreal.load_asset(TUT + "Tutorial_Walk_Fwd")
A, B = unreal.HoudiniAgentAnimGraphLibrary, unreal.HoudiniAgentBlueprintLibrary
abp = create_locomotion_anim_blueprint(R + "/Anim", "ABP_Hero", mesh, idle, walk)
sm_of = lambda a: next(n for n in B.get_graph_nodes(A.get_anim_graph(a)) if "StateMachine" in n.get_class().get_name())
desc = list(A.describe_state_machine(sm_of(abp)))
outline = unreal.HoudiniAgentBlueprintGraphLibrary.describe_blueprint(abp)
print("\n".join(desc)); print(list(B.get_node_pins(A.get_result_node(A.get_anim_graph(abp)))))
assert desc[0] == "entry -> Idle" and sum(" -> " in l for l in desc) == 6
assert "BlueprintUpdateAnimation" in outline or "Update Animation" in outline
assert any("Slot" in n.get_class().get_name() for n in B.get_graph_nodes(A.get_anim_graph(abp)))
bp = unreal.load_asset(R + "/BP_Hero")
set_character_anim_blueprint(bp, abp)
m = unreal.get_default_object(bp.generated_class()).mesh
assert m.get_editor_property("anim_class") == abp.generated_class()
EAL.save_loaded_asset(bp)
# crouch state + aim offset (the Aim Offset's poses: Mesh Space additive copies of the idle, see ue-animation 5c)
for n in ("AO_Center", "AO_Up"):
    EAL.duplicate_asset(TUT + "Tutorial_Idle", R + "/Anim/" + n)
    p = unreal.load_asset(R + "/Anim/" + n)
    p.set_editor_property("additive_anim_type", unreal.AdditiveAnimationType.AAT_ROTATION_OFFSET_MESH_SPACE)
    p.set_editor_property("ref_pose_type", unreal.AdditiveBasePoseType.ABPT_REF_POSE)
f = unreal.AimOffsetBlendSpaceFactoryNew(); f.set_editor_property("target_skeleton", mesh.get_editor_property("skeleton"))
ao = ASSET_TOOLS.create_asset("AO_Hero", R + "/Anim", unreal.AimOffsetBlendSpace, f)
assert A.set_blend_space_samples(ao, [unreal.load_asset(R + "/Anim/AO_Center"), unreal.load_asset(R + "/Anim/AO_Up")],
                                 [unreal.Vector(0, 0, 0), unreal.Vector(0, 90, 0)]), unreal.HoudiniAgentLandscapeLibrary.get_last_error()
full = create_locomotion_anim_blueprint(R + "/Anim", "ABP_HeroFull", mesh, idle, walk, crouch=idle, aim_offset=ao, slot="UpperBody")
d2 = list(A.describe_state_machine(sm_of(full)))
import json
eg = json.loads(unreal.HoudiniAgentBlueprintGraphLibrary.describe_graph(BEL.find_event_graph(full)))
ag = json.loads(unreal.HoudiniAgentBlueprintGraphLibrary.describe_graph(A.get_anim_graph(full)))
print("\n".join(d2)); print(sorted({n["class"] for n in ag["nodes"]}))
assert sum(" -> " in l for l in d2) == 9 and any(l.startswith("Idle -> Crouch [") for l in d2)
assert {"IsCrouching", "GetBaseAimRotation", "NormalizedDeltaRotator"} <= {n.get("function", "").split(".")[-1] for n in eg["nodes"]}
slot_n = next(n for n in ag["nodes"] if "Slot" in n["class"])
ao_n = next(n for n in ag["nodes"] if "RotationOffset" in n["class"])
assert all(any(p["name"] == pin and p.get("links") for p in ao_n["pins"]) for pin in ("X", "Y", "BasePose", "Pose"))
assert any(p["name"] == "Source" and p.get("links") for p in slot_n["pins"])
-->

### 6. Actions: attack montage, sprint, crouch
New Boolean actions in the mapping context, then the Character's Event Graph: attack plays a montage (`Play Anim
Montage`; the Anim Blueprint needs a Slot node with the montage's slot, recipe 5), sprint sets the movement component's
`Max Walk Speed` while held, crouch calls `Crouch` / `UnCrouch` while held (the movement component's
`nav_agent_props.can_crouch` must be on, and `max_walk_speed_crouched` / the capsule's crouched half-height apply).
The Anim Blueprint shows crouching with `crouch=` (recipe 5).

```python
def add_action_inputs(folder, imc):
    """IA_Attack (left mouse / right trigger), IA_Sprint (Left Shift / left stick click), IA_Crouch (C / right face
    button) added to the mapping context. Returns {'attack', 'sprint', 'crouch'}."""
    acts = {k: create_input_action(n, folder, "Boolean") for k, n in
            (("attack", "IA_Attack"), ("sprint", "IA_Sprint"), ("crouch", "IA_Crouch"))}
    set_mappings(imc, [(acts["attack"], "LeftMouseButton", []), (acts["attack"], "Gamepad_RightTrigger", []),
                       (acts["sprint"], "LeftShift", []), (acts["sprint"], "Gamepad_LeftThumbstick", []),
                       (acts["crouch"], "C", []), (acts["crouch"], "Gamepad_FaceButton_Right", [])], append=True)
    for a in list(acts.values()) + [imc]:
        EAL.save_loaded_asset(a)
    return acts


def member_set_node(gr, class_path, prop, x, y):
    """'Set <prop>' node for a property of another class (its target pin is self), e.g. CharacterMovementComponent
    MaxWalkSpeed."""
    ref = "(MemberParent=\"/Script/CoreUObject.Class'%s'\",MemberName=\"%s\")" % (class_path, prop)
    return gr.node("/Script/BlueprintGraph.K2Node_VariableSet", x, y, VariableReference=ref)


def wire_character_actions(bp, attack=None, sprint=None, crouch=None, sprint_speed=800.0, walk_speed=None,
                           crouch_speed=250.0):
    """attack: (input action, AnimMontage) -> Play Anim Montage on press. sprint: input action held -> Max Walk
    Speed = sprint_speed, back to walk_speed (default: the current default) on release. crouch: input action held ->
    Crouch / UnCrouch, enables crouching on the movement component. Compiles."""
    gr = Graph(bp)
    mv = unreal.get_default_object(bp.generated_class()).character_movement
    y = 1500
    if attack:
        ia, montage = attack
        ev = input_event(gr, ia, 0, y)
        play = gr.call(None, "PlayAnimMontage", 350, y)
        _ok(gr.B.set_pin_default(play, "AnimMontage", montage.get_path_name()), "montage")
        gr.link(ev, "Started", play, "execute")
        y += 350
    if sprint:
        walk_speed = walk_speed or mv.get_editor_property("max_walk_speed")
        ev = input_event(gr, sprint, 0, y)
        comp = gr.var("CharacterMovement", 300, y + 200)
        for pin, speed, dy in (("Started", sprint_speed, 0), ("Completed", walk_speed, 150)):
            s = member_set_node(gr, "/Script/Engine.CharacterMovementComponent", "MaxWalkSpeed", 600, y + dy)
            _ok(gr.B.set_pin_default(s, "MaxWalkSpeed", str(float(speed))), "speed")
            gr.link(comp, "CharacterMovement", s, "self")
            gr.link(ev, pin, s, "execute")
        y += 350
    if crouch:
        nav = mv.get_editor_property("nav_agent_props")
        nav.set_editor_property("can_crouch", True)
        mv.set_editor_property("nav_agent_props", nav)
        mv.set_editor_property("max_walk_speed_crouched", crouch_speed)
        ev = input_event(gr, crouch, 0, y)
        gr.link(ev, "Started", gr.call(None, "Crouch", 350, y), "execute")
        gr.link(ev, "Completed", gr.call(None, "UnCrouch", 350, y + 150), "execute")
    _ok(gr.B.compile_blueprint(bp), "compile " + bp.get_name())
    return bp
```
<!-- ue-check:
R = "/Game/SkillTest/ue-3c"
TUT = "/Engine/Tutorial/SubEditors/TutorialAssets/Character/"
bp, imc = unreal.load_asset(R + "/BP_Hero"), unreal.load_asset(R + "/Input/IMC_Default")
acts = add_action_inputs(R + "/Input", imc)
f = unreal.AnimMontageFactory(); f.set_editor_property("source_animation", unreal.load_asset(TUT + "Tutorial_Idle"))
montage = ASSET_TOOLS.create_asset("AM_Attack", R + "/Anim", unreal.AnimMontage, f)
wire_character_actions(bp, attack=(acts["attack"], montage), sprint=acts["sprint"], crouch=acts["crouch"])
rows = describe_mappings(imc)
print(rows[9:])
assert len(rows) == 15 and rows[0].startswith("W -> IA_Move") and rows[9] == "LeftMouseButton -> IA_Attack []"
import json
g = json.loads(unreal.HoudiniAgentBlueprintGraphLibrary.describe_graph(BEL.find_event_graph(bp)))
fns = {n["function"].split(".")[-1] for n in g["nodes"] if "function" in n}
sets = [n for n in g["nodes"] if n["class"] == "VariableSet"]
print(sorted(fns), [(p["name"], p.get("default"), p.get("links")) for n in sets for p in n["pins"] if p["name"] in ("MaxWalkSpeed", "self")])
assert {"PlayAnimMontage", "Crouch", "UnCrouch"} <= fns and len(sets) == 2
assert all(any(p["name"] == "self" and p.get("links") for p in n["pins"]) for n in sets)
play = next(n for n in g["nodes"] if n.get("function", "").endswith("PlayAnimMontage"))
assert any(p["name"] == "AnimMontage" and "AM_Attack" in str(p.get("default")) for p in play["pins"]), play["pins"]
mv = unreal.get_default_object(bp.generated_class()).character_movement
assert mv.get_editor_property("nav_agent_props").get_editor_property("can_crouch") and mv.get_editor_property("max_walk_speed_crouched") == 250
EAL.save_loaded_asset(bp)
-->

### 7. Camera feel: lag, shakes, first-person arms
Boom lag and rotation lag: `tune_camera(bp, lag=10, rotation_lag=12)` (recipe 2). Camera shakes are Blueprints of
`DefaultCameraShakeBase` whose root pattern (Perlin noise, wave oscillator, sequence) holds the motion; they start on
the local player's camera manager. A first-person body uses two meshes: arms on the camera seen only by the owner,
and the full body hidden from the owner (still casting its shadow).

```python
def create_camera_shake(folder, name, duration=0.3, location_amplitude=4.0, rotation_amplitude=1.5, frequency=12.0):
    """Camera Shake Blueprint with a Perlin noise pattern (duration in seconds; amplitude in cm / degrees)."""
    f = unreal.BlueprintFactory()
    f.set_editor_property("parent_class", unreal.DefaultCameraShakeBase)
    bp = create_asset(name, folder, unreal.Blueprint, f)
    cdo = unreal.get_default_object(bp.generated_class())
    p = unreal.new_object(unreal.PerlinNoiseCameraShakePattern)     # transient, set, then moved into the shake
    p.set_editor_property("duration", duration)
    for axes, amp in ((("x", "y", "z"), location_amplitude), (("pitch", "yaw", "roll"), rotation_amplitude)):
        for axis in axes:
            n = p.get_editor_property(axis)
            n.set_editor_property("amplitude", amp)
            n.set_editor_property("frequency", frequency)
            p.set_editor_property(axis, n)
    p.rename(None, cdo)
    cdo.set_root_shake_pattern(p)
    BEL.compile_blueprint(bp)
    EAL.save_loaded_asset(bp)
    return bp


def play_camera_shake_on(bp, shake_bp, event="OnLanded", scale=1.0):
    """Start the shake on the local player's camera when `event` fires: an event name ('OnLanded' = touching ground
    after a jump / fall, 'ReceiveBeginPlay' …) or an input action (on press). Compiles."""
    gr = Graph(bp)
    if isinstance(event, unreal.InputAction):
        ev, out = input_event(gr, event, 0, 2800), "Started"
    else:
        ev, out = gr.event(event, 0, 2800), "then"
    cam = gr.call(unreal.GameplayStatics, "GetPlayerCameraManager", 250, 2950)
    start = gr.call(unreal.PlayerCameraManager, "StartCameraShake", 500, 2800, Scale=scale)
    _ok(gr.B.set_pin_default(start, "ShakeClass", shake_bp.generated_class().get_path_name()), "shake class")
    gr.link(cam, "ReturnValue", start, "self")
    gr.link(ev, out, start, "execute")
    _ok(gr.B.compile_blueprint(bp), "compile " + bp.get_name())


def add_first_person_arms(bp, arms_mesh, offset=(0, 0, -150), yaw=-90.0, anim_blueprint=None):
    """'Arms' skeletal mesh on the first-person camera (recipe 2, view='first_person'), visible only to the owner;
    the body mesh is hidden from the owner but keeps casting its shadow."""
    arms = bp_add_component(bp, "FirstPersonCamera", unreal.SkeletalMeshComponent, "Arms")
    arms.set_skinned_asset_and_update(arms_mesh)
    arms.set_editor_property("relative_location", unreal.Vector(*offset))
    arms.set_editor_property("relative_rotation", unreal.Rotator(yaw=yaw))
    arms.set_editor_property("only_owner_see", True)
    arms.set_editor_property("cast_shadow", False)
    if anim_blueprint is not None:
        arms.set_animation_mode(unreal.AnimationMode.ANIMATION_BLUEPRINT)
        arms.set_anim_instance_class(anim_blueprint.generated_class())
    body = unreal.get_default_object(bp.generated_class()).mesh
    body.set_editor_property("owner_no_see", True)
    body.set_editor_property("cast_hidden_shadow", True)
    BEL.compile_blueprint(bp)
    return arms
```
<!-- ue-check:
R = "/Game/SkillTest/ue-3c"
TUT = "/Engine/Tutorial/SubEditors/TutorialAssets/Character/"
bp = unreal.load_asset(R + "/BP_Hero")
tune_camera(bp, lag=10, rotation_lag=12)
boom = bp_components(bp)["CameraBoom"][1]
assert boom.get_editor_property("enable_camera_rotation_lag") and boom.get_editor_property("camera_rotation_lag_speed") == 12
shake = create_camera_shake(R, "CS_Land", duration=0.25)
BEL.compile_blueprint(shake)
pat = unreal.get_default_object(shake.generated_class()).get_root_shake_pattern()
print(pat, pat.get_editor_property("duration"), pat.get_editor_property("pitch").get_editor_property("amplitude"))
assert isinstance(pat, unreal.PerlinNoiseCameraShakePattern) and abs(pat.get_editor_property("duration") - 0.25) < 1e-6
assert pat.get_outer() == unreal.get_default_object(shake.generated_class())
play_camera_shake_on(bp, shake, "OnLanded")
play_camera_shake_on(bp, shake, unreal.load_asset(R + "/Input/IA_Attack"), scale=0.5)
import json
g = json.loads(unreal.HoudiniAgentBlueprintGraphLibrary.describe_graph(BEL.find_event_graph(bp)))
starts = [n for n in g["nodes"] if n.get("function", "").endswith("StartCameraShake")]
print([(p["name"], p.get("default"), p.get("links")) for n in starts for p in n["pins"] if p["name"] in ("ShakeClass", "Scale", "execute")])
assert len(starts) == 2 and all(any(p["name"] == "ShakeClass" and "CS_Land" in str(p.get("default")) for p in n["pins"]) for n in starts)
assert all(any(p["name"] == "execute" and p.get("links") for p in n["pins"]) for n in starts)
assert any(n.get("event") == "OnLanded" for n in g["nodes"])
fp = unreal.load_asset(R + "/BP_FirstPerson")
arms = add_first_person_arms(fp, unreal.load_asset(TUT + "TutorialTPP"))
comps = bp_components(fp)
parent = str(SOD.get_variable_name(SOD.get_data(SOD.get_parent_handle(SOD.get_data(comps["Arms"][0])))))
body = unreal.get_default_object(fp.generated_class()).mesh
print(sorted(comps), parent, comps["Arms"][1].get_editor_property("only_owner_see"), body.get_editor_property("owner_no_see"))
assert parent == "FirstPersonCamera" and comps["Arms"][1].get_editor_property("only_owner_see") and comps["Arms"][1].get_skinned_asset() is not None
assert body.get_editor_property("owner_no_see") and body.get_editor_property("cast_hidden_shadow")
for a in (bp, fp, shake):
    EAL.save_loaded_asset(a)
-->

## Pitfalls & limits
- Set an Input Action's `value_type` before placing its event node; changing it later leaves the node's Action Value
  pin with the old type until the node is refreshed (delete and re-add it).
- Mapping modifiers are instanced objects. `unreal.new_object(cls, outer=imc)` makes a template whose settings
  (Negate's x / y / z) cannot be set; create it transient, set it, `rename(None, imc)` (as `_modifier` does), and
  assign the whole `mappings` array back through `default_key_mappings`. A modifier left in the transient package is
  not saved; editing a mapping returned by `map_key` does not stick.
- Third-person needs all three: boom `use_pawn_control_rotation` on, pawn `use_controller_rotation_yaw` off,
  movement `orient_rotation_to_movement` on. Otherwise the character spins with the mouse or the camera does not orbit.
- The mapping context must be added for the local player (BeginPlay above, or in a Player Controller); without it no
  input event fires, and nothing reports an error.
- `Play Anim Montage` returns 0 and nothing moves when the Anim Blueprint has no Slot node with the montage's slot
  (`DefaultSlot` unless changed): recipe 5 always adds one. A montage on another slot (`UpperBody`) needs that slot
  name on the node.
- `Crouch` is ignored unless the movement component's `nav_agent_props.can_crouch` is on (recipe 6 turns it on).
- Sprint / crouch / attack set in the Character's graph run on the local machine; for multiplayer the speed change
  must also run on the server (a Run on Server custom event), not covered here.
- Instanced sub-objects (mapping modifiers, a camera shake's root pattern) created with an outer are templates whose
  settings cannot be edited: create them transient, set them, then `rename(None, owner)` — as the recipes do.
- Mouse look feels inverted: flip `negate_y` on the `Mouse2D` mapping, not the graph.
- A new level's Game Mode comes from World Settings (override) or Project Settings > Maps & Modes; the override above
  only affects the open level.
- Headless (`-nullrhi`) editors crash when spawning actors with skeletal meshes (characters): place the character in
  a normal editor, or let the Game Mode spawn it on Play.
