package com.voicenexus.message.consumer;

import com.voicenexus.common.constant.VoiceConstants;
import com.voicenexus.common.util.JsonUtils;
import com.voicenexus.message.dto.LeadScoringMessage;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.apache.rocketmq.spring.annotation.RocketMQMessageListener;
import org.apache.rocketmq.spring.core.RocketMQListener;
import org.springframework.stereotype.Component;

/**
 * 线索评分消费者
 * 根据对话内容进行线索打分
 */
@Slf4j
@Component
@RequiredArgsConstructor
@RocketMQMessageListener(
        topic = VoiceConstants.TOPIC_LEAD_SCORING,
        consumerGroup = "voice-nexus-lead-scoring-consumer"
)
public class LeadScoringConsumer implements RocketMQListener<String> {

    @Override
    public void onMessage(String message) {
        try {
            LeadScoringMessage scoringMessage = JsonUtils.fromJson(message, LeadScoringMessage.class);
            if (scoringMessage == null) {
                log.warn("Invalid lead scoring message: {}", message);
                return;
            }

            log.info("Processing lead scoring for session: {}", scoringMessage.getSessionId());

            // 计算线索分数
            int score = calculateLeadScore(scoringMessage);

            // 保存评分结果
            saveLeadScore(scoringMessage.getSessionId(), score);

            // 如果是高优线索，触发回调
            if (score >= 70) {
                notifyHighPriorityLead(scoringMessage, score);
            }

            log.info("Lead scoring completed, session: {}, score: {}", 
                    scoringMessage.getSessionId(), score);

        } catch (Exception e) {
            log.error("Process lead scoring message failed: {}", message, e);
        }
    }

    /**
     * 计算线索分数
     * 基于四个维度：联系方式完整性、购买意向、对话深度、用户主动行为
     */
    private int calculateLeadScore(LeadScoringMessage message) {
        int score = 0;

        // 1. 联系方式完整性（基础分 30 分）
        if (message.getEntities() != null) {
            if (message.getEntities().getPhoneNumber() != null) {
                score += 20;
            }
            if (message.getEntities().getUserName() != null) {
                score += 10;
            }
        }

        // 2. 购买意向（最高 30 分）
        String intent = message.getIntent();
        if (intent != null) {
            score += switch (intent) {
                case "purchase", "buy" -> 30;
                case "consult", "inquiry" -> 20;
                case "price" -> 25;
                default -> 5;
            };
        }

        // 3. 对话深度（最高 20 分）
        Integer rounds = message.getConversationRounds();
        if (rounds != null) {
            if (rounds >= 5) {
                score += 20;
            } else if (rounds >= 3) {
                score += 15;
            } else if (rounds >= 1) {
                score += 10;
            }
        }

        // 4. 用户主动行为（最高 20 分）
        if (message.getUserActions() != null && !message.getUserActions().isEmpty()) {
            for (String action : message.getUserActions()) {
                score += switch (action) {
                    case "request_callback" -> 10;
                    case "leave_contact" -> 8;
                    case "ask_price" -> 5;
                    case "ask_detail" -> 3;
                    default -> 1;
                };
            }
            // 上限 20 分
            score = Math.min(score, 100);
        }

        return Math.min(score, 100);
    }

    /**
     * 保存线索评分
     */
    private void saveLeadScore(String sessionId, int score) {
        // TODO: 保存到数据库
        log.debug("Lead score saved, session: {}, score: {}", sessionId, score);
    }

    /**
     * 通知高优线索
     */
    private void notifyHighPriorityLead(LeadScoringMessage message, int score) {
        // TODO: 推送到 CRM 系统或通知销售
        log.info("High priority lead detected, session: {}, score: {}, phone: {}",
                message.getSessionId(), score,
                message.getEntities() != null ? message.getEntities().getPhoneNumber() : "N/A");
    }
}