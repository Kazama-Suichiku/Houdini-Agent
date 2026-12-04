# -*- coding: utf-8 -*-
"""UE C++ 工程处理（不需要 UE）：建模块 / 类、改动选路、编译错误解析、内存安全检查、源码检查点。"""
import json
import time

import pytest

from houdini_agent.plugins.unreal import cpp


@pytest.fixture
def proj(tmp_path):
    p = tmp_path / "MyGame" / "MyGame.uproject"
    p.parent.mkdir()
    p.write_text(json.dumps({"FileVersion": 3, "EngineAssociation": "5.7", "Plugins": []}), encoding="utf-8")
    return str(p)


def test_blueprint_project_gets_primary_module_and_targets(proj):
    r = cpp.add_module(proj)
    assert r["primary"] and r["module"] == "MyGame"
    data = json.loads(open(proj, encoding="utf-8").read())
    assert data["Modules"] == [{"Name": "MyGame", "Type": "Runtime", "LoadingPhase": "Default"}]
    assert cpp.editor_target(proj) == "MyGameEditor"
    m = cpp.modules(proj)[0]
    assert m["deps"]["public"] == ["Core", "CoreUObject", "Engine", "InputCore"] and m["split"]
    src = (m["dir"] / "Private" / "MyGame.cpp").read_text()
    assert 'IMPLEMENT_PRIMARY_GAME_MODULE(FDefaultGameModuleImpl, MyGame, "MyGame")' in src
    # 第二个模块：登记进已有 Target 的 ExtraModuleNames
    cpp.add_module(proj, "MyTools")
    assert 'ExtraModuleNames.Add("MyTools");' in (m["dir"].parent / "MyGameEditor.Target.cs").read_text()
    with pytest.raises(ValueError):
        cpp.add_module(proj, "MyTools")


def test_new_actor_class_and_dependency(proj):
    cpp.add_module(proj)
    r = cpp.new_class(proj, "AWeapon", cpp.common_parent("Actor"), folder="Gameplay")
    h = open(r["header"], encoding="utf-8").read()
    c = open(r["source"], encoding="utf-8").read()
    assert r["class"] == "AWeapon" and r["header"].replace("\\", "/").endswith("Public/Gameplay/Weapon.h")
    assert '#include "GameFramework/Actor.h"' in h and '#include "Weapon.generated.h"' in h
    assert "class MYGAME_API AWeapon : public AActor" in h and "GENERATED_BODY()" in h
    assert '#include "Gameplay/Weapon.h"' in c and "PrimaryActorTick.bCanEverTick = false;" in c
    # 父类在别的模块（UMG）：自动加依赖
    r = cpp.new_class(proj, "HealthBar", cpp.common_parent("UserWidget"))
    assert r["class"] == "UHealthBar" and "added_dependency" in r
    assert "UMG" in cpp.modules(proj)[0]["deps"]["public"]
    # 工程里的类做父类
    r = cpp.new_class(proj, "Rifle", cpp.project_parent(proj, "Weapon"))
    assert "class MYGAME_API ARifle : public AWeapon" in open(r["header"], encoding="utf-8").read()
    assert '#include "Gameplay/Weapon.h"' in open(r["header"], encoding="utf-8").read()
    with pytest.raises(ValueError):
        cpp.new_class(proj, "Weapon", cpp.common_parent("Actor"))


def test_build_route(proj):
    cpp.add_module(proj)
    r = cpp.new_class(proj, "Door", cpp.common_parent("Actor"))
    ch = cpp.changes(proj)
    assert ch["route"] == "full" and "模块还没编译过" in ch["full_reasons"]
    dll = cpp.Path(proj).parent / "Binaries" / "Win64" / "UnrealEditor-MyGame.dll"
    dll.parent.mkdir(parents=True)
    dll.write_bytes(b"")
    cpp.record_build(proj, "full", "test")
    assert cpp.changes(proj)["route"] == "none"
    with open(r["source"], "a", encoding="utf-8") as f:
        f.write("\n// tweak\n")
    ch = cpp.changes(proj)
    assert ch["route"] == "live" and ch["modified"]
    with open(r["header"], "a", encoding="utf-8") as f:
        f.write("\n")
    ch = cpp.changes(proj)
    assert ch["route"] == "full" and any("头文件" in x for x in ch["full_reasons"])
    cpp.record_build(proj, "live", "test")
    assert cpp.changes(proj)["live_patches_not_on_disk"]


