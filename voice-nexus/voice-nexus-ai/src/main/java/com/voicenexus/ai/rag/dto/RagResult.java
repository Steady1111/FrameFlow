package com.voicenexus.ai.rag.dto;

import lombok.Data;
import lombok.experimental.Accessors;

import java.util.ArrayList;
import java.util.List;
import java.util.stream.Collectors;

/**
 * RAG 检索结果
 */
@Data
@Accessors(chain = true)
public class RagResult {

    /**
     * 检索到的文档片段
     */
    private List<DocumentChunk> chunks;

    /**
     * 是否成功
     */
    private Boolean success;

    /**
     * 错误信息
     */
    private String errorMessage;

    /**
     * 检索耗时（毫秒）
     */
    private Long latencyMs;

    public RagResult() {
        this.chunks = new ArrayList<>();
        this.success = true;
    }

    /**
     * 获取合并后的上下文文本
     */
    public String getCombinedContext() {
        if (chunks == null || chunks.isEmpty()) {
            return "";
        }
        return chunks.stream()
                .map(DocumentChunk::getContent)
                .collect(Collectors.joining("\n\n---\n\n"));
    }

    /**
     * 获取合并后的上下文（带来源标注）
     */
    public String getCombinedContextWithSource() {
        if (chunks == null || chunks.isEmpty()) {
            return "";
        }
        StringBuilder sb = new StringBuilder();
        for (int i = 0; i < chunks.size(); i++) {
            DocumentChunk chunk = chunks.get(i);
            sb.append("[").append(i + 1).append("] ");
            if (chunk.getTitle() != null) {
                sb.append("《").append(chunk.getTitle()).append("》\n");
            }
            sb.append(chunk.getContent());
            if (i < chunks.size() - 1) {
                sb.append("\n\n---\n\n");
            }
        }
        return sb.toString();
    }

    /**
     * 是否为空结果
     */
    public boolean isEmpty() {
        return chunks == null || chunks.isEmpty();
    }

    /**
     * 成功结果
     */
    public static RagResult success(List<DocumentChunk> chunks) {
        return new RagResult()
                .setSuccess(true)
                .setChunks(chunks);
    }

    /**
     * 失败结果
     */
    public static RagResult fail(String errorMessage) {
        return new RagResult()
                .setSuccess(false)
                .setErrorMessage(errorMessage);
    }

    /**
     * 空结果
     */
    public static RagResult empty() {
        return new RagResult()
                .setSuccess(true)
                .setChunks(new ArrayList<>());
    }

    /**
     * 文档片段
     */
    @Data
    @Accessors(chain = true)
    public static class DocumentChunk {
        /**
         * 文档 ID
         */
        private String documentId;

        /**
         * 片段 ID
         */
        private String chunkId;

        /**
         * 内容
         */
        private String content;

        /**
         * 标题
         */
        private String title;

        /**
         * 来源
         */
        private String source;

        /**
         * 相似度分数
         */
        private Float score;

        /**
         * Rerank 后的分数
         */
        private Float rerankScore;
    }
}