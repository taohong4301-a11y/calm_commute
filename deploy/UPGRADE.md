# Lightsail 实例升级到 1 GB

当前：ap-southeast-2（悉尼），512 MB 档（实际可用约 412 MB），静态 IP `13.236.32.2`，
上面同时跑着 Calm Commute 和另一个网站。

**先读这一条**：Lightsail 不能原地改配置，也**不能降档**。升级的做法是「快照 → 用快照建新实例 →
把静态 IP 挪过去 → 确认无误后删掉旧实例」。而且从快照建的新实例**只能选同档或更大**，
所以这一步实际上是单向的。

整个过程约 20–30 分钟，其中网站真正中断的只有换 IP 那几十秒。

---

## 为什么是 1 GB 而不是 8 GB

两个小网站 + nginx 的实际占用：

| 组件 | 大致常驻内存 |
|---|---|
| Calm Commute（1 个 uvicorn worker，含路网图与混雑率模型） | 约 120–180 MB |
| nginx | 约 10–20 MB |
| 另一个网站 | 取决于技术栈；静态站几乎为 0，Node/PHP 约 50–150 MB |
| Ubuntu 系统 | 约 80–120 MB |

1 GB 有足够余量，还能跑得动 Docker 构建。8 GB 对这个负载是大幅过剩，月费约为
1 GB 档的数倍，而且因为不能降档，买大了就一直付着。

真正需要加档的信号是：`free -m` 的 available 长期低于 150 MB，或者
`journalctl -k | grep -i oom` 出现 OOM kill 记录。

---

## 迁移步骤

### 1. 先做快照

Lightsail 控制台 → 你的实例 → **Snapshots** 标签 → **Create snapshot**。

快照包含整台机器，**两个网站都会一起带过去**，不需要分别备份。

等它从 *Pending* 变成可用（通常几分钟，取决于磁盘大小）。

### 2. 从快照建新实例

快照右侧的 **⋮** → **Create new instance**。

- **区域/可用区**：保持 `ap-southeast-2`，可用区尽量选和原来一样的
- **实例套餐**：选 **1 GB RAM** 那一档
- **实例名**：比如 `calm-commute-1gb`

点 **Create instance**，等它变成 *Running*。

### 3. 先验证新实例，再动 IP

新实例会有一个临时公网 IP。**先用临时 IP 确认两个网站都正常**，
确认完再换静态 IP——这样万一有问题，旧实例还在跑，线上不受影响。

```bash
# 用新实例的临时 IP 访问，确认服务都起来了
curl -I http://<新实例的临时IP>/
curl -s http://127.0.0.1:8000/healthz     # 在新实例的浏览器 SSH 里跑
systemctl status calm-commute --no-pager | head -5
```

### 4. 把静态 IP 挪过去

Lightsail 控制台 → **Networking** → 点静态 IP `13.236.32.2`：

1. **Detach** （从旧实例摘下）
2. **Attach to instance** → 选新实例

DNS 不用改，IP 没变。

### 5. 升完之后把 worker 数调回来

`bootstrap.sh` 会按内存自动决定，所以在新机器上重跑一次就行：

```bash
cd /opt/calm-commute && sudo git pull && sudo bash deploy/bootstrap.sh
```

1 GB 档它会选 1 worker / MemoryMax 600M（见脚本里的分档表）。

### 6. 确认一切正常后再删旧实例

```bash
curl -I http://13.236.32.2:8080/        # Calm Commute
curl -I http://13.236.32.2/             # 你原来的网站
```

两个都正常了，再去控制台删掉旧实例。**别急着删** —— 旧实例多留一天的钱，
远比出问题没有退路便宜。

---

## 注意事项

- **快照本身要钱**（按 GB 月计），迁移完可以把旧快照删掉，或者留一个当备份
- **删旧实例前务必确认静态 IP 已经挂到新实例上**，否则 IP 会被释放，再也拿不回同一个地址
- 如果两台实例短时间同时在跑，它们是独立的，**数据不会同步**。
  Calm Commute 的 `cache/`（学到的个人画像、反馈记录）在旧机器上，
  迁移窗口期间产生的那部分不会自动带过去。量很小，一般可以忽略；
  真要带就手动 copy `/opt/calm-commute/cache/`
