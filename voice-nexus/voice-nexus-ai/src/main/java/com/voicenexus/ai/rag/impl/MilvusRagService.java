package com.voicenexus.ai.rag.impl;

import com.voicenexus.ai.rag.RagService;
import com.voicenexus.ai.rag.dto.RagRequest;
import com.voicenexus.ai.rag.dto.RagResult;
import com.voicenexus.ai.rag.dto.RagResult.DocumentChunk;
import io.milvus.client.MilvusServiceClient;
import io.milvus.grpc.SearchResults;
import io.milvus.param.ConnectParam;
import io.milvus.param.R;
import io.milvus.param.dml.SearchParam;
import jakarta.annotation.PostConstruct;
import jakarta.annotation.PreDestroy;
import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Service;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;

/**
 * Milvus 向量数据库 RAG 服务实现
 * 支持语义检索 + BM25 混合检索 + Rerank 精排
 */
@Slf4j
@Service
public class MilvusRagService implements RagService {

    @Value("${ai.rag.milvus.host:localhost}")
    private String milvusHost;

    @Value("${ai.rag.milvus.port:19530}")
    private int milvusPort;

    @Value("${ai.rag.milvus.default-collection:voice_knowledge}")
    private String defaultCollection;

    @Value("${ai.rag.embedding.dimension:1536}")
    private int embeddingDimension;

    private MilvusServiceClient milvusClient;

    @PostConstruct
    public void init() {
        try {
            ConnectParam connectParam = ConnectParam.newBuilder()
                    .withHost(milvusHost)
                    .withPort(milvusPort)
                    .build();
            milvusClient = new MilvusServiceClient(connectParam);
            log.info("Milvus client initialized: {}:{}", milvusHost, milvusPort);
        } catch (Exception e) {
            log.warn("Failed to initialize Milvus client: {}", e.getMessage());
        }
    }

    @PreDestroy
    public void destroy() {
        if (milvusClient != null) {
            milvusClient.close();
        }
    }

    @Override
    public RagResult retrieve(RagRequest request) {
        long startTime = System.currentTimeMillis();

        try {
            String collectionName = request.getCollectionName() != null 
                    ? request.getCollectionName() : defaultCollection;

            // 1. 将查询文本转换为向量
            List<Float> queryVector = getQueryEmbedding(request.getQuery());

            // 2. 向量检索
            List<DocumentChunk> vectorResults = searchByVector(
                    collectionName, queryVector, request.getTopK() * 2);

            // 3. 混合检索（如果启用）
            List<DocumentChunk> hybridResults;
            if (Boolean.TRUE.equals(request.getEnableHybridSearch())) {
                List<DocumentChunk> bm25Results = searchByKeyword(
                        collectionName, request.getQuery(), request.getTopK() * 2);
                hybridResults = mergeWithRRF(vectorResults, bm25Results);
            } else {
                hybridResults = vectorResults;
            }

            // 4. 过滤低分结果
            List<DocumentChunk> filteredResults = hybridResults.stream()
                    .filter(chunk -> chunk.getScore() >= request.getSimilarityThreshold())
                    .toList();

            // 5. Rerank 精排（如果启用）
            List<DocumentChunk> finalResults;
            if (Boolean.TRUE.equals(request.getEnableRerank()) && !filteredResults.isEmpty()) {
                finalResults = rerank(request.getQuery(), filteredResults, request.getTopK());
            } else {
                finalResults = filteredResults.stream()
                        .limit(request.getTopK())
                        .toList();
            }

            return RagResult.success(finalResults)
                    .setLatencyMs(System.currentTimeMillis() - startTime);

        } catch (Exception e) {
            log.error("RAG retrieve error: {}", e.getMessage(), e);
            return RagResult.fail(e.getMessage())
                    .setLatencyMs(System.currentTimeMillis() - startTime);
        }
    }

    @Override
    public void indexDocuments(List<Document> documents) {
        // TODO: 实现文档索引
        // 1. 文档分块（RecursiveCharacterTextSplitter）
        // 2. 生成 Embedding
        // 3. 写入 Milvus
        log.info("Indexing {} documents", documents.size());
    }

