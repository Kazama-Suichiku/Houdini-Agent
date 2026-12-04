#!/usr/bin/env python3
"""
把安装程序 / 命令行包上传到网站的 /download/ 目录（独立于网页，部署网页不会清空它）。
用法：
    HA_SSH_PASS='密码' python deploy/upload_installer.py <本地文件> [服务器上的文件名 ...]
不给文件名时用 HA_DL_NAME，默认 HoudiniAgent-Setup.exe（稳定下载链接）。
给多个文件名时只上传一次，服务器上复制成每个名字（例如带版本号的一份 + 固定链接的一份）。
下载地址：https://houdini-agent.com/download/<文件名>
"""
import os
import sys

import paramiko

if len(sys.argv) < 2 or not os.path.isfile(sys.argv[1]):
    sys.exit("用法: HA_SSH_PASS=... python deploy/upload_installer.py <本地文件> [服务器上的文件名 ...]")

LOCAL = sys.argv[1]
NAMES = sys.argv[2:] or [os.environ.get("HA_DL_NAME", "HoudiniAgent-Setup.exe")]
HOST = os.environ.get("HA_SSH_HOST", "43.160.222.28")
USER = os.environ.get("HA_SSH_USER", "ubuntu")
PASS = os.environ["HA_SSH_PASS"]
DLDIR = "/var/www/ha-downloads"

c = paramiko.SSHClient()
c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
c.connect(HOST, 22, USER, PASS, timeout=20, look_for_keys=False, allow_agent=False)


def run(cmd):
    i, o, e = c.exec_command(cmd)
    rc = o.channel.recv_exit_status()
    err = e.read().decode(errors="replace").strip()
    if rc != 0 and err:
        print("  ERR", err)
    return rc


run(f"sudo mkdir -p {DLDIR}")
sftp = c.open_sftp()
size = os.path.getsize(LOCAL)
tmp = "/tmp/ha-upload-" + os.path.basename(LOCAL)
print(f"上传 {os.path.basename(LOCAL)} ({size // 1024 // 1024} MB) ...")
sftp.put(LOCAL, tmp)
for name in NAMES:
    rc = run(f"sudo cp {tmp} {DLDIR}/{name} && sudo chown www-data:www-data {DLDIR}/{name}")
    if rc != 0:
        sys.exit(f"放到 {DLDIR}/{name} 失败")
    print(f"完成：https://houdini-agent.com/download/{name}")
run(f"rm -f {tmp}")
sftp.close()
c.close()
