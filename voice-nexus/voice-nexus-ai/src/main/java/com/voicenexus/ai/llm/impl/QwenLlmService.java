package com.voicenexus.ai.llm.impl;

import com.voicenexus.ai.llm.LlmService;
import com.voicenexus.ai.llm.dto.LlmRequest;
import com.voicenexus.ai.llm.dto.LlmResponse;
import com.voicenexus.common.util.JsonUtils;
import io.github.resilience4j.circuitbreaker.annotation.CircuitBreaker;
import io.github.resilience4j.retry.annotation.Retry;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import okhttp3.*;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Service;
import reactor.core.publisher.Flux;
import reactor.core.publisher.Sinks;

import java.io.BufferedReader;
import java.io.IOException;
import java.io.InputStreamReader;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.concurrent.TimeUnit;

/**
 * 通义千问 LLM 服务实现
 */
@Slf4j
@Service("qwenLlmService")
@RequiredArgsConstructor
public class QwenLlmService implements LlmService {

    private static final String SERVICE_NAME = "Qwen";
    private static final MediaType JSON_MEDIA_TYPE = MediaType.parse("application/json; charset=utf-8");

    @Value("${ai.llm.qwen.api-key:}")
    private String apiKey;

    @Value("${ai.llm.qwen.base-url:https://dashscope.aliyuncs.com/api/v1}")
    private String baseUrl;

    @Value("${ai.llm.qwen.model:qwen-max}")
    private String defaultModel;

    @Value("${ai.llm.qwen.timeout-seconds:30}")
    private int timeoutSeconds;

    private final OkHttpClient httpClient;

    @Override
    @CircuitBreaker(name = "qwenLlm", fallbackMethod = "chatFallback")
    @Retry(name = "qwenLlm")
    public LlmResponse chat(LlmRequest request) {
        long startTime = System.currentTimeMillis();

        try {
            String model = request.getModel() != null ? request.getModel() : defaultModel;
            Map<String, Object> requestBody = buildRequestBody(request, model, false);

            Request httpRequest = new Request.Builder()
                    .url(baseUrl + "/services/aigc/text-generation/generation")
                    .addHeader("Authorization", "Bearer " + apiKey)
                    .addHeader("Content-Type", "application/json")
                    .post(RequestBody.create(JsonUtils.toJson(requestBody), JSON_MEDIA_TYPE))
                    .build();

            try (Response response = httpClient.newCall(httpRequest).execute()) {
                if (!response.isSuccessful()) {
                    log.error("Qwen API error: {}", response.code());
                    return LlmResponse.fail(response.code(), "API request failed");
                }

                String responseBody = response.body() != null ? response.body().string() : "";
                Map<String, Object> result = JsonUtils.fromJsonMap(responseBody);

                String content = extractContent(result);
                Map<String, Object> usage = extractUsage(result);

                return LlmResponse.success(content)
                        .setModel(model)
                        .setPromptTokens((Integer) usage.get("input_tokens"))
                        .setCompletionTokens((Integer) usage.get("output_tokens"))
                        .setTotalTokens((Integer) usage.get("total_tokens"))
                        .setLatencyMs(System.currentTimeMillis() - startTime);
            }
        } catch (Exception e) {
            log.error("Qwen chat error: {}", e.getMessage(), e);
            return LlmResponse.fail(500, e.getMessage());
        }
    }

