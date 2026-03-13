package com.voicenexus.service;

import com.voicenexus.ai.fallback.FallbackService;
import com.voicenexus.ai.llm.LlmRouter;
import com.voicenexus.ai.llm.dto.LlmRequest;
import com.voicenexus.ai.prompt.PromptManager;
import com.voicenexus.ai.rag.RagService;
import com.voicenexus.ai.rag.dto.RagRequest;
import com.voicenexus.ai.rag.dto.RagResult;
import com.voicenexus.common.constant.VoiceConstants;
import com.voicenexus.common.dto.SessionContext;
import com.voicenexus.common.dto.WebSocketMessage;
import com.voicenexus.common.util.JsonUtils;
import com.voicenexus.message.dto.ConversationRecordMessage;
import com.voicenexus.message.dto.LeadScoringMessage;
import com.voicenexus.message.producer.MessageProducer;
import com.voicenexus.websocket.manager.ChannelManager;
import com.voicenexus.websocket.manager.SessionManager;
import io.netty.channel.Channel;
import io.netty.handler.codec.http.websocketx.TextWebSocketFrame;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.stereotype.Service;
import reactor.core.publisher.Flux;

import java.time.LocalDateTime;
import java.util.concurrent.atomic.AtomicInteger;

/**
 * 语音服务
 * 整合 ASR -> RAG -> LLM -> TTS 完整链路
 */
@Slf4j
@Service
@RequiredArgsConstructor
public class VoiceService {

    private final SessionManager sessionManager;
    private final ChannelManager channelManager;
    private final RagService ragService;
    private final LlmRouter llmRouter;
    private final FallbackService fallbackService;
    private final MessageProducer messageProducer;
    private final PromptManager promptManager;

    /**
     * 处理用户文本输入
     * 完整链路：RAG 检索 -> LLM 生成 -> 流式返回
     */
    public void processUserInput(String sessionId, String userInput) {
        long startTime = System.currentTimeMillis();

        try {
            // 1. 获取会话上下文
            SessionContext context = sessionManager.getSession(sessionId);
            if (context == null) {
                log.warn("Session not found: {}", sessionId);
                sendError(sessionId, "会话不存在");
                return;
            }

            // 2. 更新会话状态
            sessionManager.updateSessionState(sessionId, SessionContext.SessionState.PROCESSING);

            // 3. 添加用户消息到上下文
            sessionManager.addConversationMessage(sessionId, SessionContext.ConversationMessage.user(userInput));

            // 4. RAG 检索
            RagResult ragResult = ragService.retrieve(RagRequest.of(userInput, VoiceConstants.RAG_TOP_K));
            String ragContext = ragResult.isEmpty() ? "" : ragResult.getCombinedContextWithSource();

            // 5. 构建 LLM 请求
            LlmRequest llmRequest = buildLlmRequest(context, userInput, ragContext);

            // 6. 流式调用 LLM
            StringBuilder fullResponse = new StringBuilder();
            AtomicInteger charCount = new AtomicInteger(0);

            Flux<String> responseFlux = llmRouter.chatStream(llmRequest);

            responseFlux.subscribe(
                    token -> {
                        // 检查是否被打断
                        if (sessionManager.isInterrupted(sessionId)) {
                            log.info("Session {} interrupted, stopping LLM stream", sessionId);
                            return;
                        }

                        fullResponse.append(token);
                        charCount.addAndGet(token.length());

                        // 流式发送 LLM 结果
                        sendLlmResult(sessionId, token, false);

                        // 每 N 个字符触发 TTS（分句合成）
                        if (charCount.get() >= VoiceConstants.TTS_CHUNK_SIZE) {
                            triggerTts(sessionId, fullResponse.toString());
                            charCount.set(0);
                        }
                    },
                    error -> {
                        log.error("LLM stream error for session {}: {}", sessionId, error.getMessage());
                        handleLlmError(sessionId, error);
                    },
                    () -> {
                        // 完成
                        String response = fullResponse.toString();
                        if (response.isEmpty()) {
                            response = fallbackService.getDefaultFallback();
                        }

                        // 发送完成标记
                        sendLlmResult(sessionId, "", true);

                        // 添加助手消息到上下文
                        sessionManager.addConversationMessage(sessionId,
                                SessionContext.ConversationMessage.assistant(response));

                        // 更新会话状态
                        sessionManager.updateSessionState(sessionId, SessionContext.SessionState.SPEAKING);
                        sessionManager.clearInterrupt(sessionId);

                        long latency = System.currentTimeMillis() - startTime;
                        log.info("LLM response completed, session: {}, latency: {}ms, length: {}",
                                sessionId, latency, response.length());
                    }
            );

        } catch (Exception e) {
            log.error("Process user input error, session: {}", sessionId, e);
            handleLlmError(sessionId, e);
        }
    }

    /**
     * 处理 ASR 识别结果
     */
    public void processAsrResult(String sessionId, String text, boolean isFinal) {
        // 发送 ASR 中间结果给前端（用于显示）
        sendAsrResult(sessionId, text, isFinal);

        // 如果是最终结果，触发 LLM 处理
        if (isFinal && text != null && !text.trim().isEmpty()) {
            processUserInput(sessionId, text.trim());
        }
    }

    /**
     * 触发 TTS 合成
     */
    private void triggerTts(String sessionId, String text) {
        // TODO: 调用 TTS 服务，将合成的音频通过 WebSocket 推送
        log.debug("Trigger TTS for session: {}, text length: {}", sessionId, text.length());
    }

