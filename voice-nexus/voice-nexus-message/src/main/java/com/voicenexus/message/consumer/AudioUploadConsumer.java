package com.voicenexus.message.consumer;

import com.voicenexus.common.constant.VoiceConstants;
import com.voicenexus.common.util.JsonUtils;
import com.voicenexus.message.dto.AudioUploadMessage;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.apache.rocketmq.spring.annotation.RocketMQMessageListener;
import org.apache.rocketmq.spring.core.RocketMQListener;
import org.springframework.stereotype.Component;

/**
 * 音频上传消费者
 * 处理音频文件的存储和审计
 */
@Slf4j
@Component
@RequiredArgsConstructor
@RocketMQMessageListener(
        topic = VoiceConstants.TOPIC_AUDIO_UPLOAD,
        consumerGroup = "voice-nexus-audio-upload-consumer"
)
public class AudioUploadConsumer implements RocketMQListener<String> {

    @Override
    public void onMessage(String message) {
        try {
            AudioUploadMessage uploadMessage = JsonUtils.fromJson(message, AudioUploadMessage.class);
            if (uploadMessage == null) {
                log.warn("Invalid audio upload message: {}", message);
                return;
            }

            log.info("Processing audio upload for session: {}, ossKey: {}",
                    uploadMessage.getSessionId(), uploadMessage.getOssKey());

            // 1. 保存音频元数据到数据库
            saveAudioMetadata(uploadMessage);

            // 2. 如果需要审计，触发审计流程
            if (Boolean.TRUE.equals(uploadMessage.getNeedAudit())) {
                triggerAudit(uploadMessage);
            }

            log.info("Audio upload processed, session: {}", uploadMessage.getSessionId());

        } catch (Exception e) {
            log.error("Process audio upload message failed: {}", message, e);
        }
    }

    /**
     * 保存音频元数据
     */
    private void saveAudioMetadata(AudioUploadMessage message) {
        // TODO: 保存到数据库
        log.debug("Audio metadata saved, session: {}, ossKey: {}, duration: {}s, size: {} bytes",
                message.getSessionId(), message.getOssKey(),
                message.getDuration(), message.getFileSize());
    }

    /**
     * 触发审计流程
     */
    private void triggerAudit(AudioUploadMessage message) {
        // TODO: 调用审计服务进行内容审核
        log.debug("Audit triggered for session: {}", message.getSessionId());
    }
}
