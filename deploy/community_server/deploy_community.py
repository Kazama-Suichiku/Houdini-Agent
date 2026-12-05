#!/usr/bin/env python3
"""
部署社区后端到主站服务器（paramiko，登录见 deploy/ssh_conn.py）。

做的事：
  1. 上传 app.py、requirements.txt 到 /opt/ha-community/app/
  2. 建虚拟环境 /opt/ha-community/venv（缺 python3-venv 时 apt 安装）并 pip install -r requirements.txt
  3. 环境变量文件 /etc/ha-community.env：本机有 D:/ha_secrets/community.env（或 HA_COMMUNITY_ENV_FILE）就整份同步过去；
     没有时服务器上已有的保留不动，都没有写一份模板（root 600）。不打印内容
  4. 安装 systemd 服务 ha-community 并 enable + restart（监听 127.0.0.1:8001，数据 /var/lib/ha-community）
  5. 上传 nginx-site.conf（/api/community/ 与 /c/ 反代），nginx -t 后 reload（--no-nginx 跳过）
  6. 自检：本地 curl /api/community/health

用法：
    python deploy/community_server/deploy_community.py [--no-nginx]

登录优先用部署密钥 ~/.ssh/ha_deploy_ed25519，没有时用 HA_SSH_PASS 或终端提示输入的密码。
SMTP / GitHub / 管理员邮箱写在本机的 community.env 里，改完重新运行本脚本即可。
"""
import os
import posixpath
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from ssh_conn import HOST, USER, connect  # noqa: E402

DOMAIN = "houdini-agent.com"
APP_DIR = "/opt/ha-community/app"
VENV = "/opt/ha-community/venv"
ENV_FILE = "/etc/ha-community.env"
STAGE = "/tmp/ha_comm"

HERE = os.path.dirname(os.path.abspath(__file__))
DEPLOY = os.path.dirname(HERE)
LOCAL_APP = os.path.join(HERE, "app.py")
LOCAL_REQ = os.path.join(HERE, "requirements.txt")
LOCAL_UNIT = os.path.join(HERE, "ha-community.service")
LOCAL_NGINX = os.path.join(DEPLOY, "nginx-site.conf")
# 本机的密钥文件（SMTP / GitHub / 管理员邮箱），在仓库外；存在时部署会同步到服务器
LOCAL_ENV = os.environ.get("HA_COMMUNITY_ENV_FILE", r"D:\ha_secrets\community.env")

ENV_TEMPLATE = """# Houdini Agent 社区后端环境变量（systemd EnvironmentFile；改完 sudo systemctl restart ha-community）
# 管理员邮箱（逗号分隔，登录时自动设为管理员）
HA_COMMUNITY_ADMINS=
# 发验证码邮件（465 走 SSL，587 走 STARTTLS）；HA_SMTP_HOST 留空时验证码只写进服务日志
HA_SMTP_HOST=
HA_SMTP_PORT=465
HA_SMTP_USER=
HA_SMTP_PASS=
HA_SMTP_FROM=
# GitHub App 的 Client ID / Client secret（用户登录；留空则网页隐藏 GitHub 登录）
HA_GITHUB_CLIENT_ID=
HA_GITHUB_CLIENT_SECRET=
"""

NO_NGINX = "--no-nginx" in sys.argv[1:]

for p in (LOCAL_APP, LOCAL_REQ, LOCAL_UNIT, LOCAL_NGINX):
    if not os.path.isfile(p):
        sys.exit("missing local file: " + p)

c = connect()
print("[connected] %s@%s" % (USER, HOST))


def run(cmd, timeout=600, allow_fail=False, quiet=False):
    i, o, e = c.exec_command(cmd, timeout=timeout)
    rc = o.channel.recv_exit_status()
    out = o.read().decode(errors="replace").strip()
    err = e.read().decode(errors="replace").strip()
    short = cmd if len(cmd) < 72 else cmd[:69] + "..."
    print("  [%s] %s" % ("ok" if rc == 0 else "rc=%d" % rc, short))
    if out and not quiet:
        print("        " + out.replace("\n", "\n        "))
    if rc != 0 and err:
        print("    ERR " + err[-2000:].replace("\n", "\n        "))
    if rc != 0 and not allow_fail:
        c.close()
        sys.exit("command failed: " + cmd)
    return rc, out, err


