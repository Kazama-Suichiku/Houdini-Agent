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
_DATA_DIRS = ("config", "cache")


def _merge_move(src, dst):
    """把 src 目录里的内容逐项并入 dst：同名子目录递归合并（如 cache/meshy 下各任务 ID），
    dst 已有的同名文件以 dst 为准、丢掉旧副本。返回没能搬走的条目数。"""
    import shutil
    left = 0
    os.makedirs(dst, exist_ok=True)
    for entry in os.listdir(src):
        s, d = os.path.join(src, entry), os.path.join(dst, entry)
        try:
            if os.path.isdir(s) and not os.path.islink(s) and os.path.isdir(d):
                left += _merge_move(s, d)
            elif os.path.exists(d):
                if os.path.isdir(s) and not os.path.islink(s):
                    shutil.rmtree(s)
                else:
                    os.remove(s)
            else:
                shutil.move(s, d)
        except Exception as e:
            print("迁移 %s 失败: %s" % (s, e))
            left += 1
    if not left:
        try:
            os.rmdir(src)
        except OSError:
            pass
    return left


def migrate_install_dir_data(root, exe_dir):
    """旧版把 config/、cache/ 放在安装目录的 _internal 下，全量更新换掉 _internal 时会一起丢。
    把 _internal 或刚换下来的 _update_bak/_internal 里的这些目录并入用户数据目录。
    返回 True 表示旧位置已全部搬空，可以安全删除 _update_bak。"""
    ok = True
    for name in _DATA_DIRS:
        dst = os.path.join(root, name)
        for src in (os.path.join(exe_dir, "_internal", name),
                    os.path.join(exe_dir, "_update_bak", "_internal", name)):
            if os.path.isdir(src) and _merge_move(src, dst):
                ok = False
    return ok


def _migrate_from_install_dir(root):
    global _migrated
    if _migrated or not getattr(sys, "frozen", False):
        return
    _migrated = True
    migrate_install_dir_data(root, os.path.dirname(os.path.abspath(sys.executable)))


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

