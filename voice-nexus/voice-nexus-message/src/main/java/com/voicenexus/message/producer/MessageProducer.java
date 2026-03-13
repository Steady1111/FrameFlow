package com.voicenexus.message.producer;

import com.voicenexus.common.constant.VoiceConstants;
import com.voicenexus.common.util.JsonUtils;
import com.voicenexus.message.dto.AudioUploadMessage;
import com.voicenexus.message.dto.ConversationRecordMessage;
import com.voicenexus.message.dto.LeadScoringMessage;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.apache.rocketmq.client.producer.SendCallback;
import org.apache.rocketmq.client.producer.SendResult;
import org.apache.rocketmq.spring.core.RocketMQTemplate;
import org.springframework.messaging.support.MessageBuilder;
import org.springframework.stereotype.Component;

/**
 * 消息生产者
 * 负责发送各类异步消息
 */
@Slf4j
@Component
@RequiredArgsConstructor
public class MessageProducer {

    private final RocketMQTemplate rocketMQTemplate;

    /**
     * 发送音频上传消息（延迟消息）
     * 延迟等级：1-18，对应 1s 5s 10s 30s 1m 2m 3m 4m 5m 6m 7m 8m 9m 10m 20m 30m 1h 2h
     */
    public void sendAudioUploadMessage(AudioUploadMessage message) {
        sendDelayMessage(VoiceConstants.TOPIC_AUDIO_UPLOAD, message, 3); // Level 3 = 10s
    }

    /**
     * 发送线索评分消息（事务消息）
     */
    public void sendLeadScoringMessage(LeadScoringMessage message) {
        sendAsyncMessage(VoiceConstants.TOPIC_LEAD_SCORING, message);
    }

    /**
     * 发送对话记录消息
     */
    public void sendConversationRecordMessage(ConversationRecordMessage message) {
        sendAsyncMessage(VoiceConstants.TOPIC_CONVERSATION_RECORD, message);
    }

    /**
     * 发送审计日志消息
     */
    public void sendAuditLogMessage(Object message) {
        sendAsyncMessage(VoiceConstants.TOPIC_AUDIT_LOG, message);
    }

    /**
     * 同步发送消息
     */
    public void sendSyncMessage(String topic, Object payload) {
        try {
            String jsonPayload = JsonUtils.toJson(payload);
            SendResult result = rocketMQTemplate.syncSend(topic, 
                    MessageBuilder.withPayload(jsonPayload).build());
            log.info("Sync message sent, topic: {}, msgId: {}", topic, result.getMsgId());
        } catch (Exception e) {
            log.error("Send sync message failed, topic: {}", topic, e);
            throw new RuntimeException("Send message failed", e);
        }
    }

    /**
     * 异步发送消息
     */
    public void sendAsyncMessage(String topic, Object payload) {
        try {
            String jsonPayload = JsonUtils.toJson(payload);
            rocketMQTemplate.asyncSend(topic, MessageBuilder.withPayload(jsonPayload).build(),
                    new SendCallback() {
                        @Override
                        public void onSuccess(SendResult result) {
                            log.debug("Async message sent, topic: {}, msgId: {}", topic, result.getMsgId());
                        }

                        @Override
                        public void onException(Throwable e) {
                            log.error("Send async message failed, topic: {}", topic, e);
                        }
                    });
        } catch (Exception e) {
            log.error("Send async message failed, topic: {}", topic, e);
        }
    }

    /**
     * 发送延迟消息
     */
    public void sendDelayMessage(String topic, Object payload, int delayLevel) {
        try {
            String jsonPayload = JsonUtils.toJson(payload);
            rocketMQTemplate.syncSend(topic, 
                    MessageBuilder.withPayload(jsonPayload).build(),
                    3000, // timeout
                    delayLevel);
            log.debug("Delay message sent, topic: {}, delayLevel: {}", topic, delayLevel);
        } catch (Exception e) {
            log.error("Send delay message failed, topic: {}", topic, e);
        }
    }

    /**
     * 发送顺序消息
     */
    public void sendOrderlyMessage(String topic, Object payload, String hashKey) {
        try {
            String jsonPayload = JsonUtils.toJson(payload);
            SendResult result = rocketMQTemplate.syncSendOrderly(topic,
                    MessageBuilder.withPayload(jsonPayload).build(),
                    hashKey);
            log.debug("Orderly message sent, topic: {}, hashKey: {}, msgId: {}",
                    topic, hashKey, result.getMsgId());
        } catch (Exception e) {
            log.error("Send orderly message failed, topic: {}", topic, e);
        }
    }
}