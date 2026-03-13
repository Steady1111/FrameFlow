package com.voicenexus.ai.llm;

import com.voicenexus.ai.llm.dto.LlmRequest;
import com.voicenexus.ai.llm.dto.LlmResponse;
import reactor.core.publisher.Flux;

/**
 * LLM 服务接口
 */
public interface LlmService {

    /**
     * 同步调用 LLM
     */
    LlmResponse chat(LlmRequest request);

    /**
     * 流式调用 LLM
     */
    Flux<String> chatStream(LlmRequest request);

    /**
     * 获取服务名称
     */
    String getServiceName();

    /**
     * 检查服务是否可用
     */
    boolean isAvailable();
}