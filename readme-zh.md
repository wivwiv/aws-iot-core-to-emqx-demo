# AWS IoT Core 迁移到 EMQX 方案演示

本文档将详细介绍如何在不修改 AWS IoT SDK 的前提下，将 AWS IoT Core 业务平滑迁移到 EMQX 6.1。我们将使用 Python Flask 构建一个模拟 AWS IoT Core 认证与授权逻辑的后端服务，并通过 EMQX 的 HTTP 认证/授权功能对接。

请参照[快速开始](#4-快速开始)部分完成 demo 环境的搭建。

## 1. 背景与目标

在物联网平台迁移过程中，最大的痛点往往是存量设备固件的修改。AWS IoT Core 使用双向 TLS 认证，并且拥有灵活的 Policy 策略。为了实现**零代码修改**迁移，我们需要：

1.  **兼容连接协议**：EMQX 支持 MQTT over TLS，且配置灵活。
2.  **兼容认证方式**：保留设备端的证书，除了 TLS 层验证外，EMQX 通过 HTTP 扩展钩子验证证书信息的合法性。
3.  **兼容权限策略**：AWS IoT Policy 是基于 JSON 的策略文档。我们将实现一个简单的转换层，将 AWS Policy 映射为 EMQX 的发布/订阅权限。


## 2. 方案架构

本 Demo 包含以下组件：

*   **接入层 (EMQX)**：运行在 Docker 中的 EMQX 6.1.0，一个 MQTT Platform，它可以被部署在任意云服务中。配置了 HTTP 认证和授权，开启了 TLS 双向认证。
    *   认证：通过 HTTP POST `/auth` 接口验证设备证书。
    *   授权：通过 HTTP POST `/authorize` 接口验证设备发布/订阅权限。
    *   证书：使用 AWS IoT Core 相同的证书进行双向认证，确保设备端的身份合法性。
*   **控制层 (Flask App)**：
    *   提供 HTTP 接口供 EMQX 查询认证 (AuthN) 和授权 (AuthZ)。
    *   解析并模拟 AWS IoT Policy 逻辑。
    *   提供 Web 管理界面。
*   **数据层 (JSON)**：模拟 AWS IoT Core 的 Registry，存储 Thing 和 Policy 信息。
*   **设备端**：使用 `aws-iot-device-sdk-python-v2`，无需修改代码逻辑，仅需指向 EMQX 地址。

```mermaid
graph TD
    Device[设备 (AWS IoT SDK)] -->|MQTTS (8883)| EMQX
    EMQX -->|HTTP POST /auth| Flask[Flask Backend]
    EMQX -->|HTTP POST /authorize| Flask
    Flask <-->|Read/Write| JSON[data.json]
    User[用户] -->|Web UI| Flask
```

## 3. 前置条件

*   Docker & Docker Compose
*   Python 3.8+
*   OpenSSL (用于生成测试证书)

## 4. 快速开始

### 4.1 环境准备与证书生成

首先，我们需要生成一套测试用的 CA 和客户端证书，模拟 AWS IoT 的证书体系。

```bash
# 赋予脚本执行权限并运行
chmod +x gen-certs.sh
./gen-certs.sh
```

该脚本会在 `certs/` 目录下生成 `ca.pem`, `cert.pem` (Server), `client.pem` (Device) 等文件。

证书信息：

- **CA 证书**：`certs/ca.pem`
- **服务器证书**：`certs/cert.pem`
  - Common Name (CN) 为 `emqx`
  - 证书有效期为 1 年
- **设备证书**：`certs/client.pem`
  - Common Name (CN) 为 `test-device-tls`
  - 证书有效期为 1 年

实际运行时，设备端需要使用 `emqx` 作为服务器主机名进行连接，否则会验证失败。你可以重新生成服务器证书，将 Common Name (CN) 设置为服务器的 IP 地址或者域名。

### 4.2 启动服务 (EMQX + Auth Backend)

使用 Docker Compose 启动 EMQX 和 Python 认证后端服务。

```bash
docker compose up -d
```

这将会启动：
- **emqx**: 运行在 1883 (TCP) 和 8883 (SSL/TLS) 端口
  - 打开了 TLS 双向认证，要求设备端提供证书。
  - 如果需要进行其他配置或者查看设备状态，可以打开 EMQX 的 Web 管理界面（默认端口 18083，用户名 `admin`，密码 `public`）。
- **app**: 运行在 5050 端口的认证服务，使用 data.json 来存储 Thing 和 Policy 信息。

### 4.3 验证迁移 (运行客户端)

我们提供了一个使用 AWS IoT SDK 的测试脚本 `test_client_tls.py`，它使用双向 TLS 认证连接到 EMQX。你可以使用 Docker Compose 中的 Python 环境来运行它，无需在本地安装复杂的依赖。

```bash
docker compose run --rm client sh -c "pip install -r requirements.txt && python3 test_client_tls.py"
```

**预期输出**：
```text 
Connecting to emqx with client ID 'test-device-tls'...
Connected!
Subscribing to topic 'test/topic'...
Subscribed with QoS.AT_LEAST_ONCE
Publishing 10 messages to topic 'test/topic' with 1s interval...
Received message from topic 'test/topic': b'Hello from AWS IoT SDK (TLS) to EMQX! #1 @ 1767680553'
Received message from topic 'test/topic': b'Hello from AWS IoT SDK (TLS) to EMQX! #2 @ 1767680554'
Received message from topic 'test/topic': b'Hello from AWS IoT SDK (TLS) to EMQX! #3 @ 1767680555'
Received message from topic 'test/topic': b'Hello from AWS IoT SDK (TLS) to EMQX! #4 @ 1767680556'
Received message from topic 'test/topic': b'Hello from AWS IoT SDK (TLS) to EMQX! #5 @ 1767680557'
Received message from topic 'test/topic': b'Hello from AWS IoT SDK (TLS) to EMQX! #6 @ 1767680558'
Received message from topic 'test/topic': b'Hello from AWS IoT SDK (TLS) to EMQX! #7 @ 1767680559'
Received message from topic 'test/topic': b'Hello from AWS IoT SDK (TLS) to EMQX! #8 @ 1767680560'
Received message from topic 'test/topic': b'Hello from AWS IoT SDK (TLS) to EMQX! #9 @ 1767680561'
Received message from topic 'test/topic': b'Hello from AWS IoT SDK (TLS) to EMQX! #10 @ 1767680562'
10 message(s) received.
Disconnecting...
Disconnected!
```

如果看到上述日志，说明设备成功通过 EMQX 连接，并通过了我们的 Python 后端进行的认证和鉴权。

## 5. 核心实现解析

### 5.1 EMQX 配置

在 `config/emqx.conf` 中，我们配置了 `password_based` 认证和 HTTP 授权。关键点在于我们将 TLS 设为 `verify_peer` 但允许连接（为了演示方便，实际生产需导入 CA），并将证书信息传递给后端。

#### 监听器配置

强制要求客户端提供证书 (`verify_peer`)，确保只有持有合法证书的设备才能发起 TLS 握手。

```hocon
listeners.ssl.default {
  bind = 8883
  ssl_options {
    keyfile = "etc/certs/key.pem"
    certfile = "etc/certs/cert.pem"
    cacertfile = "etc/certs/cacert.pem"
    verify = verify_peer
    fail_if_no_peer_cert = true
  }
}
```

#### MQTT 配置

将客户端证书的 PEM 内容作为用户名，以便在后端进行验证。

```hocon
mqtt.peer_cert_as_username = pem
```

#### 认证配置

```hocon
authentication = [
  {
    mechanism = "password_based"
    backend = "http"
    method = "post"
    url = "http://app:5050/auth"
    headers {
      "content-type" = "application/json"
    }
    body {
      clientid = "${clientid}"
      username = "${username}"
      password = "${password}"
      cert_cn = "${cert_common_name}"
      # cert_pem = "${cert_pem}"
    }
  }
]
```

EMQX 会向配置的 URL 发送 HTTP POST 请求，携带客户端信息。

**请求示例**：

```json
{
  "clientid": "test-device-tls",
  "username": "MIIDKjCCAhKgAwIBAgIUYu...",
  "cert_cn": "test-device-tls"
}
```

- `username`: 由于配置了 `mqtt.peer_cert_as_username = pem`，此处为客户端证书的 PEM 内容。
- `cert_cn`: 客户端证书的 Common Name。

**响应示例**：

- 允许连接：`{"result": "allow", "is_superuser": false}`
- 拒绝连接：`{"result": "deny"}`

#### 授权

除了认证，我们还配置了 HTTP 授权（Authorization）。当设备尝试发布或订阅时，EMQX 会请求 `/authorize` 接口。

```hocon
authorization {
  sources = [
    {
      type = http
      url = "http://app:5050/authorize"
      body {
        clientid = "${clientid}"
        topic = "${topic}"
        action = "${action}"
      }
    }
  ]
}
```


### 5.2 Python 实现客户端认证

在 AWS IoT 的核心逻辑中，关联并不是自动通过 CN (Common Name) 实现的，而是通过 证书 ID (Certificate ID) 在 AWS 后台数据库中的映射关系实现的。

当证书上传到 AWS 或由 AWS 生成证书时，AWS 会为该证书生成一个唯一的 Certificate ID（它是证书公钥的 SHA-256 哈希值）
- 关联方式：在 AWS IoT 的数据库里，会建立一条记录：CertificateID <-> ThingName。
- 连接时：当设备连接时，AWS 识别出证书的 ID，然后去数据库查：“这个 ID 关联了哪个 Thing？”。
- 结论：即使你的证书 CN 写的是 "MyDevice"，但如果你在控制台里把它关联（Attach）给了名为 "Robot_A" 的 Thing，那么在云端看来，这个设备就是 "Robot_A"。

在 `app.py` 中，`/auth` 接口接收 EMQX 传来的证书信息。

1.  **提取证书**：从 `username` 字段获取 PEM 证书内容，并解码为 DER 格式。
2.  **计算指纹**：计算证书的 SHA-256 哈希值，得到 Certificate ID（模拟 AWS IoT 逻辑）。
3.  **关联查询**：在 `data.json` 中查找该证书 ID (或 Thing Name) 对应的 Thing。
4.  **验证结果**：如果找到关联的 Thing，则允许连接；否则拒绝。

```python
# app.py 核心逻辑示意
def auth():
    req = request.json
    cert_pem = req.get('username')
    # 实际项目中，应通过 Cert ID 查找数据库中的 Thing
    # 本 Demo 简化为直接匹配 Thing Name
    if find_thing_by_clientid(req.get('clientid')):
        return jsonify({"result": "allow"})
    return jsonify({"result": "deny"})
```


### 5.3 Python 模拟 AWS Policy

在 `app.py` 中，我们实现了一个简单的 Policy 评估器。AWS Policy 结构如下：

`data.json` 文件模拟了 AWS IoT 的注册表（Registry），包含设备（Things）和策略（Policies）定义。

```json
{
  "things": [
    {
      "thingName": "test-device-tls",
      "policyNames": ["TestPolicy"],
      "certId": "test-device-tls" 
    }
  ],
  "policies": {
    "TestPolicy": {
      "Version": "2012-10-17",
      "Statement": [
        {
          "Effect": "Allow",
          "Action": ["iot:Publish", "iot:Subscribe"],
          "Resource": ["test/topic"]
        }
      ]
    }
  }
}
```

当 EMQX 请求 `/authorize` 时，我们将 MQTT Action (`publish`/`subscribe`) 映射为 AWS Action (`iot:Publish`/`iot:Subscribe`)，并检查资源匹配情况。


## 6. 总结

通过引入一个轻量级的适配层，我们成功实现了 AWS IoT Core 到 EMQX 的无缝迁移。EMQX 强大的 HTTP 扩展能力使得我们能够复用原有的业务逻辑和数据模型，极大降低了迁移成本。