    @Override
    public void deleteDocument(String documentId) {
        // TODO: 实现文档删除
        log.info("Deleting document: {}", documentId);
    }

    /**
     * 获取查询文本的 Embedding
     */
    private List<Float> getQueryEmbedding(String query) {
        // TODO: 调用 Embedding 模型
        // 这里返回模拟数据
        List<Float> embedding = new ArrayList<>();
        for (int i = 0; i < embeddingDimension; i++) {
            embedding.add((float) Math.random());
        }
        return embedding;
    }

    /**
     * 向量检索
     */
    private List<DocumentChunk> searchByVector(String collectionName, List<Float> queryVector, int topK) {
        if (milvusClient == null) {
            log.warn("Milvus client not available, returning empty results");
            return new ArrayList<>();
        }

        try {
            SearchParam searchParam = SearchParam.newBuilder()
                    .withCollectionName(collectionName)
                    .withVectors(Arrays.asList(queryVector))
                    .withTopK(topK)
                    .withMetricType(io.milvus.param.MetricType.COSINE)
                    .withVectorFieldName("embedding")
                    .withOutFields(Arrays.asList("content", "title", "source", "document_id"))
                    .build();

            R<SearchResults> response = milvusClient.search(searchParam);

            if (response.getStatus() != R.Status.Success.getCode()) {
                log.error("Milvus search failed: {}", response.getMessage());
                return new ArrayList<>();
            }

            // 解析结果
            return parseSearchResults(response.getData());

        } catch (Exception e) {
            log.error("Vector search error: {}", e.getMessage(), e);
            return new ArrayList<>();
        }
    }

    /**
     * 关键词检索（BM25）
     */
    private List<DocumentChunk> searchByKeyword(String collectionName, String query, int topK) {
        // TODO: 实现 BM25 关键词检索
        // 可以通过 Milvus 的标量过滤或外部 ES 实现
        return new ArrayList<>();
    }

    /**
     * RRF (Reciprocal Rank Fusion) 融合算法
     */
    private List<DocumentChunk> mergeWithRRF(List<DocumentChunk> vectorResults, List<DocumentChunk> bm25Results) {
        // RRF 参数
        int k = 60;

        // 计算 RRF 分数
        java.util.Map<String, Float> rrfScores = new java.util.HashMap<>();
        java.util.Map<String, DocumentChunk> chunkMap = new java.util.HashMap<>();

        // 处理向量检索结果
        for (int i = 0; i < vectorResults.size(); i++) {
            DocumentChunk chunk = vectorResults.get(i);
            String id = chunk.getChunkId();
            float rrfScore = 1.0f / (k + i + 1);
            rrfScores.merge(id, rrfScore, Float::sum);
            chunkMap.put(id, chunk);
        }

        // 处理 BM25 检索结果
        for (int i = 0; i < bm25Results.size(); i++) {
            DocumentChunk chunk = bm25Results.get(i);
            String id = chunk.getChunkId();
            float rrfScore = 1.0f / (k + i + 1);
            rrfScores.merge(id, rrfScore, Float::sum);
            chunkMap.putIfAbsent(id, chunk);
        }

        // 按 RRF 分数排序
        return rrfScores.entrySet().stream()
                .sorted((a, b) -> Float.compare(b.getValue(), a.getValue()))
                .map(entry -> chunkMap.get(entry.getKey()).setScore(entry.getValue()))
                .toList();
    }

    /**
     * Rerank 精排
     */
    private List<DocumentChunk> rerank(String query, List<DocumentChunk> chunks, int topK) {
        // TODO: 调用 Rerank 模型（如 bge-reranker）
        // 这里简单返回原结果
        return chunks.stream()
                .limit(topK)
                .toList();
    }

    /**
     * 解析 Milvus 搜索结果
     */
    private List<DocumentChunk> parseSearchResults(SearchResults searchResults) {
        List<DocumentChunk> chunks = new ArrayList<>();
        // TODO: 解析实际的 SearchResults
        return chunks;
    }
}