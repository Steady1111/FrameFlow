package com.voicenexus.ai.llm.dto;

import lombok.Data;
import lombok.experimental.Accessors;

/**
 * LLM 响应对象
 */
@Data
@Accessors(chain = true)
public class LlmResponse {

    /**
     * 会话 ID
     */
    private String sessionId;

    /**
     * 响应内容
     */
    private String content;

    /**
     * 是否成功
     */
    private Boolean success;

    /**
     * 错误码
     */
    private Integer errorCode;

    /**
     * 错误信息
     */
    private String errorMessage;

    /**
     * 使用的模型
     */
    private String model;

    /**
     * 输入 Token 数
     */
    private Integer promptTokens;

    /**
     * 输出 Token 数
     */
    private Integer completionTokens;

    /**
     * 总 Token 数
     */
    private Integer totalTokens;

    /**
     * 耗时（毫秒）
     */
    private Long latencyMs;

    /**
     * 是否来自降级/兜底
     */
    private Boolean fromFallback;

    public LlmResponse() {
        this.success = false;
        this.fromFallback = false;
    }

    /**
     * 成功响应
     */
    public static LlmResponse success(String content) {
        return new LlmResponse()
                .setSuccess(true)
                .setContent(content);
    }

    /**
     * 失败响应
     */
    public static LlmResponse fail(int errorCode, String errorMessage) {
        return new LlmResponse()
                .setSuccess(false)
                .setErrorCode(errorCode)
                .setErrorMessage(errorMessage);
    }

    /**
     * 兜底响应
     */
    public static LlmResponse fallback(String content) {
        return new LlmResponse()
                .setSuccess(true)
                .setContent(content)
                .setFromFallback(true);
    }
}