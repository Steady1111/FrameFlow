package com.voicenexus.common.constant;

/**
 * 语音相关常量
 */
public final class VoiceConstants {

    private VoiceConstants() {}

    // ==================== 会话相关 ====================
    
    /**
     * 会话 ID 前缀
     */
    public static final String SESSION_ID_PREFIX = "voice:session:";

    /**
     * 会话上下文 Key 前缀
     */
    public static final String SESSION_CONTEXT_PREFIX = "voice:context:";

    /**
     * 会话默认超时时间（秒）
     */
    public static final int SESSION_TIMEOUT_SECONDS = 1800;

    /**
     * 最大对话轮次（滑动窗口）
     */
    public static final int MAX_CONVERSATION_ROUNDS = 10;

    // ==================== 音频相关 ====================

    /**
     * 音频采样率
     */
    public static final int AUDIO_SAMPLE_RATE = 16000;

    /**
     * 音频位深度
     */
    public static final int AUDIO_BIT_DEPTH = 16;

    /**
     * 音频通道数
     */
    public static final int AUDIO_CHANNELS = 1;

    /**
     * 音频帧时长（毫秒）
     */
    public static final int AUDIO_FRAME_DURATION_MS = 100;

    /**
     * 音频帧大小（字节）
     */
    public static final int AUDIO_FRAME_SIZE = AUDIO_SAMPLE_RATE * AUDIO_BIT_DEPTH / 8 * AUDIO_CHANNELS * AUDIO_FRAME_DURATION_MS / 1000;

    // ==================== WebSocket 相关 ====================

    /**
     * WebSocket 心跳间隔（秒）
     */
    public static final int WS_HEARTBEAT_INTERVAL = 15;

    /**
     * WebSocket 心跳超时（秒）
     */
    public static final int WS_HEARTBEAT_TIMEOUT = 45;

    /**
     * WebSocket 最大空闲时间（秒）
     */
    public static final int WS_MAX_IDLE_SECONDS = 60;

    // ==================== AI 服务相关 ====================

    /**
     * LLM 调用超时时间（毫秒）
     */
    public static final int LLM_TIMEOUT_MS = 3000;

    /**
     * LLM 最大重试次数
     */
    public static final int LLM_MAX_RETRIES = 2;

    /**
     * TTS 分句合成字符数阈值
     */
    public static final int TTS_CHUNK_SIZE = 20;

    /**
     * RAG 检索 Top-K
     */
    public static final int RAG_TOP_K = 5;

    /**
     * RAG 相似度阈值
     */
    public static final float RAG_SIMILARITY_THRESHOLD = 0.7f;

    // ==================== 消息类型 ====================

    public static final String MSG_TYPE_AUDIO = "audio";
    public static final String MSG_TYPE_TEXT = "text";
    public static final String MSG_TYPE_CONTROL = "control";
    public static final String MSG_TYPE_HEARTBEAT = "heartbeat";
    public static final String MSG_TYPE_ASR_RESULT = "asr_result";
    public static final String MSG_TYPE_LLM_RESULT = "llm_result";
    public static final String MSG_TYPE_TTS_AUDIO = "tts_audio";
    public static final String MSG_TYPE_ERROR = "error";

    // ==================== MQ Topic ====================

    public static final String TOPIC_AUDIO_UPLOAD = "AUDIO_UPLOAD_TOPIC";
    public static final String TOPIC_LEAD_SCORING = "LEAD_SCORING_TOPIC";
    public static final String TOPIC_AUDIT_LOG = "AUDIT_LOG_TOPIC";
    public static final String TOPIC_CONVERSATION_RECORD = "CONVERSATION_RECORD_TOPIC";
}