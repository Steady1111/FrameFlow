package com.voicenexus.message.dto;

import lombok.Data;
import lombok.experimental.Accessors;

import java.io.Serializable;
import java.time.LocalDateTime;
import java.util.List;

/**
 * 线索评分消息
 */
@Data
@Accessors(chain = true)
public class LeadScoringMessage implements Serializable {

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
     * 对话内容摘要
     */
    private String conversationSummary;

    /**
     * 对话轮次
     */
    private Integer conversationRounds;

    /**
     * 识别到的意图
     */
    private String intent;

    /**
     * 抽取的实体信息
     */
    private ExtractedEntities entities;

    /**
     * 用户主动行为
     */
    private List<String> userActions;

    /**
     * 会话开始时间
     */
    private LocalDateTime sessionStartTime;

    /**
     * 会话结束时间
     */
    private LocalDateTime sessionEndTime;

    /**
     * 来源渠道
     */
    private String sourceChannel;

    /**
     * 抽取的实体
     */
    @Data
    @Accessors(chain = true)
    public static class ExtractedEntities implements Serializable {
        private static final long serialVersionUID = 1L;

        private String phoneNumber;
        private String userName;
        private String productInterest;
        private String budget;
        private String region;
    }
}