    /**
     * 结束会话
     */
    public void endSession(String sessionId) {
        SessionContext context = sessionManager.getSession(sessionId);
        if (context == null) {
            return;
        }

        // 发送线索评分消息
        sendLeadScoringMessage(context);

        // 发送对话记录消息
        sendConversationRecordMessage(context);

        // 关闭会话
        sessionManager.closeSession(sessionId);

        log.info("Session ended: {}", sessionId);
    }

    /**
     * 构建 LLM 请求
     * 从 PromptManager 加载配置，不再硬编码
     */
    private LlmRequest buildLlmRequest(SessionContext context, String userInput, String ragContext) {
        // 从配置文件加载 Prompt
        PromptManager.PromptConfig promptConfig = promptManager.getPrompt("customer_service");
        
        LlmRequest request = new LlmRequest()
                .setSessionId(context.getSessionId())
                .setUserInput(userInput)
                .setContext(ragContext)
                .setStream(true);

        // 从配置加载参数
        if (promptConfig != null && promptConfig.getParameters() != null) {
            request.setTemperature(promptConfig.getParameters().getTemperature());
            request.setTopP(promptConfig.getParameters().getTopP());
            request.setMaxTokens(promptConfig.getParameters().getMaxTokens());
        } else {
            // 默认参数
            request.setTemperature(0.7);
            request.setTopP(0.9);
            request.setMaxTokens(1024);
        }

        // 从配置加载系统提示词
        if (promptConfig != null) {
            request.setSystemPrompt(promptManager.getFullPrompt("customer_service", null));
        } else {
            // 兜底默认提示词
            request.setSystemPrompt("你是一个专业的客服助手，请基于参考信息回答用户问题。");
        }

        // 添加历史对话
        if (context.getConversationHistory() != null) {
            for (SessionContext.ConversationMessage msg : context.getConversationHistory()) {
                request.addMessage(msg.getRole(), msg.getContent());
            }
        }

        return request;
    }

    /**
     * 处理 LLM 错误
     */
    private void handleLlmError(String sessionId, Throwable error) {
        String fallbackResponse = fallbackService.getTimeoutFallback();

        // 发送兜底回复
        sendLlmResult(sessionId, fallbackResponse, true);

        // 添加到对话历史
        sessionManager.addConversationMessage(sessionId,
                SessionContext.ConversationMessage.assistant(fallbackResponse));

        // 更新状态
        sessionManager.updateSessionState(sessionId, SessionContext.SessionState.IDLE);
    }

    /**
     * 发送 ASR 结果
     */
    private void sendAsrResult(String sessionId, String text, boolean isFinal) {
        WebSocketMessage message = WebSocketMessage.asrResult(sessionId, text, isFinal);
        sendWebSocketMessage(sessionId, message);
    }

    /**
     * 发送 LLM 结果
     */
    private void sendLlmResult(String sessionId, String text, boolean isFinal) {
        WebSocketMessage message = WebSocketMessage.llmResult(sessionId, text, isFinal);
        sendWebSocketMessage(sessionId, message);
    }

    /**
     * 发送错误消息
     */
    private void sendError(String sessionId, String errorMsg) {
        WebSocketMessage message = WebSocketMessage.error(sessionId, 500, errorMsg);
        sendWebSocketMessage(sessionId, message);
    }

    /**
     * 发送 WebSocket 消息
     */
    private void sendWebSocketMessage(String sessionId, WebSocketMessage message) {
        Channel channel = channelManager.getChannel(sessionId);
        if (channel != null && channel.isActive()) {
            channel.writeAndFlush(new TextWebSocketFrame(JsonUtils.toJson(message)));
        }
    }

    /**
     * 发送线索评分消息
     */
    private void sendLeadScoringMessage(SessionContext context) {
        LeadScoringMessage message = new LeadScoringMessage()
                .setSessionId(context.getSessionId())
                .setUserId(context.getUserId())
                .setTenantId(context.getTenantId())
                .setConversationRounds(context.getConversationHistory() != null ?
                        context.getConversationHistory().size() / 2 : 0)
                .setIntent(context.getCurrentIntent())
                .setSessionStartTime(context.getCreateTime())
                .setSessionEndTime(LocalDateTime.now());

        if (context.getSlotInfo() != null) {
            LeadScoringMessage.ExtractedEntities entities = new LeadScoringMessage.ExtractedEntities()
                    .setPhoneNumber(context.getSlotInfo().getPhoneNumber())
                    .setUserName(context.getSlotInfo().getUserName())
                    .setProductInterest(context.getSlotInfo().getProductName());
            message.setEntities(entities);
        }

        messageProducer.sendLeadScoringMessage(message);
    }

    /**
     * 发送对话记录消息
     */
    private void sendConversationRecordMessage(SessionContext context) {
        ConversationRecordMessage message = new ConversationRecordMessage()
                .setSessionId(context.getSessionId())
                .setUserId(context.getUserId())
                .setTenantId(context.getTenantId())
                .setStartTime(context.getCreateTime())
                .setEndTime(LocalDateTime.now())
                .setTotalRounds(context.getConversationHistory() != null ?
                        context.getConversationHistory().size() / 2 : 0);

        messageProducer.sendConversationRecordMessage(message);
    }
}