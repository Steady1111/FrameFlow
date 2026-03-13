package com.voicenexus.ai.llm.dto;

import lombok.Data;
import lombok.experimental.Accessors;

import java.util.ArrayList;
import java.util.List;

/**
 * LLM 请求对象
 */
@Data
@Accessors(chain = true)
public class LlmRequest {

    /**
     * 会话 ID
     */
    private String sessionId;

    /**
     * 系统提示词
     */
    private String systemPrompt;

    /**
     * 用户输入
     */
    private String userInput;

    /**
     * 对话历史
     */
    private List<Message> messages;

    /**
     * RAG 检索结果（知识库上下文）
     */
    private String context;

    /**
     * 模型名称（可选，用于路由）
     */
    private String model;

    /**
     * 温度参数
     */
    private Double temperature;

    /**
     * Top-P 参数
     */
    private Double topP;

    /**
     * 最大输出 Token 数
     */
    private Integer maxTokens;

    /**
     * 是否启用流式输出
     */
    private Boolean stream;

    /**
     * 超时时间（毫秒）
     */
    private Integer timeoutMs;

    public LlmRequest() {
        this.messages = new ArrayList<>();
        this.temperature = 0.7;
        this.topP = 0.9;
        this.maxTokens = 2048;
        this.stream = true;
        this.timeoutMs = 3000;
    }

    /**
     * 添加消息
     */
    public LlmRequest addMessage(String role, String content) {
        this.messages.add(new Message(role, content));
        return this;
    }

    /**
     * 添加用户消息
     */
    public LlmRequest addUserMessage(String content) {
        return addMessage("user", content);
    }

    /**
     * 添加助手消息
     */
    public LlmRequest addAssistantMessage(String content) {
        return addMessage("assistant", content);
    }

    /**
     * 消息对象
     */
    @Data
    @Accessors(chain = true)
    public static class Message {
        private String role;
        private String content;

        public Message() {}

        public Message(String role, String content) {
            this.role = role;
            this.content = content;
        }
    }
}