# 随声输入 · Voice Bridge

**在手机上说话，把文字送到 Mac。**

手机输入法完成听写，Voice Bridge 把确认后的文字粘贴到 Mac 当前光标。适合远程桌面、随手记录和长句输入；可选 DeepSeek 润色。运行服务只依赖 Python 标准库。

[English](README.en.md) · [实现记录](https://www.geekhuashan.com/blog/remote-text-injector) · [MIT License](LICENSE)

```mermaid
flowchart LR
    A[手机输入法听写] --> B[手机网页 / PWA]
    B -->|带口令的文本请求| C[Mac 上的 Voice Bridge]
    C -.可选润色.-> D[DeepSeek API]
    D -.文字.-> C
    C --> E[剪贴板 + 粘贴到当前光标]
```

## 能做什么

- 使用手机现有输入法听写，也可以手动输入。
- 输入停止 0.6 秒后自动发送，或关闭自动发送后手动确认。
- 将换行折叠为空格，拒绝其他控制字符；服务端只接受单行文字。
- 对相同消息去重，限制长度与频率，不缓存待发送内容。
- 可选轻度、标准、深度润色；新设备默认关闭，开启后文本会发往 DeepSeek。
- 可配置备用 HTTPS 入口。默认没有备用服务器，也不会使用作者的服务。

它不传输音频、不替代远程麦克风，也不能代替你确认光标位置。Mac 必须在线并处于已登录的图形桌面会话。

## 在 Mac 上安装

需要 Python 3.10+ 和 macOS。先阅读代码，再执行：

```bash
git clone https://github.com/geekhuashan/voice-bridge.git
cd voice-bridge
python3 scripts/install_macos.py --dry-run
python3 scripts/install_macos.py
python3 ~/.config/voice-bridge/server.py --check
launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/dev.voicebridge.agent.plist
```

安装器生成随机连接口令，保存在 `~/.config/voice-bridge/token`，权限为 `600`。升级会保留已有口令、`.env` 和未显式覆盖的监听/来源配置，并备份上一版代码及 LaunchAgent。安装器本身不启动服务，不自动授予系统权限。

默认只监听 Mac 的 `127.0.0.1:9876`。打开 `http://127.0.0.1:9876` 检查界面。首次粘贴时，按 macOS 提示在“隐私与安全性 → 辅助功能/自动化”中允许运行服务的 Python 控制 System Events。

### 从手机连接

手机需要能访问 Mac：同一可信局域网或你自己的私有网络。用 Mac 的实际局域网地址替换下面的示例 `192.168.1.10`：

```bash
python3 scripts/install_macos.py \
  --bind 0.0.0.0 \
  --allowed-origins http://192.168.1.10:9876
```

若服务已经加载，重新加载修改后的配置：

```bash
launchctl bootout gui/$(id -u)/dev.voicebridge.agent
launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/dev.voicebridge.agent.plist
```

1. 手机上打开 `http://192.168.1.10:9876`。
2. 在 Mac 上用 `pbcopy < ~/.config/voice-bridge/token` 复制口令，通过你信任的方式传到手机，在“连接设置”中保存。不要把口令放进公共链接、截图或日志。
3. 在 Mac 上点中准备输入的位置。
4. 在网页中打开输入法，再手动点击输入法自己的麦克风按钮。

普通 HTTP 只适合可信网络；跨公网使用时配置自己的 HTTPS 反向代理或私有网络，不能直接开放原始 HTTP 端口。网页不能代替你点击第三方输入法的麦克风。

## 可选：AI 润色

复制模板到服务配置目录，再在本机编辑真实密钥：

```bash
cp .env.example ~/.config/voice-bridge/.env
chmod 600 ~/.config/voice-bridge/.env
```

设置 `DEEPSEEK_API_KEY` 后重启服务：

```bash
launchctl kickstart -k gui/$(id -u)/dev.voicebridge.agent
```

在手机上主动开启“DeepSeek 润色”。调用可能产生你自己的 API 费用。关闭时不调用模型；服务或校验失败时直接使用原文，不排队补发。模型名称和可用状态可在 `/health` 查看；密钥不会返回到浏览器。

## 配置

| 环境变量 | 默认值 / 用途 |
| --- | --- |
| `VOICE_INJECTOR_BIND` | `127.0.0.1` |
| `VOICE_INJECTOR_PORT` | `9876` |
| `VOICE_INJECTOR_TOKEN_FILE` | `~/.config/voice-bridge/token` |
| `VOICE_ALLOWED_ORIGINS` | 逗号分隔的允许来源，如 `http://192.168.1.10:9876` |
| `VOICE_FALLBACK_ORIGIN` | 默认无；你的备用 HTTPS 入口，两条路径必须回到同一个 Mac 进程 |
| `VOICE_POLISH_ENV_FILE` | `~/.config/voice-bridge/.env` |
| `VOICE_POLISH_API_KEY` / `DEEPSEEK_API_KEY` | 可选模型密钥；优先显式环境变量，再读取指定配置文件 |
| `VOICE_POLISH_MODEL` | `deepseek-flash` |
| `VOICE_POLISH_TIMEOUT` | `6` 秒 |

运行 `python3 server.py --help` 查看对应参数。配置只接受完整的 HTTP(S) origin，不接受路径、查询参数、账号口令或通配符。PWA 安装需要 HTTPS；普通局域网 HTTP 可以使用网页和主屏幕快捷方式。

## 安全与使用边界

- `/inject` 需要至少 32 字符的口令；默认仅本机监听。
- 正文不超过 2000 字符，请求不超过 16 KiB；相同来源每分钟最多 30 次。
- 消息在十分钟窗口内去重，防止备用链路重试造成重复粘贴。
- 单行限制并不能让任意文字变得可信；发送前确认内容和 Mac 当前焦点。
- 不自动按回车，不排队重发。剪贴板会被本次文字覆盖。
- 日志不记录输入正文；配对口令仅保留在当前浏览器来源的本地存储中。
- 语音识别由你选择的输入法提供，其数据处理方式由输入法决定。

## 开发与测试

```bash
python3 -m unittest discover -s tests -v
```

安装 Node.js 18+ 后，还会执行实际内嵌 JavaScript 的行为测试；无 Node 时该项明确跳过，CI 会安装 Node 并执行。

测试模拟 macOS 粘贴和模型请求，不会在你的应用中输入文字，也不调用付费 API。Linux CI 验证协议与配置；真实 Mac 辅助功能授权、手机输入法和光标粘贴需要在自己的设备上验收。

## 停用与恢复

```bash
launchctl bootout gui/$(id -u)/dev.voicebridge.agent
```

此命令只停服务，保留配置。若需要回退代码，把 `~/.config/voice-bridge/server.py.previous` 复制为同目录的 `server.py`；若修改过启动配置，可使用同目录 `launchagent.previous.plist` 恢复后再加载。不要把备份配置、口令或真实日志提交到仓库。

## 来源

这是从我的个人自动化系统中拆出的独立项目。公开仓库从整理后的通用实现开始，未带入原系统的历史、个人网络地址或凭据。它保留了最初的设计：让手机负责听写，让 Mac 接收文字。
