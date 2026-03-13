package com.voicenexus.websocket.manager;

import com.voicenexus.common.constant.VoiceConstants;
import com.voicenexus.common.dto.SessionContext;
import com.voicenexus.common.util.JsonUtils;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.redisson.api.RBucket;
import org.redisson.api.RedissonClient;
import org.springframework.stereotype.Component;

import java.time.Duration;
import java.time.LocalDateTime;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.ConcurrentMap;

/**
 * 会话管理器
 * 使用 Redis 存储会话上下文，支持分布式部署
 */
@Slf4j
@Component
@RequiredArgsConstructor
public class SessionManager {

    private final RedissonClient redissonClient;

    /**
     * 本地缓存（减少 Redis 访问）
     */
    private final ConcurrentMap<String, SessionContext> localCache = new ConcurrentHashMap<>();

    /**
     * 中断标记
     */
    private final ConcurrentMap<String, Boolean> interruptFlags = new ConcurrentHashMap<>();

    /**
     * 创建会话
     */
    public SessionContext createSession(String sessionId) {
        SessionContext context = new SessionContext()
                .setSessionId(sessionId)
                .setState(SessionContext.SessionState.IDLE)
                .setCreateTime(LocalDateTime.now())
                .setLastActiveTime(LocalDateTime.now());

        // 存储到 Redis
        saveToRedis(sessionId, context);
        // 存储到本地缓存
        localCache.put(sessionId, context);

        log.info("Session created: {}", sessionId);
        return context;
    }

    /**
     * 获取会话上下文
     */
    public SessionContext getSession(String sessionId) {
        // 优先从本地缓存获取
        SessionContext context = localCache.get(sessionId);
        if (context != null) {
            return context;
        }

        // 从 Redis 获取
        context = loadFromRedis(sessionId);
        if (context != null) {
            localCache.put(sessionId, context);
        }

        return context;
    }

    /**
     * 更新会话上下文
     */
    public void updateSession(SessionContext context) {
        String sessionId = context.getSessionId();
        context.setLastActiveTime(LocalDateTime.now());

        // 更新本地缓存
        localCache.put(sessionId, context);
        // 异步更新 Redis（避免频繁写入）
        saveToRedis(sessionId, context);
    }

    /**
     * 添加对话消息
     */
    public void addConversationMessage(String sessionId, SessionContext.ConversationMessage message) {
        SessionContext context = getSession(sessionId);
        if (context != null) {
            context.addMessage(message, VoiceConstants.MAX_CONVERSATION_ROUNDS);
            updateSession(context);
            log.debug("Added message to session {}: {}", sessionId, message.getRole());
        }
    }

    /**
     * 更新会话状态
     */
    public void updateSessionState(String sessionId, SessionContext.SessionState state) {
        SessionContext context = getSession(sessionId);
        if (context != null) {
            context.setState(state);
            updateSession(context);
            log.debug("Session {} state changed to: {}", sessionId, state);
        }
    }

    /**
     * 关闭会话
     */
    public void closeSession(String sessionId) {
        // 更新状态
        SessionContext context = getSession(sessionId);
        if (context != null) {
            context.setState(SessionContext.SessionState.CLOSED);
            saveToRedis(sessionId, context);
        }

        // 清除本地缓存
        localCache.remove(sessionId);
        interruptFlags.remove(sessionId);

        log.info("Session closed: {}", sessionId);
    }

    /**
     * 设置打断标记
     */
    public void interruptSession(String sessionId) {
        interruptFlags.put(sessionId, true);
        updateSessionState(sessionId, SessionContext.SessionState.IDLE);
        log.info("Session interrupted: {}", sessionId);
    }

    /**
     * 检查是否被打断
     */
    public boolean isInterrupted(String sessionId) {
        return interruptFlags.getOrDefault(sessionId, false);
    }

    /**
     * 清除打断标记
     */
    public void clearInterrupt(String sessionId) {
        interruptFlags.remove(sessionId);
    }

    /**
     * 检查会话是否存在
     */
    public boolean hasSession(String sessionId) {
        return localCache.containsKey(sessionId) || loadFromRedis(sessionId) != null;
    }

    /**
     * 保存到 Redis
     */
    private void saveToRedis(String sessionId, SessionContext context) {
        try {
            String key = VoiceConstants.SESSION_CONTEXT_PREFIX + sessionId;
            RBucket<String> bucket = redissonClient.getBucket(key);
            bucket.set(JsonUtils.toJson(context), Duration.ofSeconds(VoiceConstants.SESSION_TIMEOUT_SECONDS));
        } catch (Exception e) {
            log.error("Save session to Redis failed, sessionId: {}", sessionId, e);
        }
    }

    /**
     * 从 Redis 加载
     */
    private SessionContext loadFromRedis(String sessionId) {
        try {
            String key = VoiceConstants.SESSION_CONTEXT_PREFIX + sessionId;
            RBucket<String> bucket = redissonClient.getBucket(key);
            String json = bucket.get();
            if (json != null) {
                return JsonUtils.fromJson(json, SessionContext.class);
            }
        } catch (Exception e) {
            log.error("Load session from Redis failed, sessionId: {}", sessionId, e);
        }
        return null;
    }

    /**
     * 获取活跃会话数（本地）
     */
    public int getLocalSessionCount() {
        return localCache.size();
    }
}