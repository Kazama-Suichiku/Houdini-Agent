# -*- coding: utf-8 -*-
"""UE Python API 索引（ue_api_search / describe / categories）：分类规则、弃用识别、排序。"""

import types

import pytest

from houdini_agent.plugins.unreal import api_index as ai


def _fake_unreal():
    u = types.ModuleType("unreal")

    class _Path:
        def __init__(self, p):
            self.p = p

        def get_path_name(self):
            return self.p

    class Object:
        pass

    class StructBase:
        pass

    class EnumBase:
        pass

    def uclass(name, module, base=Object, doc="", **members):
        cls = type(name, (base,), dict(members, __doc__=doc))
        cls.static_class = staticmethod(lambda: _Path("/Script/%s.%s" % (module, name)))
        return cls

    def m(doc):
        def f(*a):
            pass
        f.__doc__ = doc
        return f

    u.Object, u.StructBase, u.EnumBase = Object, StructBase, EnumBase
    u.Actor = uclass("Actor", "Engine", doc="Actor", actor_guid=m("guid"), spawn_collision_handling_method=m("x"))
    u.EditorActorSubsystem = uclass("EditorActorSubsystem", "UnrealEd", doc="Editor actor subsystem",
                                    spawn_actor_from_class=m("x.spawn_actor_from_class(actor_class, location) -> Actor\r\nSpawn"))
    u.EditorStaticMeshLibrary = uclass("EditorStaticMeshLibrary", "EditorScriptingUtilities", doc="old",
                                       set_lods=m("deprecated: use StaticMeshEditorSubsystem"),
                                       get_lod_count=m("deprecated: use StaticMeshEditorSubsystem"))
    u.StaticMeshEditorSubsystem = uclass("StaticMeshEditorSubsystem", "StaticMeshEditor", doc="Static mesh subsystem",
                                         set_lods=m("x.set_lods(static_mesh, options) -> int"))
    u.PCGGraph = uclass("PCGGraph", "PCG", doc="PCGGraph", add_edge=m("x.add_edge(from_, from_pin_label, to, to_pin_label) -> PCGNode"))
    u.PCGBaseSubgraphNode = uclass("PCGBaseSubgraphNode", "PCG", doc="sub")
    u.PointLight = uclass("PointLight", "Engine", doc="light")
    u.Material = uclass("Material", "Engine", doc="material")
    u.WaterBodyRiver = uclass("WaterBodyRiver", "Water", doc="river")
    u.ActorHitSignature = type("ActorHitSignature", (type("MulticastDelegateBase", (), {}),), {})
    u.load_asset = m("load_asset(name) -> Object")
    return u


@pytest.fixture
def ue():
    ai._INDEX["items"] = None
    yield _fake_unreal()
    ai._INDEX["items"] = None


def test_categorize_rules():
    assert ai.categorize("PCGGraph", "PCG", []) == "pcg"
    assert ai.categorize("WaterBodyRiver", "Water", []) == "landscape"
    assert ai.categorize("PointLight", "Engine", ["Light", "Actor"]) == "light"
    assert ai.categorize("StaticMeshActor", "Engine", ["Actor"]) == "mesh"
    assert ai.categorize("MaterialInstanceConstant", "Engine", []) == "material"
    assert ai.categorize("X", "", ["MulticastDelegateBase"]) == "delegate"
    assert ai.categorize("load_asset", "", []) == "python"
    assert ai.categorize("HoudiniAgentLandscapeLibrary", "HoudiniAgentUE", []) == "landscape"
    assert ai.categorize("HoudiniAgentEditorLibrary", "HoudiniAgentUE", []) == "editor"
    assert ai.categorize("HoudiniAgentBlueprintLibrary", "HoudiniAgentUE", []) == "blueprint"
    assert ai.categorize("HoudiniAgentNiagaraLibrary", "HoudiniAgentUE", []) == "niagara"
    assert ai.categorize("HoudiniAgentAnimGraphLibrary", "HoudiniAgentUE", []) == "anim"
    assert ai.categorize("K2Node_CallFunction", "BlueprintGraph", []) == "blueprint"
    assert ai.categorize("SubobjectDataSubsystem", "SubobjectDataInterface", []) == "blueprint"


def test_search_ranks_entry_points_and_hides_deprecated(ue):
    r = ai.search(ue, "pcg graph")["results"]
    assert r[0]["name"] == "PCGGraph"                        # 拼起来等于类名
    r = ai.search(ue, "spawn actor")["results"]
    assert r[0]["name"] == "EditorActorSubsystem" and r[0]["matching_members"] == ["spawn_actor_from_class"]
    r = ai.search(ue, "lods")["results"]
    names = [x["name"] for x in r]
    assert names.index("StaticMeshEditorSubsystem") < names.index("EditorStaticMeshLibrary")
    old = next(x for x in r if x["name"] == "EditorStaticMeshLibrary")
    assert old["deprecated"] and old["matching_members"] == []     # 弃用成员不当作命中
    assert ai.search(ue, "pcg", category="landscape")["total"] == 0


def test_describe_and_categories(ue):
    d = ai.describe(ue, "PCGGraph")
    assert d["category"] == "pcg" and d["methods"][0]["signature"] == "x.add_edge(from_, from_pin_label, to, to_pin_label) -> PCGNode"
    d = ai.describe(ue, "EditorActorSubsystem.spawn_actor_from_class")
    assert "\r" not in d["doc"] and d["doc"].startswith("x.spawn_actor_from_class")
    d = ai.describe(ue, "EditorStaticMeshLibrary")
    assert all(m.get("deprecated") for m in d["methods"])
    assert "error" in ai.describe(ue, "Nope")
    cats = ai.categories(ue)
    assert "StaticMeshEditorSubsystem" in cats["geometry"]["entry_points"]
    assert "EditorStaticMeshLibrary" not in cats["editor"]["entry_points"]