sftp = c.open_sftp()


def put(local, remote):
    sftp.put(local, remote)
    print("  [up] " + posixpath.basename(remote))


print("== 1. 上传后端代码 ==")
run("sudo mkdir -p %s && sudo chown -R %s:%s /opt/ha-community" % (APP_DIR, USER, USER))
put(LOCAL_APP, APP_DIR + "/app.py")
put(LOCAL_REQ, APP_DIR + "/requirements.txt")

print("== 2. 虚拟环境 + 依赖 ==")
rc, _, _ = run("python3 -c 'import ensurepip, venv'", allow_fail=True)
if rc != 0:
    run("sudo DEBIAN_FRONTEND=noninteractive apt-get update -q && "
        "sudo DEBIAN_FRONTEND=noninteractive apt-get install -y -q python3-venv", timeout=900, quiet=True)
run("test -x %s/bin/python || python3 -m venv %s" % (VENV, VENV))
run("%s/bin/python -m pip install -q --upgrade pip" % VENV, timeout=900, quiet=True)
run("%s/bin/python -m pip install -q -r %s/requirements.txt" % (VENV, APP_DIR), timeout=900, quiet=True)

print("== 3. 环境变量文件 ==")
rc, _, _ = run("sudo test -f " + ENV_FILE, allow_fail=True)
run("rm -rf %s && mkdir -p %s" % (STAGE, STAGE))
if os.path.isfile(LOCAL_ENV):
    # 本机的密钥文件是唯一来源：整份覆盖服务器上的（不打印内容）
    sftp.put(LOCAL_ENV, STAGE + "/ha-community.env")
    run("sudo install -m 600 -o root -g root %s/ha-community.env %s && rm -f %s/ha-community.env"
        % (STAGE, ENV_FILE, STAGE))
    print("  [sync] %s ← %s（%d 项）" % (ENV_FILE, LOCAL_ENV, sum(
        1 for l in open(LOCAL_ENV, encoding="utf-8") if l.strip() and not l.lstrip().startswith("#"))))
elif rc == 0:
    print("  [keep] %s 已存在，保留不动" % ENV_FILE)
else:
    with sftp.open(STAGE + "/ha-community.env", "w") as f:
        f.write(ENV_TEMPLATE)
    run("sudo install -m 600 -o root -g root %s/ha-community.env %s" % (STAGE, ENV_FILE))
    print("  [new] 已写入模板 %s —— 请填写 SMTP / GitHub / 管理员邮箱后重新部署" % ENV_FILE)

print("== 4. 安装 systemd 服务 ==")
put(LOCAL_UNIT, STAGE + "/ha-community.service")
run("sudo cp %s/ha-community.service /etc/systemd/system/ha-community.service" % STAGE)
run("sudo systemctl daemon-reload")
run("sudo systemctl enable ha-community")
run("sudo systemctl restart ha-community")
run("sleep 2 && systemctl is-active ha-community", allow_fail=True)
run("curl -s -o /dev/null -w 'backend /api/community/health -> %{http_code}\\n' "
    "http://127.0.0.1:8001/api/community/health", allow_fail=True)

if not NO_NGINX:
    print("== 5. 更新 Nginx（/api/community/ 与 /c/ 反代）==")
    put(LOCAL_NGINX, STAGE + "/houdini-agent.conf")
    run("sudo cp %s/houdini-agent.conf /etc/nginx/sites-available/houdini-agent.conf" % STAGE)
    run("sudo nginx -t")
    run("sudo systemctl reload nginx")
run("rm -rf " + STAGE)

print("== 6. 自检 ==")
# 注意：curl -w 的 %{http_code} 是 curl 字面量，不能用 Python % 格式化，故用字符串拼接
run("curl -sk https://" + DOMAIN + "/api/community/health --resolve " + DOMAIN + ":443:127.0.0.1",
    allow_fail=True)
run("curl -sk https://" + DOMAIN + "/api/community/config --resolve " + DOMAIN + ":443:127.0.0.1",
    allow_fail=True)

sftp.close()
c.close()
print("\n社区后端部署完成：https://%s/api/community/health" % DOMAIN)
