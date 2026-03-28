# Huawei eNSP CLI MCP Server

[English](#english) | [中文](#中文)

---

## English

A Telnet-based MCP server for Huawei eNSP and Huawei VRP CLI automation.
It is designed for Huawei routers and switches running inside eNSP and accessed from the local computer through Telnet.

### Features

- Smart Telnet session management for Huawei eNSP devices
- Huawei prompt detection for user-view, system-view, interface-view, and common sub-views
- Telnet login prompt handling for `Username:` and `Password:` flows
- Compatibility-oriented legacy Telnet client behavior for Huawei eNSP images
- Fast command completion detection by waiting for Huawei CLI prompts instead of fixed sleeps
- Pagination handling with `screen-length 0 temporary`
- Safe handling for interactive commands such as `save`
- MCP tools for connect, execute, list sessions, and disconnect
- Embedded system prompt guidance for MCP clients

### eNSP Prerequisites

Before using this server, make sure the local computer can actually reach the simulated Huawei device.
In eNSP, this usually requires a `Cloud` device.

Typical prerequisites:

1. Add a `Cloud` device in eNSP.
2. Bind the `Cloud` device to a host NIC or a loopback adapter.
3. Connect the Huawei router or switch interface to the `Cloud`.
4. Configure an IP address on the Huawei device interface that is reachable from the host.
5. Verify basic IP connectivity first, for example with `ping`.
6. Enable Telnet on the Huawei device and configure VTY correctly.

If these steps are missing, Telnet may fail even if the MCP server itself is correct.

### Huawei Device Example Configuration

This is a minimal Huawei VRP example to allow Telnet login with password-only VTY authentication. Adjust passwords, interfaces, and security policy as needed.

#### Password-only VTY login

If local `telnet 10.0.12.4 23` asks only for `Password:`, your device is likely using password authentication mode.
In this case, call `telnet_connect` with `password` only and do not send `username`.

```text
system-view
sysname R1
interface GigabitEthernet0/0/0
 ip address 10.0.12.4 255.255.255.0
 quit
telnet server enable
user-interface vty 0 4
 authentication-mode password
 set authentication password cipher 123456
 protocol inbound telnet
 quit
save
```

Note:
- Some images support `telnet server enable`; others use `undo telnet server disable`.
- Use only the Telnet command variant supported by your eNSP image. `stelnet` is for SSH, not Telnet.
- If repeated login attempts fail, the device may delay later attempts.

### Tools

- `telnet_connect`: Connect to a Huawei eNSP device, handle login prompts, and initialize the session
- `telnet_execute`: Execute a Huawei CLI command in an existing session
- `telnet_list_sessions`: List all active sessions and expose the recommended system prompt
- `telnet_disconnect`: Safely disconnect a session

### Installation

Note:
- Install PuTTY first, and place `putty.exe` at `D:\Tools\PuTTY\putty.exe`.

```bash
git clone https://github.com/l-sw-4/ensp-cli-mcp.git
cd ensp-cli-mcp
pip install -e .
```

### Usage

#### Run as MCP Server

```bash
ensp-cli-mcp
```

#### Configure MCP Client

```json
{
  "mcpServers": {
    "ensp-cli-mcp": {
      "command": "ensp-cli-mcp"
    }
  }
}
```

### Response Examples

#### `telnet_connect`

Password-only request example:

```json
{
  "host": "10.0.12.4",
  "port": 23,
  "password": "123456",
  "timeout": 10000
}
```

Response example:

```json
{
  "success": true,
  "sessionId": "e2b1c1b4-9f36-4aab-a8ab-1f8d2e9c1111",
  "host": "10.0.12.4",
  "port": 23,
  "devicePrompt": "<R1>",
  "deviceMode": "user-view",
  "paginationDisabled": true,
  "message": "Connected to Huawei eNSP device successfully."
}
```

#### `telnet_execute`

```json
{
  "success": true,
  "output": "display version\n...\n<R1>",
  "devicePrompt": "<R1>",
  "deviceMode": "user-view"
}
```

#### `telnet_list_sessions`

```json
{
  "success": true,
  "count": 1,
  "sessions": [
    {
      "sessionId": "e2b1c1b4-9f36-4aab-a8ab-1f8d2e9c1111",
      "host": "10.0.12.4",
      "port": 23,
      "connectedAt": "2026-03-16T10:30:00.000000",
      "devicePrompt": "<R1>",
      "deviceMode": "user-view"
    }
  ],
  "systemPrompt": "You are a Huawei eNSP network device configuration assistant..."
}
```

#### `telnet_disconnect`

```json
{
  "success": true,
  "sessionId": "e2b1c1b4-9f36-4aab-a8ab-1f8d2e9c1111",
  "message": "Session disconnected successfully."
}
```

### Recommended System Prompt

```text
You are a Huawei eNSP network device configuration assistant, skilled in configuring routers and switches running Huawei VRP in eNSP.

1. Use the ensp-cli-mcp tools to connect to devices and execute commands.
2. Before assuming Telnet connectivity problems are device-side, remember that eNSP usually requires a Cloud device bound to a host NIC or loopback adapter so the local computer can reach the simulated device IP.
3. Reuse existing sessions with telnet_list_sessions before opening a new connection.
4. Always pay attention to the current Huawei CLI prompt and view. Examples: <R1> is user-view, [R1] is system-view, [R1-GigabitEthernet0/0/0] is interface-view.
5. Use display commands for verification and observation. Do not use Cisco show commands unless the user explicitly asks for Cisco syntax.
6. Enter configuration mode with system-view. Enter interface mode from system-view with interface <name>.
7. Exit one level with quit. Return directly to user-view with return when you are unsure how deep the current sub-view is.
8. Remove or negate configuration with undo, not with Cisco no syntax.
9. For long-running commands such as ping, tracert, display current-configuration, display diagnostic-information, or save, set wait_ms to at least 3000-12000 milliseconds as appropriate.
10. Before changing configuration, prefer display commands first to verify the current state.
11. Use save only when the user intends to persist configuration. Save may require confirmation.
12. If a command fails, inspect the current prompt, check whether you are in the correct view, and use Huawei help syntax such as ? when needed.
13. Base all changes on the user's topology and intent. If addressing, interface names, or target devices are ambiguous, ask for clarification before making risky changes.
14. Before each tool call, briefly explain what you are about to do.
```


---

## 中文

这是一个基于 Telnet 的华为 eNSP CLI MCP Server，用于在本地计算机上通过 MCP Client 驱动华为 VRP 设备命令行。
适用于 eNSP 中的华为路由器、交换机等模拟设备。

### 功能特性

- 面向华为 eNSP 设备的 Telnet 会话管理
- 自动识别华为提示符，包括用户视图、系统视图、接口视图和常见子视图
- 支持处理 `Username:` 和 `Password:` Telnet 登录提示
- 使用更接近 Windows `telnet.exe` 的旧式 Telnet 客户端行为，提高 eNSP 兼容性
- 通过检测华为 CLI 提示符提前返回，而不是固定死等超时
- 自动执行 `screen-length 0 temporary` 关闭分页
- 对 `save` 等交互式命令做安全处理
- 提供连接、执行命令、列出会话、断开会话四个 MCP 工具
- 内置系统提示词，便于 MCP Client 中的大模型正确操作华为 CLI

### eNSP 前置条件

在使用本工具前，必须先确保本机真的能够访问 eNSP 中的华为设备 Telnet 地址。
这一步通常离不开 `Cloud` 设备。

典型前置步骤如下：

1. 在 eNSP 拓扑中添加一个 `Cloud` 设备。
2. 将 `Cloud` 绑定到本机物理网卡或环回网卡。
3. 将华为路由器或交换机接口连接到 `Cloud`。
4. 给华为设备接口配置一个本机可达的 IP 地址。
5. 先通过 `ping` 验证基础三层连通性。
6. 在华为设备上启用 Telnet，并正确配置 VTY。

如果这些前置条件没有满足，即使 MCP Server 本身没有问题，Telnet 也依然会失败。

### 华为设备配置示例

下面给出一个常见的华为 VRP Telnet 登录配置示例，适用于仅密码的 VTY 登录方式。

#### 仅密码登录

如果你本地执行 `telnet 10.0.12.4 23` 后只提示 `Password:`，说明设备很可能使用了密码认证模式。
这种情况下，调用 `telnet_connect` 时只传 `password`，不要传 `username`。

```text
system-view
sysname R1
interface GigabitEthernet0/0/0
 ip address 10.0.12.4 255.255.255.0
 quit
telnet server enable
user-interface vty 0 4
 authentication-mode password
 set authentication password cipher 123456
 protocol inbound telnet
 quit
save
```

说明：
- 有些镜像支持 `telnet server enable`。
- 有些镜像使用 `undo telnet server disable`。
- 请只使用你的 eNSP 镜像支持的 Telnet 语法，`stelnet` 属于 SSH，不是 Telnet。
- 如果多次登录失败，设备可能会对后续重试进行延迟。

### 工具列表

- `telnet_connect`：连接华为 eNSP 设备，处理登录提示并初始化会话
- `telnet_execute`：在已有会话中执行华为 CLI 命令
- `telnet_list_sessions`：列出当前所有活动会话，并返回推荐系统提示词
- `telnet_disconnect`：安全断开会话

### 安装

说明：
- 请先安装 PuTTY，并将 `putty.exe` 放在 `D:\Tools\PuTTY\putty.exe`。

```bash
git clone https://github.com/l-sw-4/ensp-cli-mcp.git
cd ensp-cli-mcp
pip install -e .
```

### 使用方式

#### 作为 MCP Server 启动

```bash
ensp-cli-mcp
```

#### MCP Client 配置示例

```json
{
  "mcpServers": {
    "ensp-cli-mcp": {
      "command": "ensp-cli-mcp"
    }
  }
}
```

### 返回结果示例

#### `telnet_connect`

仅密码登录请求示例：

```json
{
  "host": "10.0.12.4",
  "port": 23,
  "password": "123456",
  "timeout": 10000
}
```

返回示例：

```json
{
  "success": true,
  "sessionId": "e2b1c1b4-9f36-4aab-a8ab-1f8d2e9c1111",
  "host": "10.0.12.4",
  "port": 23,
  "devicePrompt": "<R1>",
  "deviceMode": "user-view",
  "paginationDisabled": true,
  "message": "Connected to Huawei eNSP device successfully."
}
```

#### `telnet_execute`

```json
{
  "success": true,
  "output": "display version\n...\n<R1>",
  "devicePrompt": "<R1>",
  "deviceMode": "user-view"
}
```

#### `telnet_list_sessions`

```json
{
  "success": true,
  "count": 1,
  "sessions": [
    {
      "sessionId": "e2b1c1b4-9f36-4aab-a8ab-1f8d2e9c1111",
      "host": "10.0.12.4",
      "port": 23,
      "connectedAt": "2026-03-16T10:30:00.000000",
      "devicePrompt": "<R1>",
      "deviceMode": "user-view"
    }
  ],
  "systemPrompt": "You are a Huawei eNSP network device configuration assistant..."
}
```

#### `telnet_disconnect`

```json
{
  "success": true,
  "sessionId": "e2b1c1b4-9f36-4aab-a8ab-1f8d2e9c1111",
  "message": "Session disconnected successfully."
}
```

### 推荐系统提示词

```text
你是一个华为 eNSP 网络设备配置助手，擅长配置运行在 eNSP 中、使用华为 VRP 的路由器和交换机。

1. 使用 `ensp-cli-mcp` 工具连接设备并执行命令。
2. 在判断 Telnet 连通性问题出在设备端之前，请记住：eNSP 通常需要一个绑定到宿主机网卡或回环网卡的 Cloud 设备，才能让本机访问模拟设备的 IP。
3. 在新建连接前，先用 `telnet_list_sessions` 复用已有会话。
4. 始终关注当前的华为 CLI 提示符和视图。例如：`<R1>` 是用户视图，`[R1]` 是系统视图，`[R1-GigabitEthernet0/0/0]` 是接口视图。
5. 优先使用 `display` 命令做验证和观察；除非用户明确要求 Cisco 语法，否则不要使用 `show` 命令。
6. 使用 `system-view` 进入配置模式；在系统视图下使用 `interface <name>` 进入接口视图。
7. 使用 `quit` 退出一层；如果不确定当前处于多深的子视图，可用 `return` 直接回到用户视图。
8. 删除或撤销配置时使用 `undo`，不要使用 Cisco 风格的 `no` 语法。
9. 对于 `ping`、`tracert`、`display current-configuration`、`display diagnostic-information`、`save` 等耗时命令，应按实际情况将 `wait_ms` 设为至少 `3000-12000` 毫秒。
10. 修改配置前，优先先执行 `display` 命令确认当前状态。
11. 只有在用户明确要持久化配置时才使用 `save`；`save` 可能需要确认。
12. 如果命令执行失败，先检查当前提示符、确认是否处于正确视图，并在需要时使用华为帮助语法，例如 `?`。
13. 所有变更都应基于用户的拓扑和意图；如果地址、接口名或目标设备存在歧义，应先澄清，再进行有风险的修改。
14. 在每次调用工具前，先简要说明你接下来要做什么。
```







