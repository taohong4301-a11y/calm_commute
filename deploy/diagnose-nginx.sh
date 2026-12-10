#!/usr/bin/env bash
# Read-only. Shows what nginx is serving and whether anything was displaced.
echo "=== sites-available (配置文件，全部还在) ==="
ls -la /etc/nginx/sites-available/ 2>/dev/null
echo
echo "=== sites-enabled (当前启用的) ==="
ls -la /etc/nginx/sites-enabled/ 2>/dev/null
echo
echo "=== 谁声明了 default_server ==="
grep -rn "default_server" /etc/nginx/sites-enabled/ /etc/nginx/conf.d/ 2>/dev/null || echo "(无)"
echo
echo "=== 各站点的 server_name / root / proxy_pass ==="
for f in /etc/nginx/sites-enabled/*; do
  [ -e "$f" ] || continue
  echo "--- $f"
  grep -nE "server_name|listen|root |proxy_pass" "$f" 2>/dev/null | sed 's/^/    /'
done
echo
echo "=== nginx 配置是否有效 ==="
sudo nginx -t 2>&1
echo
echo "=== nginx 最后一次重载时间 / 状态 ==="
systemctl status nginx --no-pager 2>/dev/null | head -6
echo
echo "=== 80 端口在监听什么 ==="
sudo ss -lntp 2>/dev/null | grep ':80 ' || echo "(无)"
echo
echo "=== 其他可能的站点进程 ==="
sudo ss -lntp 2>/dev/null | grep -vE ':22 |:80 ' | head -10
