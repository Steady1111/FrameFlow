package com.voicenexus.common.result;

import lombok.AllArgsConstructor;
import lombok.Getter;

/**
 * 响应状态码枚举
 */
@Getter
@AllArgsConstructor
public enum ResultCode {

    // 成功
    SUCCESS(200, "操作成功"),

    // 客户端错误 4xx
    BAD_REQUEST(400, "请求参数错误"),
    UNAUTHORIZED(401, "未授权"),
    FORBIDDEN(403, "禁止访问"),
    NOT_FOUND(404, "资源不存在"),
    METHOD_NOT_ALLOWED(405, "请求方法不允许"),
    REQUEST_TIMEOUT(408, "请求超时"),
    TOO_MANY_REQUESTS(429, "请求过于频繁"),

    // 服务端错误 5xx
    FAIL(500, "系统内部错误"),
    SERVICE_UNAVAILABLE(503, "服务暂不可用"),

    // 业务错误 1xxx
    PARAM_ERROR(1001, "参数校验失败"),
    DATA_NOT_FOUND(1002, "数据不存在"),
    DATA_ALREADY_EXISTS(1003, "数据已存在"),
    OPERATION_FAILED(1004, "操作失败"),

    // WebSocket 相关 2xxx
    WS_CONNECTION_FAILED(2001, "WebSocket 连接失败"),
    WS_SESSION_NOT_FOUND(2002, "会话不存在"),
    WS_SESSION_EXPIRED(2003, "会话已过期"),
    WS_MESSAGE_SEND_FAILED(2004, "消息发送失败"),

    // AI 服务相关 3xxx
    AI_SERVICE_ERROR(3001, "AI 服务异常"),
    AI_SERVICE_TIMEOUT(3002, "AI 服务超时"),
    AI_SERVICE_RATE_LIMITED(3003, "AI 服务限流"),
    ASR_RECOGNITION_FAILED(3101, "语音识别失败"),
    LLM_GENERATION_FAILED(3201, "大模型生成失败"),
    LLM_OUTPUT_INVALID(3202, "大模型输出格式错误"),
    TTS_SYNTHESIS_FAILED(3301, "语音合成失败"),
    RAG_RETRIEVAL_FAILED(3401, "知识库检索失败"),

    // 文件存储相关 4xxx
    FILE_UPLOAD_FAILED(4001, "文件上传失败"),
    FILE_DOWNLOAD_FAILED(4002, "文件下载失败"),
    FILE_NOT_FOUND(4003, "文件不存在"),
    FILE_SIZE_EXCEEDED(4004, "文件大小超限"),

    // 消息队列相关 5xxx
    MQ_SEND_FAILED(5001, "消息发送失败"),
    MQ_CONSUME_FAILED(5002, "消息消费失败");

    private final int code;
    private final String message;
}