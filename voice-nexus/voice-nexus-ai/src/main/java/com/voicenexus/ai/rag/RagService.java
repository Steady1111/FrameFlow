package com.voicenexus.ai.rag;

import com.voicenexus.ai.rag.dto.RagRequest;
import com.voicenexus.ai.rag.dto.RagResult;

import java.util.List;

/**
 * RAG (Retrieval-Augmented Generation) 服务接口
 */
public interface RagService {

    /**
     * 检索相关文档
     */
    RagResult retrieve(RagRequest request);

    /**
     * 批量索引文档
     */
    void indexDocuments(List<Document> documents);

    /**
     * 删除文档
     */
    void deleteDocument(String documentId);

    /**
     * 文档实体
     */
    record Document(
            String id,
            String content,
            String title,
            String source,
            java.util.Map<String, Object> metadata
    ) {}
}