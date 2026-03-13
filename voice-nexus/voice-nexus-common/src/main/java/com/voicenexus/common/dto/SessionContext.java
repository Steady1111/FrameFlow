package com.voicenexus.common.dto;

import lombok.Data;
import lombok.experimental.Accessors;

import java.io.Serializable;
import java.time.LocalDateTime;
import java.util.ArrayList;
import java.util.List;

/**
 * 会话上下文
 */
@Data
@Accessors(chain = true)
public class SessionContext implements Serializable {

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
     * 会话状态
     */
    private SessionState state;

    /**
     * 对话历史（滑动窗口）
     */
    private List<ConversationMessage> conversationHistory;

    /**
     * 当前意图
     */
    private String currentIntent;

    /**
     * 槽位信息
     */
    private SlotInfo slotInfo;

    /**
     * 会话创建时间
     */
    private LocalDateTime createTime;

    /**
     * 最后活跃时间
     */
    private LocalDateTime lastActiveTime;

    /**
     * 会话元数据
     */
    private SessionMetadata metadata;

    public SessionContext() {
        this.conversationHistory = new ArrayList<>();
        this.slotInfo = new SlotInfo();
        this.state = SessionState.IDLE;
        this.createTime = LocalDateTime.now();
        this.lastActiveTime = LocalDateTime.now();
    }

    /**
     * 添加对话消息（滑动窗口）
     */
    public void addMessage(ConversationMessage message, int maxRounds) {
        this.conversationHistory.add(message);
        // 滑动窗口：保留最近 N 轮对话
        while (this.conversationHistory.size() > maxRounds * 2) {
            this.conversationHistory.remove(0);
        }
        this.lastActiveTime = LocalDateTime.now();
    }

    /**
     * 会话状态枚举
     */
    public enum SessionState {
        /**
         * 空闲
         */
        IDLE,
        /**
         * 正在监听用户语音
         */
        LISTENING,
        /**
         * 正在处理（ASR/LLM）
         */
        PROCESSING,
        /**
         * 正在播放 TTS
         */
        SPEAKING,
        /**
         * 已关闭
         */
        CLOSED
    }

    /**
     * 对话消息
     */
    @Data
    @Accessors(chain = true)
    public static class ConversationMessage implements Serializable {
        private static final long serialVersionUID = 1L;

        private String role; // user / assistant
        private String content;
        private LocalDateTime timestamp;

        public static ConversationMessage user(String content) {
            return new ConversationMessage()
                    .setRole("user")
                    .setContent(content)
                    .setTimestamp(LocalDateTime.now());
        }

        public static ConversationMessage assistant(String content) {
            return new ConversationMessage()
                    .setRole("assistant")
                    .setContent(content)
                    .setTimestamp(LocalDateTime.now());
        }
    }

    /**
     * 槽位信息
     */
    @Data
    @Accessors(chain = true)
    public static class SlotInfo implements Serializable {
        private static final long serialVersionUID = 1L;

        private String phoneNumber;
        private String userName;
        private String productName;
        private String orderNumber;
        private String intentCategory;
    }

    /**
     * 会话元数据
     */
    @Data
    @Accessors(chain = true)
    public static class SessionMetadata implements Serializable {
        private static final long serialVersionUID = 1L;

        private String deviceType;
        private String clientVersion;
        private String sourceChannel;
        private String ipAddress;
        private String userAgent;
    }
}