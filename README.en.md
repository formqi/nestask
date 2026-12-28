# NesTask · Self-hosted NAS AI assistant

[简体中文](README.md) · [Container images](https://github.com/formqi/nestask/pkgs/container/nestask) · [Report an issue](https://github.com/formqi/nestask/issues)

Ask NesTask in WeChat or a browser to find files, preview changes, or send a daily digest. It runs on your NAS or Linux server and uses DeepSeek Harness. The interface is primarily in Chinese.

![NesTask chat and task sidebar](docs/images/home.png)

## Native fnOS 1.0.0 · Submitted for review

The signed x86-64 package was submitted to the fnOS App Center on December 28, 2026. Public availability is pending. It requires fnOS 1.2.1202 or later and opens on the fnOS desktop without Docker. The local environment check is free. Chat requires your own DeepSeek API key. [Setup guide in Chinese](docs/guide.md).

## Docker and Linux 2.3.0 · Available

Group manually configured Home Assistant entities and Wake-on-LAN devices by room. Grant access per action and run scenes manually or daily. OpenAI-compatible endpoints and Ollama support text, documents and optional service tools. File editing, shell access and web tools still require DeepSeek Harness.

## Docker quick start

For Synology, ZSpace, UGREEN UGOS and Linux on AMD64 or ARM64, import [compose.yaml](compose.yaml) or run these commands in an empty directory.

```sh
curl -fsSL https://raw.githubusercontent.com/formqi/nestask/main/compose.yaml -o compose.yaml
docker compose up -d
docker compose exec nestask python /opt/nestask/linux/run.py ticket
```

Open `http://YOUR-NAS:18762` on a trusted network. Enter the single-use code within 15 minutes and configure DeepSeek Harness, an OpenAI-compatible endpoint or Ollama. Use HTTPS or a VPN for remote access.

- The default image is `ghcr.io/formqi/nestask:latest`. Keep private data in `/data` and mount the files you want to work with at `/workspace`. The default UID and GID are 10001. Start with read-only access.
- Schedule daily or weekly reports, connect MCP services, or follow the progress of a task from WeChat. The primary WeChat account can run authorized actions without additional prompts.
- The application runs locally. Prompts, attachment contents and tool results may be sent to the selected model provider. Model usage may incur charges.

See the [Linux and NAS guide](docs/linux.md) for native systemd installation and volume mappings. The [fnOS native edition](docs/build.md) includes desktop integration. No signed FPK is published here.