def test_snapshot_restore(proj):
    cpp.add_module(proj)
    r = cpp.new_class(proj, "Door", cpp.common_parent("Actor"))
    cid = cpp.record_build(proj, "full", "good")
    open(r["source"], "w", encoding="utf-8").write("broken")
    extra = cpp.new_class(proj, "Window", cpp.common_parent("Actor"))
    res = cpp.restore_snapshot(proj, cid)
    assert "Door.cpp" in " ".join(res["written"]) and len(res["removed"]) == 2
    assert "PrimaryActorTick" in open(r["source"], encoding="utf-8").read()
    import os
    assert not os.path.exists(extra["header"])
    # 恢复前的状态也存了，可以再恢复回来
    cpp.restore_snapshot(proj, res["undo_checkpoint"])
    assert open(r["source"], encoding="utf-8").read() == "broken" and os.path.exists(extra["header"])
    for _ in range(cpp.KEEP_SNAPSHOTS + 2):
        cpp.save_snapshot(proj, "x")
    snaps = cpp.list_snapshots(proj)
    assert len(snaps) == cpp.KEEP_SNAPSHOTS
    # 存满时恢复最旧的一份：恢复前存的那份不能把它挤掉
    res = cpp.restore_snapshot(proj, snaps[-1]["id"])
    assert res["restored"] == snaps[-1]["id"]


def test_parse_errors(tmp_path):
    src = tmp_path / "Door.cpp"
    src.write_text("a\nb\nGetWorld()->Foo();\nd\n", encoding="utf-8")
    text = "\n".join([
        "[3/7] Compile [x64] Door.cpp",
        "%s(3,14): error C2039: “Foo”: 不是“UWorld”的成员" % src,
        "%s(3,14): error C2039: “Foo”: 不是“UWorld”的成员" % src,     # 重复的只算一次
        "%s(2): Error: Unrecognized specifier 'BlueprintCallabel'" % src,
        "Module.MyGame.cpp.obj : error LNK2019: unresolved external symbol \"UHealthBar::StaticClass\" referenced",
        "UnrealEditor-MyGame.dll : fatal error LNK1120: 1 unresolved externals",
        "Result: Failed (OtherCompilationError)",
        "ERROR: Unable to build while Live Coding is active. Exit the editor and game, or press Ctrl+Alt+F11",
    ])
    errors, total = cpp.parse_errors(text)
    assert total == 5
    c2039 = errors[0]
    assert c2039["code"] == "C2039" and c2039["line"] == 3 and ">    3| GetWorld()->Foo();" in c2039["snippet"] and c2039["hint"]
    assert errors[1]["code"] == "UHT"
    assert errors[2]["code"] == "LNK2019" and "Build.cs" in errors[2]["hint"]
    assert "Live Coding" in errors[4]["hint"]


def test_lint(tmp_path):
    h = tmp_path / "Door.h"
    h.write_text("""#pragma once
UCLASS()
class ADoor : public AActor
{
	GENERATED_BODY()
public:
	UPROPERTY(EditAnywhere)
	TObjectPtr<UStaticMeshComponent> Mesh;

	AActor* Target;
	TArray<UMaterialInterface*> Materials;
	TWeakObjectPtr<AActor> Watcher;
	void Open(AActor* Who);
	AActor* GetTarget() const { AActor* Local = nullptr; return Local; }
};
""", encoding="utf-8")
    c = tmp_path / "Door.cpp"
    c.write_text("void ADoor::BeginPlay()\n{\n\tUObject* O = new UObject();\n\tPrimaryActorTick.bCanEverTick = true;\n}\n", encoding="utf-8")
    issues = cpp.lint([h, c])
    rules = [(i["rule"], i["line"]) for i in issues]
    assert rules == [("uobject-pointer-without-uproperty", 10), ("uobject-pointer-without-uproperty", 11),
                     ("new-uobject", 3), ("tick-enabled", 4)]


def test_parallel_actions_follow_free_memory(monkeypatch):
    monkeypatch.setattr(cpp.sysmem, "free_commit_gb", lambda: 21.0)
    monkeypatch.setattr(cpp.os, "cpu_count", lambda: 32)
    assert cpp.parallel_actions() == 6
    monkeypatch.setattr(cpp.sysmem, "free_commit_gb", lambda: 7.0)
    assert cpp.parallel_actions() == 1


def test_build_refuses_when_memory_low(proj, monkeypatch, tmp_path):
    cpp.add_module(proj)
    monkeypatch.setattr(cpp.sysmem, "free_commit_gb", lambda: 6.0)
    r = cpp.run_ubt(str(tmp_path), proj, tmp_path / "b.log")
    assert not r["success"] and "可提交内存" in r["note"]


def test_cpp_tools_registered():
    from houdini_agent.plugins.unreal import agent_tools
    names = {t["function"]["name"] for t in agent_tools.TOOLS}
    assert {"ue_cpp_info", "ue_cpp_new_class", "ue_cpp_build", "ue_cpp_restore"} <= names
    assert "ue_cpp_info" in agent_tools.READONLY and "ue_cpp_build" in agent_tools.CONFIRM
    assert time.time()
