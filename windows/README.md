# Windows 侧部署

这套脚本把 Windows 11 上四类 code agent 的运行状态汇总成一个 HTTP 接口，供 i.MX280A 板子拉取。

## 1. 安装状态写入脚本

把 `write_status.ps1` 复制到固定位置（路径要写进各 agent 的 hook 配置）：

```
%USERPROFILE%\.agent-status\write_status.ps1
```

## 2. 配置各 agent 的 hooks

`hooks/` 目录下是四个配置模板。**只合并其中的 `hooks` 对象**到你现有的配置里，不要整体覆盖（会丢掉你原来的配置）。

| 模板 | 合并到 | 备注 |
|---|---|---|
| `hooks/claude_code.json` | `%USERPROFILE%\.claude\settings.json` | `Notification` 区分 `permission_prompt` / `idle_prompt` |
| `hooks/codebuddy.json` | `%USERPROFILE%\.codebuddy\settings.json` 或 `.workbuddy\settings.json` | 有 `PermissionRequest` 事件 |
| `hooks/codex.json` | `%USERPROFILE%\.codex\hooks.json` | **改完必须在 Codex CLI 里执行 `/hooks` 信任，否则不生效** |
| `hooks/antigravity.json` | `%USERPROFILE%\.gemini\config\hooks.json` | 无审批事件，该灯不可用 |

所有模板里的 `C:/Users/YOU` 都要替换成你的实际路径，例如 `C:/Users/zhangsan`，**必须用正斜杠**。

状态映射：

- `running` — `UserPromptSubmit` / `PreToolUse` / `PostToolUse` / `PreInvocation` / `PostInvocation`
- `approval` — `PermissionRequest` / `Notification(permission_prompt)`
- `idle` — `Stop` / `SessionEnd` / `Notification(idle_prompt)`

## 3. 启动采集服务

需要 Python 3：

```powershell
python agent_status_collector.py
```

服务监听 `0.0.0.0:8765`：

- `/status` — JSON（看板用）
- `/status.txt` — 每行 `tool,state`（板子用，避免板子 Python 2 的 json 模块缺陷）

查一下 Windows 机器的局域网 IP（板子要访问它）：

```powershell
ipconfig | findstr IPv4
```

Windows 防火墙需要放行 8765 端口入站。

## 4. 验证

浏览器打开 `http://localhost:8765/status`，应该看到四个工具的状态；随便启动一个 agent 跑两下，状态应该变化。

## 限制

- 超过 120 秒没更新的状态自动降为 `idle`，agent 关闭后灯会熄灭。
- 只暴露状态和项目文件夹名，不包含 token、路径全文或对话内容。
- Antigravity IDE 侧没有可靠的审批事件，`approval` 灯对它无效。
