package com.voicenexus.ai.rag.dto;

import lombok.Data;
import lombok.experimental.Accessors;

import java.util.Map;

/**
 * RAG 检索请求
 */
@Data
@Accessors(chain = true)
public class RagRequest {

    /**
     * 查询文本
     */
    private String query;

    /**
     * 召回数量
     */
    private Integer topK;

    /**
     * 相似度阈值
     */
    private Float similarityThreshold;

    /**
     * 是否启用混合检索（语义 + 关键词）
     */
    private Boolean enableHybridSearch;

    /**
     * 是否启用 Rerank 精排
     */
    private Boolean enableRerank;

    /**
     * 知识库 ID / Collection 名称
     */
    private String collectionName;

    /**
     * 过滤条件
     */
    private Map<String, Object> filters;

    /**
     * 租户 ID
     */
    private String tenantId;

    public RagRequest() {
        this.topK = 5;
        this.similarityThreshold = 0.7f;
        this.enableHybridSearch = true;
        this.enableRerank = true;
    }

    public static RagRequest of(String query) {
        return new RagRequest().setQuery(query);
    }

    public static RagRequest of(String query, int topK) {
        return new RagRequest().setQuery(query).setTopK(topK);
    }
}