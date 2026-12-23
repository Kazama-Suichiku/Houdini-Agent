#!/usr/bin/env python3
"""
Houdini Agent 主页 — 远程部署脚本（paramiko，登录见 deploy/ssh_conn.py）

用法：
    全量（装 Nginx + 证书 + 配置 + 同步网页）：
        python deploy/remote_deploy.py
    仅更新网页内容（跳过 Nginx/证书/配置，快）：
        HA_DEPLOY_MODE=content python deploy/remote_deploy.py
    仅更换 SSL 证书（续期后用；先核对证书与私钥匹配，旧证书留 .bak，nginx -t 不过自动换回）：
        HA_DEPLOY_MODE=cert python deploy/remote_deploy.py

登录优先用部署密钥 ~/.ssh/ha_deploy_ed25519，没有时用 HA_SSH_PASS 或终端提示输入的密码。
网页目录 website/ 会被整体递归同步到服务器 webroot。
"""
import io, os, sys, posixpath, tarfile
from ssh_conn import HOST, USER, connect

MODE   = os.environ.get("HA_DEPLOY_MODE", "full")   # full | content
DOMAIN = "houdini-agent.com"
WEBROOT= "/var/www/houdini-agent"
SSLDIR = "/etc/nginx/ssl"

HERE    = os.path.dirname(os.path.abspath(__file__))
REPO    = os.path.dirname(HERE)
WEBSITE = os.path.join(REPO, "website")
LOCAL_CONF = os.path.join(HERE, "nginx-site.conf")
CERT_DIR   = r"C:\Users\Administrator\Downloads\ha_cert\houdini-agent.com_nginx"
LOCAL_CRT  = os.path.join(CERT_DIR, "houdini-agent.com_bundle.crt")
LOCAL_KEY  = os.path.join(CERT_DIR, "houdini-agent.com.key")

if not os.path.isdir(WEBSITE):
    sys.exit("website/ not found")

c = connect()
print(f"[connected] {USER}@{HOST}  mode={MODE}")

def run(cmd, timeout=600, allow_fail=False):
    i,o,e = c.exec_command(cmd, timeout=timeout)
    rc = o.channel.recv_exit_status()
    out = o.read().decode(errors="replace").strip()
    err = e.read().decode(errors="replace").strip()
    short = cmd if len(cmd) < 72 else cmd[:69] + "..."
    print(f"  [{'ok' if rc==0 else 'rc=%d'%rc}] {short}")
    if out: print("        " + out.replace("\n", "\n        "))
    if rc != 0 and err: print("    ERR " + err.replace("\n", "\n        "))
    if rc != 0 and not allow_fail:
        c.close(); sys.exit("command failed: " + cmd)
    return rc, out, err

sftp = c.open_sftp()
def put(local, remote):
    sftp.put(local, remote); print(f"  [up] {posixpath.basename(remote)}")

# ---------------- cert only ----------------
if MODE == "cert":
    for p in (LOCAL_CRT, LOCAL_KEY):
        if not os.path.isfile(p): sys.exit("missing local file: " + p)
    print("== 更换证书 ==")
    run("rm -rf /tmp/ha_cert && mkdir -p /tmp/ha_cert && chmod 700 /tmp/ha_cert")
    put(LOCAL_CRT, "/tmp/ha_cert/cert.crt")
    put(LOCAL_KEY, "/tmp/ha_cert/cert.key")
    _, a, _ = run("openssl x509 -in /tmp/ha_cert/cert.crt -noout -pubkey | sha256sum")
    _, b, _ = run("openssl pkey -in /tmp/ha_cert/cert.key -pubout | sha256sum")
    if a.split()[0] != b.split()[0]:
        run("rm -rf /tmp/ha_cert"); c.close(); sys.exit("证书和私钥不配对，没有替换")
    run("openssl x509 -in /tmp/ha_cert/cert.crt -noout -subject -enddate")
    crt, key = f"{SSLDIR}/{DOMAIN}.crt", f"{SSLDIR}/{DOMAIN}.key"
    run(f"sudo cp -p {crt} {crt}.bak && sudo cp -p {key} {key}.bak")
    run(f"sudo cp /tmp/ha_cert/cert.crt {crt} && sudo cp /tmp/ha_cert/cert.key {key} && sudo chmod 600 {key}")
    run("rm -rf /tmp/ha_cert")
    if run("sudo nginx -t", allow_fail=True)[0] != 0:
        run(f"sudo cp -p {crt}.bak {crt} && sudo cp -p {key}.bak {key}")
        c.close(); sys.exit("nginx -t 失败，已换回旧证书")
    run("sudo systemctl reload nginx")
    run("echo | openssl s_client -connect 127.0.0.1:443 -servername " + DOMAIN + " 2>/dev/null | openssl x509 -noout -enddate", allow_fail=True)
    sftp.close(); c.close()
    print("\n证书已更换。")
    sys.exit(0)

