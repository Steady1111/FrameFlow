package com.voicenexus.websocket.handler;

import com.voicenexus.common.constant.VoiceConstants;
import com.voicenexus.common.dto.WebSocketMessage;
import com.voicenexus.common.util.JsonUtils;
import com.voicenexus.websocket.manager.ChannelManager;
import com.voicenexus.websocket.manager.SessionManager;
import io.netty.channel.ChannelHandler.Sharable;
import io.netty.channel.ChannelHandlerContext;
import io.netty.channel.SimpleChannelInboundHandler;
import io.netty.handler.codec.http.websocketx.BinaryWebSocketFrame;
import io.netty.handler.codec.http.websocketx.TextWebSocketFrame;
import io.netty.handler.codec.http.websocketx.WebSocketFrame;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.stereotype.Component;

import java.util.Base64;
import java.util.concurrent.ExecutorService;

/**
 * WebSocket 帧处理器
 * 处理文本帧和二进制帧（音频数据）
 */
@Slf4j
@Sharable
@Component
@RequiredArgsConstructor
public class WebSocketFrameHandler extends SimpleChannelInboundHandler<WebSocketFrame> {

    private final ChannelManager channelManager;
    private final SessionManager sessionManager;
    private final ExecutorService aiInvokeExecutor;

    @Override
    public void channelActive(ChannelHandlerContext ctx) throws Exception {
        // 连接建立
        ctx.channel().attr(ChannelAttributes.CONNECT_TIME).set(System.currentTimeMillis());
        ctx.channel().attr(ChannelAttributes.LAST_ACTIVE_TIME).set(System.currentTimeMillis());
        ctx.channel().attr(ChannelAttributes.IDLE_COUNT).set(0);
        ctx.channel().attr(ChannelAttributes.CURRENT_STATE).set("IDLE");
        
        log.info("Channel connected: {}, remote: {}", 
                ctx.channel().id(), ctx.channel().remoteAddress());
        super.channelActive(ctx);
    }

    @Override
    public void channelInactive(ChannelHandlerContext ctx) throws Exception {
        // 连接断开
        String sessionId = ctx.channel().attr(ChannelAttributes.SESSION_ID).get();
        if (sessionId != null) {
            channelManager.removeChannel(sessionId);
            sessionManager.closeSession(sessionId);
            log.info("Channel disconnected: {}, session: {}", ctx.channel().id(), sessionId);
        } else {
            log.info("Channel disconnected: {}", ctx.channel().id());
        }
        super.channelInactive(ctx);
    }

    @Override
    protected void channelRead0(ChannelHandlerContext ctx, WebSocketFrame frame) throws Exception {
        // 重置空闲计数和最后活跃时间
        ctx.channel().attr(ChannelAttributes.IDLE_COUNT).set(0);
        ctx.channel().attr(ChannelAttributes.LAST_ACTIVE_TIME).set(System.currentTimeMillis());

        if (frame instanceof TextWebSocketFrame textFrame) {
            // 处理文本消息（JSON）
            handleTextMessage(ctx, textFrame.text());
        } else if (frame instanceof BinaryWebSocketFrame binaryFrame) {
            // 处理二进制消息（音频数据）
            handleBinaryMessage(ctx, binaryFrame);
        } else {
            log.warn("Unsupported frame type: {}", frame.getClass().getName());
        }
    }

    /**
     * 处理文本消息
     */
    private void handleTextMessage(ChannelHandlerContext ctx, String text) {
        try {
            WebSocketMessage message = JsonUtils.fromJson(text, WebSocketMessage.class);
            if (message == null) {
                log.warn("Invalid message format: {}", text);
                sendError(ctx, null, 400, "Invalid message format");
                return;
            }

            String type = message.getType();
            String sessionId = message.getSessionId();

            switch (type) {
                case VoiceConstants.MSG_TYPE_HEARTBEAT -> handleHeartbeat(ctx, sessionId);
                case VoiceConstants.MSG_TYPE_CONTROL -> handleControl(ctx, message);
                case VoiceConstants.MSG_TYPE_TEXT -> handleTextInput(ctx, message);
                case VoiceConstants.MSG_TYPE_AUDIO -> handleAudioData(ctx, message);
                default -> log.warn("Unknown message type: {}", type);
            }
        } catch (Exception e) {
            log.error("Handle text message error: {}", e.getMessage(), e);
            sendError(ctx, null, 500, "Internal server error");
        }
    }

    /**
     * 处理二进制消息（音频流）
     */
    private void handleBinaryMessage(ChannelHandlerContext ctx, BinaryWebSocketFrame frame) {
        String sessionId = ctx.channel().attr(ChannelAttributes.SESSION_ID).get();
        if (sessionId == null) {
            log.warn("Session not initialized, ignoring binary data");
            return;
        }

        // 更新状态为监听中
        ctx.channel().attr(ChannelAttributes.CURRENT_STATE).set("LISTENING");

        // 读取音频数据
        byte[] audioData = new byte[frame.content().readableBytes()];
        frame.content().readBytes(audioData);

        // 异步处理音频数据（避免阻塞 IO 线程）
        aiInvokeExecutor.submit(() -> {
            try {
                processAudioData(sessionId, audioData);
            } catch (Exception e) {
                log.error("Process audio data error: {}", e.getMessage(), e);
            }
        });
    }

    /**
     * 处理心跳消息
     */
    private void handleHeartbeat(ChannelHandlerContext ctx, String sessionId) {
        // 回复心跳
        WebSocketMessage pong = WebSocketMessage.heartbeat(sessionId);
        ctx.writeAndFlush(new TextWebSocketFrame(JsonUtils.toJson(pong)));
        log.debug("Heartbeat received and replied for session: {}", sessionId);
    }