    @Override
    public Flux<String> chatStream(LlmRequest request) {
        Sinks.Many<String> sink = Sinks.many().unicast().onBackpressureBuffer();

        String model = request.getModel() != null ? request.getModel() : defaultModel;
        Map<String, Object> requestBody = buildRequestBody(request, model, true);

        Request httpRequest = new Request.Builder()
                .url(baseUrl + "/services/aigc/text-generation/generation")
                .addHeader("Authorization", "Bearer " + apiKey)
                .addHeader("Content-Type", "application/json")
                .addHeader("X-DashScope-SSE", "enable")
                .post(RequestBody.create(JsonUtils.toJson(requestBody), JSON_MEDIA_TYPE))
                .build();

        httpClient.newCall(httpRequest).enqueue(new Callback() {
            @Override
            public void onFailure(Call call, IOException e) {
                log.error("Qwen stream error: {}", e.getMessage());
                sink.tryEmitError(e);
            }

            @Override
            public void onResponse(Call call, Response response) throws IOException {
                if (!response.isSuccessful()) {
                    sink.tryEmitError(new RuntimeException("API error: " + response.code()));
                    return;
                }

                try (ResponseBody body = response.body()) {
                    if (body == null) {
                        sink.tryEmitComplete();
                        return;
                    }

                    BufferedReader reader = new BufferedReader(new InputStreamReader(body.byteStream()));
                    String line;
                    while ((line = reader.readLine()) != null) {
                        if (line.startsWith("data:")) {
                            String data = line.substring(5).trim();
                            if ("[DONE]".equals(data)) {
                                break;
                            }
                            try {
                                Map<String, Object> chunk = JsonUtils.fromJsonMap(data);
                                String content = extractStreamContent(chunk);
                                if (content != null && !content.isEmpty()) {
                                    sink.tryEmitNext(content);
                                }
                            } catch (Exception e) {
                                log.debug("Parse stream chunk error: {}", e.getMessage());
                            }
                        }
                    }
                    sink.tryEmitComplete();
                } catch (Exception e) {
                    log.error("Stream processing error: {}", e.getMessage());
                    sink.tryEmitError(e);
                }
            }
        });

        return sink.asFlux();
    }

    @Override
    public String getServiceName() {
        return SERVICE_NAME;
    }

    @Override
    public boolean isAvailable() {
        return apiKey != null && !apiKey.isEmpty();
    }

    /**
     * 熔断降级方法
     */
    public LlmResponse chatFallback(LlmRequest request, Throwable t) {
        log.warn("Qwen LLM fallback triggered: {}", t.getMessage());
        return LlmResponse.fallback("抱歉，我现在有点忙，请稍后再试。");
    }

    /**
     * 构建请求体
     */
    private Map<String, Object> buildRequestBody(LlmRequest request, String model, boolean stream) {
        Map<String, Object> body = new HashMap<>();
        body.put("model", model);

        // 构建消息列表
        List<Map<String, String>> messages = new ArrayList<>();

        // 系统提示词
        if (request.getSystemPrompt() != null) {
            messages.add(Map.of("role", "system", "content", request.getSystemPrompt()));
        }

        // 历史对话
        if (request.getMessages() != null) {
            for (LlmRequest.Message msg : request.getMessages()) {
                messages.add(Map.of("role", msg.getRole(), "content", msg.getContent()));
            }
        }

        // RAG 上下文 + 用户输入
        String userContent = request.getUserInput();
        if (request.getContext() != null && !request.getContext().isEmpty()) {
            userContent = "参考信息：\n" + request.getContext() + "\n\n用户问题：" + userContent;
        }
        messages.add(Map.of("role", "user", "content", userContent));

        Map<String, Object> input = new HashMap<>();
        input.put("messages", messages);
        body.put("input", input);

        // 参数设置
        Map<String, Object> parameters = new HashMap<>();
        parameters.put("temperature", request.getTemperature() != null ? request.getTemperature() : 0.7);
        parameters.put("top_p", request.getTopP() != null ? request.getTopP() : 0.9);
        parameters.put("max_tokens", request.getMaxTokens() != null ? request.getMaxTokens() : 2048);
        parameters.put("incremental_output", stream);
        body.put("parameters", parameters);

        return body;
    }

    /**
     * 提取响应内容
     */
    @SuppressWarnings("unchecked")
    private String extractContent(Map<String, Object> result) {
        try {
            Map<String, Object> output = (Map<String, Object>) result.get("output");
            return (String) output.get("text");
        } catch (Exception e) {
            return "";
        }
    }

    /**
     * 提取流式响应内容
     */
    @SuppressWarnings("unchecked")
    private String extractStreamContent(Map<String, Object> chunk) {
        try {
            Map<String, Object> output = (Map<String, Object>) chunk.get("output");
            return (String) output.get("text");
        } catch (Exception e) {
            return "";
        }
    }

    /**
     * 提取 Token 使用情况
     */
    @SuppressWarnings("unchecked")
    private Map<String, Object> extractUsage(Map<String, Object> result) {
        try {
            return (Map<String, Object>) result.get("usage");
        } catch (Exception e) {
            return Map.of("input_tokens", 0, "output_tokens", 0, "total_tokens", 0);
        }
    }
}