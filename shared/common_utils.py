"""
Shared Utilities for Houdini Agent
"""

import os
import sys

def get_repo_root(start_dir=None):
    """源码仓库根目录（向上找 README.md）；安装版里找不到，返回 None。"""
    try:
        current = start_dir or os.path.dirname(os.path.abspath(__file__))
        while True:
            if os.path.exists(os.path.join(current, "README.md")):
                return current
            parent = os.path.dirname(current)
            if parent == current:
                break
            current = parent
    except Exception:
        pass
    return None


_migrated = False


def _migrate_from_install_dir(root):
    """旧版把 config/、cache/ 放在安装目录的 _internal 下，全量更新换掉 _internal 时会一起丢。
    第一次启动新版时把还在的（_internal 或刚换下来的 _update_bak/_internal）搬到用户数据目录。"""
    global _migrated
    if _migrated or not getattr(sys, "frozen", False):
        return
    _migrated = True
    import shutil
    exe_dir = os.path.dirname(os.path.abspath(sys.executable))
    for name in ("config", "cache"):
        dst = os.path.join(root, name)
        for src in (os.path.join(exe_dir, "_internal", name),
                    os.path.join(exe_dir, "_update_bak", "_internal", name)):
            if not os.path.isdir(src):
                continue
            os.makedirs(dst, exist_ok=True)
            for entry in os.listdir(src):
                target = os.path.join(dst, entry)
                if not os.path.exists(target):
                    try:
                        shutil.move(os.path.join(src, entry), target)
                    except Exception as e:
                        print("迁移 %s 失败: %s" % (entry, e))


def get_data_root():
    """config/ 和 cache/ 的上级目录：源码仓库里是仓库根；安装版是用户数据目录
    （%LOCALAPPDATA%/HoudiniAgent）。安装目录会被更新整体替换，不能放用户数据。"""
    repo = get_repo_root()
    if repo:
        return repo
    from houdini_agent.utils.app_dirs import data_root
    root = str(data_root())
    _migrate_from_install_dir(root)
    return root


def get_config_dir():
    """统一配置目录: <data_root>/config"""
    config_dir = os.path.join(get_data_root(), "config")
    os.makedirs(config_dir, exist_ok=True)
    return config_dir


def get_cache_dir():
    """统一缓存目录: <data_root>/cache"""
    cache_dir = os.path.join(get_data_root(), "cache")
    os.makedirs(cache_dir, exist_ok=True)
    return cache_dir


def load_config(config_name, dcc_type=None):
    """加载配置文件
    
    Args:
        config_name: 配置名称
        dcc_type: DCC 类型 ('houdini', 'maya')，如果为 None 则加载共享配置
    """
    config_dir = get_config_dir()
    
    if dcc_type:
        config_file = f"{dcc_type}_{config_name}.ini"
    else:
        config_file = f"{config_name}.ini"
    
    config_path = os.path.join(config_dir, config_file)
    config = {}
    
    if os.path.exists(config_path):
        try:
            with open(config_path, "r", encoding="utf-8") as f:
                lines = f.readlines()
                for line in lines:
                    if ":" in line:
                        key, value = line.strip().split(":", 1)
                        config[key] = value
        except Exception as e:
            print(f"加载配置失败: {e}")
    
    return config, config_path

def save_config(config_name, config, dcc_type=None):
    """保存配置文件
    
    Args:
        config_name: 配置名称
        config: 配置字典
        dcc_type: DCC 类型 ('houdini', 'maya')
    """
    config_dir = get_config_dir()
    
    if dcc_type:
        config_file = f"{dcc_type}_{config_name}.ini"
    else:
        config_file = f"{config_name}.ini"
    
    config_path = os.path.join(config_dir, config_file)
    
    try:
        with open(config_path, "w", encoding="utf-8") as f:
            for key, value in config.items():
                f.write(f"{key}:{value}\n")
        return True, config_path
    except Exception as e:
        print(f"保存配置失败: {e}")
        return False, ""