    /**
     * 处理控制消息
     */
    private void handleControl(ChannelHandlerContext ctx, WebSocketMessage message) {
        String command = message.getData();
        String sessionId = message.getSessionId();

        switch (command) {
            case "start" -> startSession(ctx, message);
            case "stop" -> stopSession(ctx, sessionId);
            case "interrupt" -> interruptSpeaking(ctx, sessionId);
            default -> log.warn("Unknown control command: {}", command);
        }
    }

    /**
     * 开始会话
     */
    private void startSession(ChannelHandlerContext ctx, WebSocketMessage message) {
        String sessionId = message.getSessionId();
        
        // 绑定 Session 到 Channel
        ctx.channel().attr(ChannelAttributes.SESSION_ID).set(sessionId);
        channelManager.addChannel(sessionId, ctx.channel());
        
        // 初始化会话上下文
        sessionManager.createSession(sessionId);
        
        log.info("Session started: {}", sessionId);
        
        // 发送确认消息
        WebSocketMessage ack = WebSocketMessage.control(sessionId, "started");
        ctx.writeAndFlush(new TextWebSocketFrame(JsonUtils.toJson(ack)));
    }

    /**
     * 停止会话
     */
    private void stopSession(ChannelHandlerContext ctx, String sessionId) {
        channelManager.removeChannel(sessionId);
        sessionManager.closeSession(sessionId);
        ctx.channel().attr(ChannelAttributes.CURRENT_STATE).set("CLOSED");
        
        log.info("Session stopped: {}", sessionId);
        
        // 发送确认消息
        WebSocketMessage ack = WebSocketMessage.control(sessionId, "stopped");
        ctx.writeAndFlush(new TextWebSocketFrame(JsonUtils.toJson(ack)));
    }

    /**
     * 打断当前播放
     */
    private void interruptSpeaking(ChannelHandlerContext ctx, String sessionId) {
        String currentState = ctx.channel().attr(ChannelAttributes.CURRENT_STATE).get();
        if ("SPEAKING".equals(currentState)) {
            // 中断 TTS 播放
            sessionManager.interruptSession(sessionId);
            ctx.channel().attr(ChannelAttributes.CURRENT_STATE).set("LISTENING");
            
            log.info("Session interrupted: {}", sessionId);
            
            // 发送确认消息
            WebSocketMessage ack = WebSocketMessage.control(sessionId, "interrupted");
            ctx.writeAndFlush(new TextWebSocketFrame(JsonUtils.toJson(ack)));
        }
    }

    /**
     * 处理文本输入
     */
    private void handleTextInput(ChannelHandlerContext ctx, WebSocketMessage message) {
        String sessionId = message.getSessionId();
        String text = message.getData();
        
        // 异步处理文本（调用 LLM）
        aiInvokeExecutor.submit(() -> {
            try {
                processTextInput(sessionId, text);
            } catch (Exception e) {
                log.error("Process text input error: {}", e.getMessage(), e);
            }
        });
    }

    /**
     * 处理 Base64 编码的音频数据
     */
    private void handleAudioData(ChannelHandlerContext ctx, WebSocketMessage message) {
        String sessionId = message.getSessionId();
        String audioBase64 = message.getData();
        
        try {
            byte[] audioData = Base64.getDecoder().decode(audioBase64);
            aiInvokeExecutor.submit(() -> {
                try {
                    processAudioData(sessionId, audioData);
                } catch (Exception e) {
                    log.error("Process audio data error: {}", e.getMessage(), e);
                }
            });
        } catch (IllegalArgumentException e) {
            log.error("Invalid base64 audio data: {}", e.getMessage());
            sendError(ctx, sessionId, 400, "Invalid audio data format");
        }
    }

    /**
     * 处理音频数据（调用 ASR -> LLM -> TTS）
     */
    private void processAudioData(String sessionId, byte[] audioData) {
        // TODO: 实现完整的语音处理链路
        // 1. 将音频帧写入 RingBuffer
        // 2. 调用 ASR 进行语音识别
        // 3. 检测句尾后触发 LLM 调用
        // 4. LLM 流式返回后触发 TTS
        // 5. TTS 音频通过 WebSocket 推送
        log.debug("Processing audio data for session: {}, size: {} bytes", sessionId, audioData.length);
    }

    /**
     * 处理文本输入（直接调用 LLM）
     */
    private void processTextInput(String sessionId, String text) {
        // TODO: 实现文本处理链路
        // 1. RAG 检索
        // 2. 组装 Prompt
        // 3. 调用 LLM
        // 4. 流式返回结果
        log.debug("Processing text input for session: {}, text: {}", sessionId, text);
    }

    /**
     * 发送错误消息
     */
    private void sendError(ChannelHandlerContext ctx, String sessionId, int code, String message) {
        WebSocketMessage error = WebSocketMessage.error(sessionId, code, message);
        ctx.writeAndFlush(new TextWebSocketFrame(JsonUtils.toJson(error)));
    }

    @Override
    public void exceptionCaught(ChannelHandlerContext ctx, Throwable cause) throws Exception {
        String sessionId = ctx.channel().attr(ChannelAttributes.SESSION_ID).get();
        log.error("Channel exception, session: {}, error: {}", sessionId, cause.getMessage(), cause);
        sendError(ctx, sessionId, 500, "Server error: " + cause.getMessage());
        ctx.close();
    }
}