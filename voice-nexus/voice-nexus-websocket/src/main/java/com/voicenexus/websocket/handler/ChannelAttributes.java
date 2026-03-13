package com.voicenexus.websocket.handler;

import io.netty.util.AttributeKey;

/**
 * Channel 属性 Key 定义
 */
public final class ChannelAttributes {

    private ChannelAttributes() {}

    /**
     * 会话 ID
     */
    public static final AttributeKey<String> SESSION_ID = AttributeKey.valueOf("sessionId");

    /**
     * 用户 ID
     */
    public static final AttributeKey<String> USER_ID = AttributeKey.valueOf("userId");

    /**
     * 租户 ID
     */
    public static final AttributeKey<String> TENANT_ID = AttributeKey.valueOf("tenantId");

    /**
     * 空闲计数
     */
    public static final AttributeKey<Integer> IDLE_COUNT = AttributeKey.valueOf("idleCount");

    /**
     * 连接时间戳
     */
    public static final AttributeKey<Long> CONNECT_TIME = AttributeKey.valueOf("connectTime");

    /**
     * 最后活跃时间
     */
    public static final AttributeKey<Long> LAST_ACTIVE_TIME = AttributeKey.valueOf("lastActiveTime");

    /**
     * 当前状态（IDLE, LISTENING, PROCESSING, SPEAKING）
     */
    public static final AttributeKey<String> CURRENT_STATE = AttributeKey.valueOf("currentState");

    /**
     * 是否已认证
     */
    public static final AttributeKey<Boolean> AUTHENTICATED = AttributeKey.valueOf("authenticated");
}