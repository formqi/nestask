# 栖信 · NAS 与 Linux 部署

群晖、极空间、绿联和普通 Linux 共用一个镜像。支持运行 Linux 容器的 x86-64 和 ARM64 设备，32 位设备不适用。[飞牛原生版 1.0.0](guide.md) 已提交商店审核。这里介绍的是独立发布的 Docker 与 Linux 版。

## Docker 快速开始

保存仓库根目录的 [compose.yaml](../compose.yaml) 到独立目录，在该目录执行以下命令。

```sh
docker compose up -d
docker compose exec nestask python /opt/nestask/linux/run.py ticket
```

在可信网络里用浏览器打开 `http://NAS地址:18762`，输入第二条命令输出的连接码。在设置中检测运行环境并选择 DeepSeek、OpenAI 兼容接口或 Ollama。详见[设备与模型配置](devices.md)。初始权限为只读。绑定微信后，主微信账号的请求会在授权范围内自动执行。

| 平台 | 图形界面部署 |
| --- | --- |
| 群晖 | 在 Container Manager 中创建项目，选择独立目录，导入 Compose 文件并启动。 |
| 极空间 | 支持 Compose 时导入项目。也可按下表创建单个容器。 |
| 绿联 | 在 Docker 中创建项目，粘贴 Compose 内容后部署，或按下表手动映射。 |

| 手动创建容器时的项目 | 值 |
| --- | --- |
| 镜像 | `ghcr.io/formqi/nestask:latest` |
| TCP | 宿主机 18762 → 容器 18762。冲突时只改左侧。 |
| 私有数据 | 独立的可写目录 → `/data`，包含密钥、历史、绑定与登录码 |
| 工作目录 | 允许栖信访问的目录 → `/workspace`，可挂为只读 |
| 重启策略 | 除非手动停止，否则自动重启 |

不用终端时，在映射到 `/data` 的私有目录查看 `login-code.txt`。每次启动或运行 ticket 都会换码，15 分钟有效，使用一次后删除。过期可在容器终端执行 `python /opt/nestask/linux/run.py ticket`。不要公开数据目录、连接码或将 HTTP 端口直接暴露到公网，远程访问建议用 HTTPS 反向代理或 VPN。

默认 Compose 使用两个持久卷。要直接访问已有 NAS 文件，可在首次启动前将 YAML 左侧的卷名替换成真实的绝对路径，或在同目录创建 .env 文件。示例如下。

```ini
NEST_DATA=/srv/nestask-data
NEST_WORKSPACE=/srv/documents
NEST_PORT=18762
NEST_UID=10001
NEST_GID=10001
```

提前创建目录，确保容器用户能读写数据目录、读取工作目录。默认 UID 和 GID 均为 10001，可替换为已有普通用户的数字 ID。数据目录和工作目录必须彼此独立。改挂载前先备份原卷，换成空目录会看到全新的配置。更多目录可映射到如 `/books:ro`，并在服务的 environment 中设置 `NEST_EXTRA_ROOTS=/books`，多个容器内绝对路径用英文冒号分隔。

更新时执行 `docker compose pull && docker compose up -d`。停止可用 `docker compose down`，保留卷。排查启动失败用 `docker compose logs --tail 60 nestask`。镜像无法拉取时，可在源码根目录执行以下命令本机构建。

```sh
docker build -t nestask:local .
NEST_IMAGE=nestask:local docker compose up -d
```

## 普通 Linux 原生安装

以下以 Debian 12 和 systemd 为例，在干净的源码目录运行。安装脚本创建专用普通账户和 Python 3.11 虚拟环境，设置开机自启。重复安装会重启服务，保留数据、工作目录和配置。

```sh
sudo apt-get update
sudo apt-get install -y git python3.11-venv openssh-client procps iproute2 curl ca-certificates libstdc++6
git clone https://github.com/formqi/nestask.git
cd nestask
sudo sh linux/install.sh
sudo systemctl status nestask --no-pager
sudo cat /var/lib/nestask/login-code.txt
```

默认在服务器本机访问 `http://127.0.0.1:18762`。从其他电脑可使用 `ssh -L 18762:127.0.0.1:18762 用户@服务器地址`，然后在电脑打开相同网址。需要局域网直连时将 /etc/nestask.env 的 NEST_HOST 改成 0.0.0.0，执行 `sudo systemctl restart nestask` 并重新取码。工作目录默认为 /srv/nestask，私有数据在 /var/lib/nestask。

```sh
sudo -u nestask env NEST_DATA=/var/lib/nestask NEST_ROOT=/srv/nestask /opt/nestask/current/venv/bin/python -B /opt/nestask/current/linux/run.py ticket
sudo journalctl -u nestask -n 50 --no-pager
```

没有 systemd 时也可以普通用户在源码根目录前台运行，默认在当前目录创建 data 和 workspace。

```sh
python3.11 -m venv .venv
.venv/bin/python -m pip install --only-binary=:all: -r requirements.txt
.venv/bin/python linux/run.py serve
```

## 功能范围

聊天、工作区、记忆、定时任务、微信和通用服务连接共用一套代码。Linux 版没有飞牛桌面身份、应用中心和飞牛系统授权。容器默认不挂载 Docker 套接字，监控信息受容器环境影响。要管理其他主机，可在设置里自行添加 SSH 设备。原生版受服务账户的系统权限限制。工作区选择不能代替操作系统隔离，开放命令执行前请检查服务账户可访问的文件。镜像不含离线语音模型。
