package com.voicenexus.message.dto;

import lombok.Data;
import lombok.experimental.Accessors;

import java.io.Serializable;
import java.time.LocalDateTime;
import java.util.List;

/**
 * 对话记录消息
 */
@Data
@Accessors(chain = true)
public class ConversationRecordMessage implements Serializable {

    private static final long serialVersionUID = 1L;

    /**
     * 会话 ID
     */
    private String sessionId;

    /**
     * 用户 ID
     */
    private String userId;

    /**
     * 租户 ID
     */
    private String tenantId;

    /**
     * 对话记录
     */
    private List<Message> messages;

    /**
     * 会话开始时间
     */
    private LocalDateTime startTime;

    /**
     * 会话结束时间
     */
    private LocalDateTime endTime;

    /**
     * 总轮次
     */
    private Integer totalRounds;

    /**
     * 平均响应时间（毫秒）
     */
    private Long avgResponseTime;

    /**
     * 来源渠道
     */
    private String sourceChannel;

    /**
     * 设备类型
     */
    private String deviceType;

    /**
     * 消息记录
     */
    @Data
    @Accessors(chain = true)
    public static class Message implements Serializable {
        private static final long serialVersionUID = 1L;

        private String role;
        private String content;
        private LocalDateTime timestamp;
        private Long latencyMs;
        private String model;
        private Boolean fromFallback;
    }
}