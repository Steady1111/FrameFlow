package com.voicenexus.websocket.config;

import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;

import java.util.concurrent.*;
import java.util.concurrent.atomic.AtomicInteger;

/**
 * 线程池配置
 * AI 调用线程池与 IO 线程隔离，避免慢调用阻塞连接
 */
@Slf4j
@Configuration
public class ThreadPoolConfig {

    @Value("${voice.thread-pool.ai.core-size:16}")
    private int aiCorePoolSize;

    @Value("${voice.thread-pool.ai.max-size:64}")
    private int aiMaxPoolSize;

    @Value("${voice.thread-pool.ai.queue-capacity:1000}")
    private int aiQueueCapacity;

    @Value("${voice.thread-pool.ai.keep-alive-seconds:60}")
    private int aiKeepAliveSeconds;

    /**
     * AI 调用专用线程池
     * 用于 ASR、LLM、TTS 等 IO 密集型操作
     */
    @Bean(name = "aiInvokeExecutor")
    public ExecutorService aiInvokeExecutor() {
        ThreadPoolExecutor executor = new ThreadPoolExecutor(
                aiCorePoolSize,
                aiMaxPoolSize,
                aiKeepAliveSeconds,
                TimeUnit.SECONDS,
                new LinkedBlockingQueue<>(aiQueueCapacity),
                new NamedThreadFactory("AI-Invoke"),
                new ThreadPoolExecutor.CallerRunsPolicy() // 拒绝策略：调用者运行
        );

        // 允许核心线程超时
        executor.allowCoreThreadTimeOut(true);

        log.info("AI Invoke ThreadPool initialized: core={}, max={}, queue={}",
                aiCorePoolSize, aiMaxPoolSize, aiQueueCapacity);

        return executor;
    }

    /**
     * 异步任务线程池
     * 用于日志记录、消息发送等非核心异步操作
     */
    @Bean(name = "asyncTaskExecutor")
    public ExecutorService asyncTaskExecutor() {
        ThreadPoolExecutor executor = new ThreadPoolExecutor(
                4,
                16,
                60,
                TimeUnit.SECONDS,
                new LinkedBlockingQueue<>(500),
                new NamedThreadFactory("Async-Task"),
                new ThreadPoolExecutor.DiscardOldestPolicy() // 拒绝策略：丢弃最旧的
        );

        executor.allowCoreThreadTimeOut(true);

        log.info("Async Task ThreadPool initialized");

        return executor;
    }

    /**
     * 自定义线程工厂
     */
    private static class NamedThreadFactory implements ThreadFactory {
        private final AtomicInteger threadNumber = new AtomicInteger(1);
        private final String namePrefix;

        NamedThreadFactory(String namePrefix) {
            this.namePrefix = namePrefix;
        }

        @Override
        public Thread newThread(Runnable r) {
            Thread t = new Thread(r, namePrefix + "-" + threadNumber.getAndIncrement());
            if (t.isDaemon()) {
                t.setDaemon(false);
            }
            if (t.getPriority() != Thread.NORM_PRIORITY) {
                t.setPriority(Thread.NORM_PRIORITY);
            }
            return t;
        }
    }
}