"""
发布脚本共用的 SSH 登录：优先用部署密钥，没有密钥时才用密码。

密钥：环境变量 HA_SSH_KEY 指定的私钥，默认 ~/.ssh/ha_deploy_ed25519。
      服务器 ~ubuntu/.ssh/authorized_keys 里要有对应的公钥（一次性装好，命令见 release.ps1 开头）。
密码：环境变量 HA_SSH_PASS；也没设时在终端里提示输入（不回显）。都不写进文件。
"""
import getpass
import os

import paramiko

HOST = os.environ.get("HA_SSH_HOST", "43.160.222.28")
USER = os.environ.get("HA_SSH_USER", "ubuntu")
KEY_PATH = os.environ.get("HA_SSH_KEY") or os.path.join(os.path.expanduser("~"), ".ssh", "ha_deploy_ed25519")


def connect(timeout=20):
    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    if os.path.isfile(KEY_PATH) and not os.environ.get("HA_SSH_PASS"):
        c.connect(HOST, 22, USER, key_filename=KEY_PATH, timeout=timeout,
                  look_for_keys=False, allow_agent=False)
    else:
        pw = os.environ.get("HA_SSH_PASS") or getpass.getpass("SSH password for %s@%s: " % (USER, HOST))
        c.connect(HOST, 22, USER, pw, timeout=timeout, look_for_keys=False, allow_agent=False)
    return c
