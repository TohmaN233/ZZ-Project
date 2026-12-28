# Online Game

## 房间环境

在线和局域网都可在开房时选择环境，默认环境四。组卡界面会显示当前牌组适用的环境。双方提交卡组时，服务端会按同一规则校验。

1. 环境一收录到 PC02R DIVINE。
2. 环境二收录到 PC03 EVOLVE，含 SAO 及对应异名卡。
3. 环境三收录到 EX04 假面骑士，含 EX04C 对应异名卡。
4. 环境四开放全部已实装卡牌。

## 局域网模式

1. 双方使用同一版本的客户端与资源包。
2. 房主进入 Online Game，切换到 LAN，并启动本地房间。
3. Windows 防火墙第一次询问时，允许游戏访问专用网络。
4. 加入方输入房主界面显示的地址。
5. 创建或加入房间，双方准备后开始对战。

LAN 不需要单独的服务器包。

## 公网模式

客户端默认连接项目维护者的个人服务器（加拿大）。这是个人维护的服务，不承诺持续在线。中国大陆通常需要代理。

**1.0.2** 的默认入口为 `wss://zz.tgy233.top/multiplayer`。请双方更新客户端后再连接。

双方必须使用同一应用版本、同一协议版本和同一规则 checksum。版本不兼容时先更新客户端。

对局断线后客户端会自动重连最多 5 次；失败后回到房间页面，保留原房间码并提供重新连接按钮。服务器默认保留断线席位 10 分钟，服务器重启或房间关闭后无法恢复原对局。对局和结果页面的战斗日志可分页查看之前的事件。

联机回放自动保存至游戏目录的 `data/replays/`，可在“回放与训练”中打开。断线期间缺失的数据会在重连后尝试补齐；房间关闭、服务器重启或开始新对局前尚未补齐的回放会标记为不完整。回放只包含本玩家可见的信息。

## 自建服务器

1.0.2 发布后，下载 [ZZ-Multiplayer-v1.0.2.tar.gz](https://github.com/TohmaN233/ZZ-Project/releases/download/v1.0.2/ZZ-Multiplayer-v1.0.2.tar.gz)，并使用
[SHA256 校验清单](https://github.com/TohmaN233/ZZ-Project/releases/download/v1.0.2/SHA256SUMS.txt) 校验文件。文件大小与校验值也记录在项目根目录的 `PUBLIC_RELEASE_MANIFEST.json`。

需要 Linux、Python 3.10+，以及一个带 TLS 的 HTTPS 域名。游戏客户端按 `PUBLIC_ORIGIN` 校验来源，所以公网入口必须是 `https://你的域名`，不能带路径。

```bash
mkdir zz-multiplayer
tar -xzf ZZ-Multiplayer-v1.0.2.tar.gz --strip-components=1 -C zz-multiplayer
cd zz-multiplayer
python3 -m venv .venv
.venv/bin/pip install --upgrade pip
.venv/bin/pip install --no-cache-dir '.[multiplayer]'
cp deploy/zz-multiplayer.env.example zz-multiplayer.env
```

编辑 `zz-multiplayer.env`，至少改这两项：

```text
PUBLIC_ORIGIN=https://your.example.com
PROTOCOL_VERSION=2
```

其余可先保持示例值。默认断线保留时间 `RECONNECT_GRACE_MS=600000`；`ROOM_IDLE_TIMEOUT_MS` 不能小于该值。不要把填好的 env 提交到 git。

```bash
set -a
source zz-multiplayer.env
set +a
.venv/bin/python -m zz.multiplayer.deployment_server --check-config
.venv/bin/python -m zz.multiplayer.deployment_server
```

进程默认只听本机 `127.0.0.1:32145`（对局 WebSocket）和 `127.0.0.1:32146`（`/healthz`）。前面再放一层 Nginx / Caddy：

- `https://your.example.com/` → `ws://127.0.0.1:32145/`
- `https://your.example.com/healthz` → `http://127.0.0.1:32146/healthz`

`deploy/nginx/zz-multiplayer.conf` 和 `deploy/systemd/zz-multiplayer.service` 是可选模板。先确认：

```bash
curl --fail https://your.example.com/healthz
```

应返回带 `protocolVersion: 2` 的 JSON。然后在客户端 Online Game 里填写 `wss://your.example.com/`。

玩家仍使用普通 Windows / Linux 客户端，不必下载这份服务器包。

## 连接故障排查

不开代理无法连接时，先按[联机网络检测](multiplayer/network-diagnostics.md)检查 DNS、TCP、TLS、WebSocket、游戏握手和持续心跳。检测工具不需要卡图或其他玩家，失败会输出具体阶段。公开大陆探针可先做基础连通性初筛，实际游戏协议仍需从对应网络运行检测工具验证。
