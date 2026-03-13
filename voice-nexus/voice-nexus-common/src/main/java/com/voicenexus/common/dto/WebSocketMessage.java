package com.voicenexus.common.dto;

import com.voicenexus.common.constant.VoiceConstants;
import lombok.Data;
import lombok.experimental.Accessors;

import java.io.Serializable;

/**
 * WebSocket 消息体
 */
@Data
@Accessors(chain = true)
public class WebSocketMessage implements Serializable {

    private static final long serialVersionUID = 1L;

    /**
     * 消息类型
     * @see VoiceConstants#MSG_TYPE_AUDIO
     * @see VoiceConstants#MSG_TYPE_TEXT
     * @see VoiceConstants#MSG_TYPE_CONTROL
     */
    private String type;

    /**
     * 会话 ID
     */
    private String sessionId;

    /**
     * 序列号
     */
    private Long sequence;

    /**
     * 时间戳
     */
    private Long timestamp;

    /**
     * 消息数据（文本或 Base64 编码的音频）
     */
    private String data;

    /**
     * 是否为最后一帧
     */
    private Boolean isFinal;

    /**
     * 错误码（仅错误消息）
     */
    private Integer errorCode;

    /**
     * 错误信息（仅错误消息）
     */
    private String errorMsg;

    public WebSocketMessage() {
        this.timestamp = System.currentTimeMillis();
        this.isFinal = false;
    }

    // ==================== 工厂方法 ====================

    public static WebSocketMessage audio(String sessionId, String audioData, boolean isFinal) {
        return new WebSocketMessage()
                .setType(VoiceConstants.MSG_TYPE_AUDIO)
                .setSessionId(sessionId)
                .setData(audioData)
                .setIsFinal(isFinal);
    }

    public static WebSocketMessage text(String sessionId, String text) {
        return new WebSocketMessage()
                .setType(VoiceConstants.MSG_TYPE_TEXT)
                .setSessionId(sessionId)
                .setData(text);
    }

    public static WebSocketMessage asrResult(String sessionId, String text, boolean isFinal) {
        return new WebSocketMessage()
                .setType(VoiceConstants.MSG_TYPE_ASR_RESULT)
                .setSessionId(sessionId)
                .setData(text)
                .setIsFinal(isFinal);
    }

    public static WebSocketMessage llmResult(String sessionId, String text, boolean isFinal) {
        return new WebSocketMessage()
                .setType(VoiceConstants.MSG_TYPE_LLM_RESULT)
                .setSessionId(sessionId)
                .setData(text)
                .setIsFinal(isFinal);
    }

    public static WebSocketMessage ttsAudio(String sessionId, String audioData, boolean isFinal) {
        return new WebSocketMessage()
                .setType(VoiceConstants.MSG_TYPE_TTS_AUDIO)
                .setSessionId(sessionId)
                .setData(audioData)
                .setIsFinal(isFinal);
    }

    public static WebSocketMessage heartbeat(String sessionId) {
        return new WebSocketMessage()
                .setType(VoiceConstants.MSG_TYPE_HEARTBEAT)
                .setSessionId(sessionId);
    }

    public static WebSocketMessage control(String sessionId, String command) {
        return new WebSocketMessage()
                .setType(VoiceConstants.MSG_TYPE_CONTROL)
                .setSessionId(sessionId)
                .setData(command);
    }

    public static WebSocketMessage error(String sessionId, int code, String message) {
        return new WebSocketMessage()
                .setType(VoiceConstants.MSG_TYPE_ERROR)
                .setSessionId(sessionId)
                .setErrorCode(code)
                .setErrorMsg(message);
    }
}