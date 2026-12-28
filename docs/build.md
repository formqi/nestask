# 从源码构建栖信

商店版 1.0.0 已签名送审。仓库包含持续更新的飞牛原生应用源码，本地构建仅供调试。开发目标为 **fnOS 1.2.1202 或更高版本、Linux x86-64、CPython 3.11**。应用标识为 `nestaskai`。请使用单独的测试设备或工作区，避免覆盖已有同名应用。

## 快速检查

在仓库根目录运行下面的单元测试。测试只使用 Python 标准库，不访问外部服务，不需要密钥。

```sh
python3 -B -m unittest discover -s tests -v
```

## 准备依赖

1. 准备与目标版本兼容的飞牛开发工具 `fnpack`，放到 PATH 或通过 `--fnpack` 指定路径。
2. 在 Linux x86-64 的 Python 3.11 虚拟环境中构建。脚本默认用 pip 将 [requirements.txt](../requirements.txt) 中的依赖装入临时目录，包括 [DeepSeek Harness](https://github.com/deepseek-ai/deepseek-harness) 的 SDK 和运行时。需要对应平台的可用发行文件。
3. 若包索引不提供对应版本，可用 `--runtime /path/to/runtime` 指向提前准备的 Linux 依赖目录。该目录应包含解包的 Python 模块和对应的发行元数据，不能是生产应用的数据目录。请确保运行时二进制具有执行权限。微信媒体处理需要 cryptography。
4. 飞牛系统操作需要单独提供 Linux x86-64 版 fnos-cli。开发环境使用 0.9.0。语音识别可选，需要包含 `libvosk.so`、`pysilk/`、`vosk-model-small-cn-0.22/` 的目录，参考组合为 Vosk 0.3.45 和 silk-python 0.2.9。仓库不托管这些二进制或模型。

## 生成本地测试包

```sh
python3 scripts/build.py --fnpack /path/to/fnpack \
  --runtime /path/to/runtime \
  --cli /path/to/fnos-cli \
  --voice /path/to/voice
```

如果使用 pip 在线准备依赖，省略 `--runtime`。不需要飞牛系统操作或离线语音时，可分别省略 `--cli` 或 `--voice`。缺少相应组件时，对应功能不可用。

构建脚本在临时目录组装应用，通过 fnpack 生成 `dist/nestaskai.fpk`。这是未签名的本地调试产物。请勿对外分发。正式发布前需核验依赖的再分发许可、签名和安装升级流程。

## 目录和依赖

| 位置 | 用途 |
| --- | --- |
| [fnos/manifest](../fnos/manifest) 和 [fnos/cmd](../fnos/cmd) | 应用标识、版本、生命周期 |
| [app/ui/config](../fnos/app/ui/config) | 飞牛桌面统一网关入口 |
| [main.py](../fnos/app/server/main.py) 和 [index.html](../fnos/app/server/index.html) | 本地服务、桌面和直连界面 |
| [desk.py](../fnos/app/server/desk.py) 和 [reports.py](../fnos/app/server/reports.py) | 计划、草稿和数据汇总 |
| [review.py](../fnos/app/server/review.py) 和 [risk.py](../fnos/app/server/risk.py) | 会话审批和操作判断 |

前端随附 marked、DOMPurify 和 highlight.js，相关许可文件位于 [assets](../fnos/app/server/assets/)。其他相关许可说明见 [server](../fnos/app/server/) 下的 LICENSE 文件。第三方组件各自保留原有许可。
