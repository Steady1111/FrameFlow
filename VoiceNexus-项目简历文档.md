# VoiceNexus - 企业级智能语音助手平台

## 项目文档 v1.0

---

## 目录

1. [项目概述](#1-项目概述)
2. [核心技术栈](#2-核心技术栈)
3. [核心业务工作流](#3-核心业务工作流)
4. [简历核心职责与技术亮点](#4-简历核心职责与技术亮点)
5. [面试防身指南](#5-面试防身指南)
6. [简历成品示例](#6-简历成品示例)

---

## 1. 项目概述

### 项目名称
**VoiceNexus - 基于多模态大模型的企业级智能语音助手平台**

### 项目简介
VoiceNexus 是一款面向 B 端电商/金融客户的全双工智能语音客服平台，旨在替代传统人工坐席，支持**实时语音打断、多轮上下文记忆、毫秒级流式响应**。

系统深度融合三大 AI 能力：
- **ASR**（Automatic Speech Recognition）- 语音识别
- **LLM**（Large Language Model）- 大语言模型
- **TTS**（Text-to-Speech）- 语音合成

结合企业私域知识库实现 RAG 增强问答。

### 核心指标
| 指标 | 数值 |
|------|------|
| 日均处理会话量 | 50 万+ 通 |
| 端到端响应延迟 P99 | < 800ms |
| 首句响应时间 | < 300ms |
| 人工客服成本降低 | 65% |
| 线索转化率提升 | 23% |

---

## 2. 核心技术栈

| 类别 | 技术选型 |
|------|----------|
| **语言/框架** | Java 17, Spring Boot 3.x, Spring Cloud Alibaba |
| **实时通信** | Spring WebSocket + Netty (自定义 Handler) |
| **消息队列** | RocketMQ 5.x (事务消息、延迟消息) |
| **缓存/存储** | Redis 7 (Cluster 模式), MySQL 8.0 (分库分表), 阿里云 OSS |
| **AI 框架** | Spring AI Alibaba, LangChain4j |
| **向量数据库** | Milvus / PGVector (混合检索) |
| **大模型** | 通义千问 Qwen-Max / GPT-4o (多模型路由) |
| **ASR/TTS** | 阿里云 NUI SDK (实时流式) |
| **监控运维** | Prometheus + Grafana, SkyWalking, Arthas |

---

## 3. 核心业务工作流

### 全双工语音交互链路架构图

```
┌──────────────────────────────────────────────────────────────────────────────┐
│                        VoiceNexus 全双工语音交互链路                          │
└──────────────────────────────────────────────────────────────────────────────┘

【用户端】                      【服务端】                           【AI层】
    │                              │                                   │
    │ ① WebSocket 握手建连         │                                   │
    │ ─────────────────────────>   │                                   │
    │   (携带 JWT Token + 会话ID)  │                                   │
    │                              │ ② 初始化 Session                  │
    │                              │    Redis 写入会话元数据            │
    │                              │    加载历史对话上下文              │
    │                              │                                   │
    │ ③ 实时推送 PCM 音频流        │                                   │
    │ ─────────────────────────>   │                                   │
    │   (每 100ms 一个音频帧)      │                                   │
    │                              │ ④ 音频帧写入 RingBuffer           │
    │                              │    异步上传 OSS (用于审计)         │
    │                              │                                   │
    │                              │ ⑤ 流式调用 ASR ──────────────────> │ ASR 服务
    │                              │    (实时返回中间识别结果)          │
    │                              │                                   │
    │ ⑥ 下发 ASR 中间结果 (可选)   │ <─────────────────────────────────│
    │ <─────────────────────────   │                                   │
    │                              │                                   │
    │                              │ ⑦ ASR 句尾确认 -> 触发 LLM 链路   │
    │                              │    ┌─────────────────────────┐    │
    │                              │    │ a. RAG 检索知识库       │    │
    │                              │    │    (Milvus 语义+关键词)  │───>│ 向量DB
    │                              │    │ b. 组装结构化 Prompt    │    │
    │                              │    │ c. 意图识别 + 槽位抽取  │    │
    │                              │    │ d. 流式调用 LLM         │───>│ LLM 服务
    │                              │    └─────────────────────────┘    │
    │                              │                                   │
    │                              │ ⑧ LLM 流式返回 Token             │
    │                              │    每 N 个字符触发 TTS 合成 ─────>│ TTS 服务
    │                              │                                   │
    │ ⑨ 流式下发音频 PCM 帧        │ <─────────────────────────────────│
    │ <─────────────────────────   │                                   │
    │   (边生成边播放, 首句<300ms) │                                   │
    │                              │                                   │
    │ ⑩ 用户打断 (检测到新语音)    │                                   │
    │ ─────────────────────────>   │                                   │
    │                              │ ⑪ 立即中断当前 TTS 推流           │
    │                              │    回到步骤 ④ 开始新一轮          │
    │                              │                                   │
```

### 关键设计点

1. **全双工打断**
   - 服务端维护 `SpeakingState` 状态机
   - 用户开口瞬间通过 VAD（Voice Activity Detection）检测
   - 立即中断 TTS 下行流，避免"抢话"体验

2. **流水线并行**
   - ASR 识别、RAG 检索、LLM 生成、TTS 合成采用异步流水线
   - 首字响应不等待完整句子

3. **会话隔离**
   - 每个 WebSocket 连接绑定独立的 Disruptor RingBuffer
   - 避免跨会话干扰

---

## 4. 简历核心职责与技术亮点

### 亮点一：WebSocket 高并发长连接架构设计

**[Situation]** 
系统峰值需支持 **2 万+** 并发长连接，单连接平均时长 3 分钟，原生 Tomcat WebSocket 在高负载下频繁出现连接假死和 OOM。

**[Task]** 
重构实时通信层，保障长连接稳定性，连接成功率 > 99.95%，内存占用降低 50%。

**[Action]**
- 基于 **Netty** 自研 WebSocket 服务，采用主从 Reactor 线程模型
- IO 线程与业务线程池（`AI-Invoke-Pool`）严格隔离，避免 AI 接口慢调用阻塞连接
- 设计 **心跳探活 + 死连接剔除** 机制：
  - 客户端每 15s 发送 Ping
  - 服务端 45s 未收到心跳主动断开并触发重连通知
- 引入 **对象池（ObjectPool）** 复用音频帧缓冲区
- 配合堆外内存（DirectByteBuffer）减少 GC 压力

**[Result]** 
- 单节点稳定承载 **5000** 并发连接
- Full GC 频率从 5 次/小时降至 **0**
- WebSocket 连接成功率从 98.2% 提升至 **99.97%**

---

### 亮点二：RAG 增强问答与多模型路由策略

**[Situation]** 
客服场景涉及产品手册、FAQ、政策法规等 10 万+ 文档，纯大模型回答准确率仅 72%，且存在幻觉风险。

**[Task]** 
引入 RAG 架构，将回答准确率提升至 90%+，并支持多模型灰度切换。

**[Action]**
- 使用 **Spring AI Alibaba** 构建 RAG Pipeline
  - 文档经 `RecursiveCharacterTextSplitter` 分块
  - 调用 Embedding 模型写入 **Milvus** 向量库
- 设计 **混合检索策略**：
  - 语义检索（Cosine Similarity）
  - BM25 关键词检索
  - RRF（Reciprocal Rank Fusion）算法融合排序
  - Top-K 召回后进行 Rerank 精排
- 实现 **多模型路由网关**：
  - 根据问题复杂度（Token 数、意图类别）动态路由
  - 简单问题 → Qwen-Turbo
  - 复杂问题 → GPT-4o
  - 节省 40% Token 成本
- Prompt 模板采用 **System + Few-shot + CoT** 结构
- 对抽取类任务强制 JSON Schema 输出

**[Result]** 
- 知识库问答准确率从 72% 提升至 **91.3%**
- 幻觉率从 8% 降至 **1.5%**
- 综合 Token 成本下降 **38%**

---

### 亮点三：RocketMQ 异步解耦与 Redis 会话管理

**[Situation]** 
语音交互链路中，音频存储、通话记录落库、线索评分、合规审计等操作若同步执行，P99 延迟超过 2s。

**[Task]** 
通过异步化改造，主链路 P99 延迟控制在 800ms，同时保证数据最终一致性。

**[Action]**
- 引入 **RocketMQ** 进行链路解耦：
  - `AUDIO_UPLOAD_TOPIC`：音频异步上传 OSS + 落库
    - 使用延迟消息（Level 3 = 10s）确保上传完成后再触发审计
  - `LEAD_SCORING_TOPIC`：通话结束后发送事务消息
    - 下游消费进行线索打分和 CRM 回调
    - 保证评分与业务状态的原子性
- 使用 **Redis Hash** 存储多轮对话上下文（Session Context）
  - 设计滑动窗口策略保留最近 10 轮对话
  - TTL 30 分钟自动过期
- 关键指标实时写入 Redis Stream，Grafana 面板秒级监控

**[Result]** 
- 主链路 P99 从 2.1s 降至 **780ms**
- 消息堆积从日均 5 次告警降至 **0**
- 高峰期削峰效率提升 **60%**

---

### 亮点四：LLM 容错兜底与 SLA 保障体系

**[Situation]** 
大模型接口存在不可控因素：超时（P99 > 3s）、限流、格式错误、幻觉输出，直接影响用户体验和业务转化。

**[Task]** 
设计多层容错机制，保证语音助手 SLA **99.9%**，即使 LLM 不可用也能完成基本交互。

**[Action]**
- **超时熔断**：
  - LLM 调用设置 3s 超时
  - 连续失败 5 次触发 **Sentinel 熔断**
  - 自动降级至备用模型（Qwen-Turbo）或规则引擎
- **输出校验三层机制**：
  - L1：Prompt 约束 + Few-shot 强化格式
  - L2：代码层 JSON Schema 校验，解析失败触发 Retry（最多 2 次）
  - L3：业务逻辑校验（手机号正则、意图枚举值），失败走反问话术
- **兜底话术库**：
  - 针对高频场景预置 500+ 兜底回复
  - AI 全链路异常时随机返回合理话术，保证对话不中断
- **幻觉检测**：
  - 对关键实体（价格、电话、地址）进行二次校验
  - 与知识库比对，不一致时拒绝输出并告警

**[Result]** 
- 系统 SLA 从 98.5% 提升至 **99.92%**
- 用户感知到的"无响应"率从 3.2% 降至 **0.15%**

---

### 亮点五：端到端耗时优化与可观测性建设

**[Situation]** 
语音交互对延迟极度敏感，用户容忍上限 1.5s，需精准定位瓶颈并持续优化。

**[Task]** 
建立全链路 Tracing，P99 延迟从 1.8s 优化至 800ms，首句响应 < 300ms。

**[Action]**
- 接入 **SkyWalking** 实现全链路追踪
  - 自定义 Span 覆盖：WebSocket 接收 → ASR → RAG 检索 → LLM → TTS → 推流
- 分析发现 LLM 占比 65%+，优化措施：
  - 启用 **Streaming** 模式，首 Token 到达即触发 TTS
  - **Prompt 压缩**：移除冗余上下文，Token 数从 2000 降至 800
  - **连接池预热**：LLM HTTP Client 使用 OkHttp 连接池，避免冷启动延迟
- TTS 采用 **分句合成** 策略
  - 每 20 字触发一次合成
  - 与 LLM 生成并行

**[Result]** 
- 端到端 P99 从 1.8s 降至 **780ms**
- 首句响应从 600ms 降至 **280ms**
- 用户满意度 NPS 提升 **15 分**

---

## 5. 面试防身指南

### 🔥 技术坑 1：WebSocket 如何处理海量长连接？

**面试官可能问：**
- 单机瓶颈在哪？
- 集群方案怎么做？
- 连接数过多时怎么处理？

**应对思路：**

#### 单机优化
```java
// Netty 的 EpollEventLoopGroup（Linux）利用 epoll 边缘触发
EventLoopGroup bossGroup = new EpollEventLoopGroup(1);
EventLoopGroup workerGroup = new EpollEventLoopGroup();

// 单线程可处理数万连接
```

- 业务线程池隔离，IO 线程只负责读写，AI 调用丢进独立线程池
- 使用 `ChannelGroup` 管理连接
- 心跳检测 + `IdleStateHandler` 剔除死连接

#### 集群方案
- 客户端通过 Nginx upstream 负载均衡，启用 `ip_hash` 保证会话粘滞
- 跨节点消息广播使用 Redis Pub/Sub 或 RocketMQ
- 连接数监控，动态扩容（K8s HPA 基于自定义指标）

---

### 🔥 技术坑 2：RAG 检索效果不好怎么优化？

**面试官可能问：**
- 检索召回率低怎么办？
- 如何评估检索质量？
- 向量数据库怎么选型？

**应对思路：**

#### 检索优化策略
| 策略 | 说明 |
|------|------|
| 分块策略 | 按语义段落分块（512 Token），保留 10% overlap 避免截断 |
| 混合检索 | 向量检索（召回语义相关）+ BM25（召回关键词精确匹配），RRF 融合 |
| Query 改写 | 用小模型对用户 Query 进行扩写/纠错，提升召回率 |
| Rerank | 召回 Top-20 后用 Cross-Encoder（如 bge-reranker）精排取 Top-5 |

#### 评估指标
- **Hit Rate@K**：正确答案是否在 Top-K 召回结果中
- **MRR**（Mean Reciprocal Rank）：正确答案排名的倒数均值
- **RAGAS 框架**：
  - Faithfulness（是否基于上下文）
  - Answer Relevancy（答案相关性）

---

### 🔥 技术坑 3：大模型输出不稳定怎么兜底？

**面试官可能问：**
- 幻觉怎么检测和处理？
- 格式错误怎么容错？
- LLM 超时怎么降级？

**应对思路：**

#### Prompt 层
```text
System: 你是一个客服助手，只能基于给定的知识库回答问题。
        如果知识库中没有相关信息，请回复"抱歉，我无法回答这个问题"。
        
约束: 只输出 JSON 格式，不要输出任何解释性文字。

格式: {"intent": "xxx", "entities": {"phone": "xxx"}, "response": "xxx"}
```

- temperature 设为 0.1~0.2，top_p 限制
- Few-shot 示例 + 负向示例

#### 代码层
```java
// 三层校验机制
public Result process(String llmOutput) {
    // L1: JSON 格式校验
    if (!isValidJson(llmOutput)) {
        return retry(prompt); // 重试最多2次
    }
    
    // L2: Schema 校验
    if (!matchSchema(llmOutput, expectedSchema)) {
        return fallbackResponse(); // 降级响应
    }
    
    // L3: 业务逻辑校验
    if (!validateBusinessRules(llmOutput)) {
        return askForConfirmation(); // 反问用户确认
    }
    
    return success(llmOutput);
}
```

#### 监控告警
- 记录每次 LLM 原始输出，便于离线分析 bad case
- 格式错误率、幻觉率埋点监控，超阈值告警

---

## 6. 简历成品示例

### 完整版（可直接复制到简历）

```
项目名称：VoiceNexus - 企业级智能语音助手平台
项目周期：2024.03 - 至今
项目角色：核心研发 / 技术负责人

项目描述：
面向 B 端客户的全双工 AI 语音客服平台，集成 ASR/LLM/TTS 三大能力，支持实时语音打断与多轮对话。
日均处理 50 万+ 通语音会话，端到端 P99 延迟 < 800ms，降低人工成本 65%，线索转化率提升 23%。

核心职责：

1. 负责 WebSocket 实时通信层架构设计，基于 Netty 实现高并发长连接服务，单节点支撑 5000+ 并发，
   连接成功率 99.97%，通过线程池隔离和对象池复用将 Full GC 降至 0。

2. 主导 RAG 增强问答系统建设，使用 Spring AI + Milvus 构建混合检索 Pipeline，结合 Rerank 精排，
   知识库问答准确率从 72% 提升至 91.3%，幻觉率降至 1.5%。

3. 设计基于 RocketMQ 的异步解耦架构，将音频存储、线索评分等非核心操作异步化，主链路 P99 从 2.1s
   降至 780ms；使用 Redis Hash 管理多轮会话上下文，支持滑动窗口与自动过期。

4. 构建 LLM 多层容错体系：Sentinel 熔断 + 输出三层校验 + 兜底话术库，系统 SLA 从 98.5% 提升至
   99.92%，用户无响应感知率降至 0.15%。

5. 建设全链路可观测性，接入 SkyWalking 实现端到端 Tracing，通过 Streaming + 分句合成优化，
   首句响应从 600ms 降至 280ms。
```

### 精简版（适合一页简历）

```
VoiceNexus - 企业级智能语音助手平台 | 核心研发 | 2024.03 - 至今

• 基于 Netty 重构 WebSocket 通信层，单节点 5000+ 并发，连接成功率 99.97%
• 使用 Spring AI + Milvus 构建 RAG 系统，准确率 72%→91.3%，幻觉率降至 1.5%
• RocketMQ 异步解耦 + Redis 会话管理，主链路 P99: 2.1s→780ms
• 设计 LLM 三层容错机制，系统 SLA 99.92%，首句响应 < 280ms
```

---

## 附录：技术关键词速查表

| 领域 | 关键词 |
|------|--------|
| 实时通信 | WebSocket, Netty, 全双工, 长连接, 心跳探活, IdleStateHandler |
| 消息队列 | RocketMQ, 事务消息, 延迟消息, 异步解耦, 削峰 |
| 缓存 | Redis Cluster, Hash, Stream, 滑动窗口, Session Context |
| AI/LLM | Spring AI, LangChain4j, RAG, Embedding, Prompt Engineering |
| 向量数据库 | Milvus, PGVector, 混合检索, BM25, RRF, Rerank |
| 监控 | SkyWalking, Prometheus, Grafana, 全链路追踪 |
| 容错 | Sentinel, 熔断, 降级, Fallback, SLA |

---

> 文档生成时间：2026-03-11
> 
> 祝面试顺利！🚀