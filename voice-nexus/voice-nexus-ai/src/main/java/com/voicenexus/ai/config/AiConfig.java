package com.voicenexus.ai.config;

import okhttp3.ConnectionPool;
import okhttp3.OkHttpClient;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;

import java.util.concurrent.TimeUnit;

/**
 * AI 服务配置
 */
@Configuration
public class AiConfig {

    @Value("${ai.http.connect-timeout-seconds:10}")
    private int connectTimeout;

    @Value("${ai.http.read-timeout-seconds:60}")
    private int readTimeout;

    @Value("${ai.http.write-timeout-seconds:30}")
    private int writeTimeout;

    @Value("${ai.http.max-idle-connections:50}")
    private int maxIdleConnections;

    @Value("${ai.http.keep-alive-minutes:5}")
    private int keepAliveMinutes;

    /**
     * OkHttp 客户端（连接池预热，避免冷启动延迟）
     */
    @Bean
    public OkHttpClient okHttpClient() {
        return new OkHttpClient.Builder()
                .connectTimeout(connectTimeout, TimeUnit.SECONDS)
                .readTimeout(readTimeout, TimeUnit.SECONDS)
                .writeTimeout(writeTimeout, TimeUnit.SECONDS)
                .connectionPool(new ConnectionPool(
                        maxIdleConnections,
                        keepAliveMinutes,
                        TimeUnit.MINUTES
                ))
                .retryOnConnectionFailure(true)
                .build();
    }
}