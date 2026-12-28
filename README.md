<div align="center">
<img src="fnos/ICON_256.PNG" width="92" alt="栖信飞鸟图标">

# 栖信 NesTask · 自托管 NAS AI 助手

「每天晚上九点，把今天新增的文件整理成一份清单，发到我的微信。」

用微信或浏览器向 NAS 交代任务。栖信通过 **DeepSeek Harness** 查找文件、分析文档、定时发送日报。

**飞牛 fnOS** · **群晖 Synology** · **极空间 ZSpace** · **绿联 UGOS** · **Linux**

[Docker 快速部署](docs/linux.md)　·　[飞牛使用指南](docs/guide.md)　·　[镜像与版本](https://github.com/formqi/nestask/pkgs/container/nestask)　·　[English](README.en.md)

</div>

![栖信对话主页，左侧管理会话和任务，底部选择模型与确认方式](docs/images/home.png)

## 飞牛 fnOS 原生版 1.0.0 · 已提交审核

2026 年 12 月 28 日，栖信已向飞牛应用中心提交签名版，暂未正式上架。发布后可在应用中心搜索「栖信」，从飞牛桌面打开，无需 Docker。支持 x86-64 设备，要求 fnOS 1.2.1202 或更高版本。

首次使用可以先检测运行环境，无需付费。对话需自备 DeepSeek API Key，微信按需绑定。[查看首次配置和目录授权](docs/guide.md)

> 栖信是独立开发的第三方应用。以下版本分别维护，截图使用演示数据。GitHub 不提供签名 FPK。

## Docker 与 Linux 2.3.0 · 已发布

在「设置 → 设备中心」里按房间管理设备，为每台设备选择允许的动作。可以把关灯、调整音响音量等操作保存为场景，手动执行或设置每天运行的时间。

默认保留 DeepSeek Harness。OpenAI 兼容接口和 Ollama 支持文本、文档和可选的服务工具。文件编辑、终端和网页工具仍需 Harness。[查看模型与设备配置](docs/devices.md)

## Docker 快速启动

在空目录运行以下命令，或在 NAS 的容器管理界面导入 [compose.yaml](compose.yaml)。镜像支持 AMD64 和 ARM64。

```sh
curl -fsSL https://raw.githubusercontent.com/formqi/nestask/main/compose.yaml -o compose.yaml
docker compose up -d
docker compose exec nestask python /opt/nestask/linux/run.py ticket
```

在可信网络打开 `http://NAS地址:18762`，输入最后一条命令生成的单次连接码，15 分钟内有效。默认使用独立数据卷，访问已有文件前请先[配置目录映射](docs/linux.md)。远程访问建议使用 VPN 或 HTTPS。

| 设备 | 安装方式 |
| --- | --- |
| 群晖、极空间、绿联 | [Docker Compose 或手动创建容器](docs/linux.md) |
| 普通 Linux 服务器 | [Docker 或 systemd 原生安装](docs/linux.md) |
| 飞牛 fnOS | [原生版使用指南](docs/guide.md) · [开发者本地构建](docs/build.md) |

## 从一个小任务开始

| 你可以这样说 | 栖信能做什么 |
| --- | --- |
| “先列出文档目录里的会议记录，按月份分类，暂时别移动文件。” | 在授权的工作目录里检索文件，先给出整理方案。 |
| “检查哪些容器已经停止，只告诉我名字和状态。” | 通过已授权的飞牛工具查询容器。 |
| “每天晚上九点总结新增文档，把完整结果发到我的微信。” | 准备定时任务草稿，核对工作空间和接收方式后启用。 |

### 定时任务

按天或按周执行只读任务。也可以从 HTTPS 接口提取数字、汇总数组、计算较上次的变化。需要令牌时，在任务配置页填写并验证。已启用的任务可以编辑、停用或删除。

![每日工作区摘要与每周备份检查](docs/images/timer.png)

### 权限与确认

先在飞牛里给栖信授权目录，或在 Linux 上配置工作目录，再设置用户权限上限。聊天框里的确认方式只决定操作前是否询问。主绑定微信会在授权范围内自动执行，建议从只读开始。

![用户权限与工具授权](docs/images/permissions-panel.png)

## 连接与数据

- 通过飞牛桌面打开，沿用管理员登录态。浏览器直连使用短时一次性连接码。
- 可选绑定微信，接收文字、图片和文件。安装离线语音组件后可在 NAS 上识别普通话。
- 可连接自己管理的 MCP Streamable HTTP 服务。新安装没有预置业务连接。
- 配置和历史存放在 NAS。对话、附件内容、工具说明和执行结果可能发送到你选择的模型服务。启用微信或第三方服务时，相应数据会交给对应服务处理。

请在提交反馈前阅读[隐私与权限说明](docs/guide.md#隐私与权限)，不要在公开 Issue 里粘贴密钥、授权码或个人文件。

## 源码

[fnos/](fnos/) 包含前端、服务端、飞牛桌面入口和生命周期脚本。第三方依赖及其许可见[构建说明](docs/build.md)。本项目尚未为自有代码指定开源许可证。

[版本记录](CHANGELOG.md) · [反馈问题](https://github.com/formqi/nestask/issues/new/choose)
