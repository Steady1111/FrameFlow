package com.voicenexus.controller;

import com.voicenexus.common.result.Result;
import com.voicenexus.service.VoiceService;
import com.voicenexus.websocket.manager.ChannelManager;
import com.voicenexus.websocket.manager.SessionManager;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.web.bind.annotation.*;

import java.util.HashMap;
import java.util.Map;
import java.util.UUID;

/**
 * 语音服务 REST API
 */
@Slf4j
@RestController
@RequestMapping("/voice")
@RequiredArgsConstructor
public class VoiceController {

    private final VoiceService voiceService;
    private final SessionManager sessionManager;
    private final ChannelManager channelManager;

    /**
     * 创建会话
     */
    @PostMapping("/session/create")
    public Result<Map<String, Object>> createSession(
            @RequestParam(required = false) String userId,
            @RequestParam(required = false) String tenantId) {

        String sessionId = UUID.randomUUID().toString().replace("-", "");

        Map<String, Object> data = new HashMap<>();
        data.put("sessionId", sessionId);
        data.put("wsUrl", "ws://localhost:9090/ws/voice");

        log.info("Session created via API: {}, userId: {}", sessionId, userId);

        return Result.success(data);
    }

    /**
     * 结束会话
     */
    @PostMapping("/session/{sessionId}/end")
    public Result<Void> endSession(@PathVariable String sessionId) {
        voiceService.endSession(sessionId);
        return Result.success();
    }

    /**
     * 获取会话状态
     */
    @GetMapping("/session/{sessionId}/status")
    public Result<Map<String, Object>> getSessionStatus(@PathVariable String sessionId) {
        var context = sessionManager.getSession(sessionId);
        if (context == null) {
            return Result.fail("会话不存在");
        }

        Map<String, Object> data = new HashMap<>();
        data.put("sessionId", sessionId);
        data.put("state", context.getState());
        data.put("conversationRounds", context.getConversationHistory() != null ?
                context.getConversationHistory().size() / 2 : 0);
        data.put("createTime", context.getCreateTime());
        data.put("lastActiveTime", context.getLastActiveTime());

        return Result.success(data);
    }

    /**
     * 文本对话（非 WebSocket 模式）
     */
    @PostMapping("/chat")
    public Result<Void> chat(
            @RequestParam String sessionId,
            @RequestParam String message) {

        if (!sessionManager.hasSession(sessionId)) {
            sessionManager.createSession(sessionId);
        }

        voiceService.processUserInput(sessionId, message);

        return Result.success();
    }

    /**
     * 获取系统状态
     */
    @GetMapping("/system/status")
    public Result<Map<String, Object>> getSystemStatus() {
        Map<String, Object> data = new HashMap<>();
        data.put("activeConnections", channelManager.getConnectionCount());
        data.put("localSessions", sessionManager.getLocalSessionCount());
        data.put("status", "running");

        return Result.success(data);
    }

    /**
     * 健康检查
     */
    @GetMapping("/health")
    public Result<String> health() {
        return Result.success("OK");
    }
}