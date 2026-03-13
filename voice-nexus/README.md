# VoiceNexus - 企业级智能语音助手平台

基于多模态大模型的全双工智能语音客服平台，支持实时语音打断、多轮上下文记忆、毫秒级流式响应。

## 📋 项目概述

VoiceNexus 深度融合 ASR（语音识别）、LLM（大语言模型）、TTS（语音合成）三大 AI 能力，结合企业私域知识库实现 RAG 增强问答。

### 核心指标

| 指标 | 数值 |
|------|------|
| 日均处理会话量 | 50 万+ 通 |
| 端到端响应延迟 P99 | < 800ms |
| 首句响应时间 | < 300ms |
| 系统 SLA | 99.92% |

## 🏗️ 项目结构

```
voice-nexus/
├── voice-nexus-common/      # 公共模块（常量、DTO、工具类）
├── voice-nexus-websocket/   # WebSocket 实时通信模块
├── voice-nexus-ai/          # AI 服务模块（LLM、RAG、TTS）
├── voice-nexus-message/     # 消息队列模块（RocketMQ）
└── voice-nexus-app/         # 主应用模块
```

## 🛠️ 技术栈

| 类别 | 技术选型 |
|------|----------|
| **语言/框架** | Java 17, Spring Boot 3.x, Spring Cloud Alibaba |
| **实时通信** | Netty WebSocket |
| **消息队列** | RocketMQ 5.x |
| **缓存/存储** | Redis 7, MySQL 8.0, 阿里云 OSS |
| **AI 框架** | Spring AI, LangChain4j |
| **向量数据库** | Milvus |
| **大模型** | 通义千问 Qwen |
| **监控运维** | Prometheus, Grafana, SkyWalking |

## 🚀 快速开始

### 1. 环境要求

- JDK 17+
- Maven 3.8+
- MySQL 8.0+
- Redis 7+
- RocketMQ 5.x
- Milvus 2.3+（可选）

### 2. 配置

复制配置文件并修改：

```bash
cd voice-nexus-app/src/main/resources
cp application.yml application-local.yml
```

配置以下环境变量或修改配置文件：

```yaml
# 数据库
MYSQL_PASSWORD: your_password

# Redis
REDIS_PASSWORD: your_password

# 大模型 API Key
QWEN_API_KEY: your_api_key
```

### 3. 初始化数据库

```bash
mysql -u root -p < scripts/init.sql
```

### 4. 构建运行

```bash
# 构建
mvn clean package -DskipTests

# 运行
java -jar voice-nexus-app/target/voice-nexus-app-1.0.0-SNAPSHOT.jar
```

### 5. 访问

- REST API: http://localhost:8080/api
- WebSocket: ws://localhost:9090/ws/voice
- 健康检查: http://localhost:8080/api/voice/health

## 📡 WebSocket 协议

### 连接

```
ws://localhost:9090/ws/voice
```

### 消息格式

**开始会话**
```json
{
  "type": "control",
  "sessionId": "your-session-id",
  "data": "start"
}
```

**发送文本**
```json
{
  "type": "text",
  "sessionId": "your-session-id",
  "data": "你好，我想咨询一下产品"
}
```

**发送音频（Base64）**
```json
{
  "type": "audio",
  "sessionId": "your-session-id",
  "data": "base64-encoded-audio-data",
  "isFinal": false
}
```

**打断**
```json
{
  "type": "control",
  "sessionId": "your-session-id",
  "data": "interrupt"
}
```

**心跳**
```json
{
  "type": "heartbeat",
  "sessionId": "your-session-id"
}
```

## 📊 API 接口

### 创建会话

```http
POST /api/voice/session/create
```

### 结束会话

```http
POST /api/voice/session/{sessionId}/end
```

### 获取会话状态

```http
GET /api/voice/session/{sessionId}/status
```

### 文本对话

```http
POST /api/voice/chat?sessionId=xxx&message=你好
```

### 系统状态

```http
GET /api/voice/system/status
```

## 🔧 核心功能

### 1. 全双工语音交互

- 支持实时语音打断（VAD 检测）
- 流式 ASR → LLM → TTS 管道
- 首句响应 < 300ms

### 2. RAG 增强问答

- Milvus 向量检索 + BM25 关键词检索
- RRF 融合算法 + Rerank 精排
- 支持多租户知识库隔离

### 3. 多模型路由

- 根据问题复杂度智能路由
- 简单问题 → Qwen-Turbo（低成本）
- 复杂问题 → Qwen-Max（高质量）

### 4. 容错兜底

- Sentinel 熔断降级
- 三层输出校验（Prompt/代码/业务）
- 500+ 预置兜底话术

### 5. 异步解耦

- RocketMQ 异步处理音频存储、评分、审计
- Redis 会话管理（滑动窗口）

## 📈 监控

### Prometheus 指标

- `voice_nexus_connections` - 当前连接数
- `voice_nexus_sessions` - 活跃会话数
- `voice_nexus_llm_latency` - LLM 调用延迟
- `voice_nexus_asr_latency` - ASR 识别延迟

### 健康检查

```http
GET /api/voice/health
GET /actuator/health
```

## 📝 License

MIT License

## 🤝 Contributing

欢迎提交 Issue 和 Pull Request!