# ---------------- structural steps (full mode only) ----------------
if MODE != "content":
    print("== 1. 安装 Nginx ==")
    run("sudo apt-get update -y", timeout=300)
    run("sudo DEBIAN_FRONTEND=noninteractive apt-get install -y nginx", timeout=600)
    run(f"sudo mkdir -p {SSLDIR}")
    run("sudo mkdir -p /var/www/ha-downloads && sudo chown -R www-data:www-data /var/www/ha-downloads")

    print("== 2. 上传证书 + 站点配置 ==")
    for p in (LOCAL_CONF, LOCAL_CRT, LOCAL_KEY):
        if not os.path.isfile(p): sys.exit("missing local file: " + p)
    run("rm -rf /tmp/ha_cfg && mkdir -p /tmp/ha_cfg")
    put(LOCAL_CONF, "/tmp/ha_cfg/houdini-agent.conf")
    put(LOCAL_CRT,  "/tmp/ha_cfg/cert.crt")
    put(LOCAL_KEY,  "/tmp/ha_cfg/cert.key")
    run(f"sudo cp /tmp/ha_cfg/cert.crt {SSLDIR}/{DOMAIN}.crt")
    run(f"sudo cp /tmp/ha_cfg/cert.key {SSLDIR}/{DOMAIN}.key")
    run(f"sudo chmod 600 {SSLDIR}/{DOMAIN}.key")
    run("sudo cp /tmp/ha_cfg/houdini-agent.conf /etc/nginx/sites-available/houdini-agent.conf")
    run("sudo ln -sf /etc/nginx/sites-available/houdini-agent.conf /etc/nginx/sites-enabled/houdini-agent.conf")
    run("sudo rm -f /etc/nginx/sites-enabled/default")
    run("rm -rf /tmp/ha_cfg")

# ---------------- sync website/ recursively (both modes) ----------------
print("== 同步网页文件 (website/ -> webroot) ==")
files = sorted(os.path.relpath(os.path.join(dp, fn), WEBSITE).replace("\\", "/")
               for dp, _, fns in os.walk(WEBSITE) for fn in fns)
buf = io.BytesIO()
with tarfile.open(fileobj=buf, mode="w:gz") as tf:
    for rel in files:
        tf.add(os.path.join(WEBSITE, rel), rel)
run("rm -rf /tmp/ha_site /tmp/ha_site.tgz && mkdir -p /tmp/ha_site")
sftp.putfo(io.BytesIO(buf.getvalue()), "/tmp/ha_site.tgz")
run("tar -xzf /tmp/ha_site.tgz -C /tmp/ha_site --no-same-owner --no-same-permissions && chmod -R u=rwX,go=rX /tmp/ha_site")
run("test $(find /tmp/ha_site -type f | wc -l) -eq %d" % len(files))
run(f"sudo rm -rf {WEBROOT} && sudo mkdir -p {WEBROOT}")
run(f"sudo cp -r /tmp/ha_site/. {WEBROOT}/")
run(f"sudo chown -R www-data:www-data {WEBROOT}")
run("rm -rf /tmp/ha_site /tmp/ha_site.tgz")
print(f"  synced {len(files)} files")

# ---------------- reload + verify ----------------
print("== 校验 + 生效 ==")
run("sudo nginx -t")
run("sudo systemctl reload nginx")
run("curl -skI -o /dev/null -w 'HTTPS -> %{http_code}\\n' https://" + DOMAIN + " --resolve " + DOMAIN + ":443:127.0.0.1", allow_fail=True)

sftp.close(); c.close()
print("\n部署完成。")
