package com.voicenexus.ai.llm;

import com.voicenexus.ai.llm.dto.LlmRequest;
import com.voicenexus.ai.llm.dto.LlmResponse;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Component;
import reactor.core.publisher.Flux;

import java.util.Map;

/**
 * LLM 路由器
 * 根据请求复杂度动态路由到不同模型，优化成本
 */
@Slf4j
@Component
@RequiredArgsConstructor
public class LlmRouter {

    private final Map<String, LlmService> llmServices;

    @Value("${ai.llm.router.simple-model:qwen-turbo}")
    private String simpleModel;

    @Value("${ai.llm.router.complex-model:qwen-max}")
    private String complexModel;

    @Value("${ai.llm.router.token-threshold:100}")
    private int tokenThreshold;

    /**
     * 智能路由调用
     */
    public LlmResponse chat(LlmRequest request) {
        LlmService service = selectService(request);
        String model = selectModel(request);
        request.setModel(model);

        log.debug("Routing LLM request to service: {}, model: {}", service.getServiceName(), model);

        return service.chat(request);
    }

    /**
     * 智能路由流式调用
     */
    public Flux<String> chatStream(LlmRequest request) {
        LlmService service = selectService(request);
        String model = selectModel(request);
        request.setModel(model);

        log.debug("Routing LLM stream request to service: {}, model: {}", service.getServiceName(), model);

        return service.chatStream(request);
    }

    /**
     * 选择 LLM 服务
     */
    private LlmService selectService(LlmRequest request) {
        // 优先使用 Qwen 服务
        LlmService qwenService = llmServices.get("qwenLlmService");
        if (qwenService != null && qwenService.isAvailable()) {
            return qwenService;
        }

        // 回退到其他可用服务
        return llmServices.values().stream()
                .filter(LlmService::isAvailable)
                .findFirst()
                .orElseThrow(() -> new RuntimeException("No available LLM service"));
    }

    /**
     * 根据复杂度选择模型
     * 简单问题用轻量模型，复杂问题用高级模型
     */
    private String selectModel(LlmRequest request) {
        // 如果指定了模型，直接使用
        if (request.getModel() != null && !request.getModel().isEmpty()) {
            return request.getModel();
        }

        // 计算复杂度
        int complexity = calculateComplexity(request);

        if (complexity > tokenThreshold) {
            log.debug("Complex request detected (score: {}), using advanced model", complexity);
            return complexModel;
        } else {
            log.debug("Simple request detected (score: {}), using lite model", complexity);
            return simpleModel;
        }
    }

    /**
     * 计算请求复杂度
     */
    private int calculateComplexity(LlmRequest request) {
        int score = 0;

        // 用户输入长度
        if (request.getUserInput() != null) {
            score += request.getUserInput().length() / 10;
        }

        // 历史对话轮次
        if (request.getMessages() != null) {
            score += request.getMessages().size() * 5;
        }

        // 是否包含 RAG 上下文
        if (request.getContext() != null && !request.getContext().isEmpty()) {
            score += 30;
        }

        // 关键词检测（复杂任务）
        String input = request.getUserInput();
        if (input != null) {
            if (input.contains("分析") || input.contains("比较") || input.contains("解释")) {
                score += 20;
            }
            if (input.contains("代码") || input.contains("编程") || input.contains("算法")) {
                score += 25;
            }
            if (input.contains("总结") || input.contains("归纳") || input.contains("综合")) {
                score += 15;
            }
        }

        return score;
    }
}