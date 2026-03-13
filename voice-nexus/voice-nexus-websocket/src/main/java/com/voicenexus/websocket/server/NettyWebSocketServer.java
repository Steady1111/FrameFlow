package com.voicenexus.websocket.server;

import io.netty.bootstrap.ServerBootstrap;
import io.netty.channel.Channel;
import io.netty.channel.ChannelFuture;
import io.netty.channel.ChannelOption;
import io.netty.channel.EventLoopGroup;
import io.netty.channel.nio.NioEventLoopGroup;
import io.netty.channel.socket.nio.NioServerSocketChannel;
import jakarta.annotation.PostConstruct;
import jakarta.annotation.PreDestroy;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Component;

import java.util.concurrent.TimeUnit;

/**
 * Netty WebSocket 服务器
 * 采用主从 Reactor 线程模型，实现高并发长连接
 */
@Slf4j
@Component
@RequiredArgsConstructor
public class NettyWebSocketServer {

    private final WebSocketChannelInitializer channelInitializer;

    @Value("${voice.websocket.port:9090}")
    private int port;

    @Value("${voice.websocket.boss-threads:1}")
    private int bossThreads;

    @Value("${voice.websocket.worker-threads:0}")
    private int workerThreads;

    /**
     * Boss 线程组：负责接收客户端连接
     */
    private EventLoopGroup bossGroup;

    /**
     * Worker 线程组：负责处理 IO 事件
     */
    private EventLoopGroup workerGroup;

    /**
     * 服务端 Channel
     */
    private Channel serverChannel;

    @PostConstruct
    public void start() {
        new Thread(this::doStart, "netty-starter").start();
    }

    private void doStart() {
        try {
            // 创建线程组
            bossGroup = new NioEventLoopGroup(bossThreads);
            workerGroup = new NioEventLoopGroup(workerThreads == 0 ? Runtime.getRuntime().availableProcessors() * 2 : workerThreads);

            // 配置服务端启动器
            ServerBootstrap bootstrap = new ServerBootstrap();
            bootstrap.group(bossGroup, workerGroup)
                    .channel(NioServerSocketChannel.class)
                    // 服务端接收队列大小
                    .option(ChannelOption.SO_BACKLOG, 1024)
                    // 保持长连接
                    .childOption(ChannelOption.SO_KEEPALIVE, true)
                    // 禁用 Nagle 算法，减少延迟
                    .childOption(ChannelOption.TCP_NODELAY, true)
                    // 接收缓冲区大小
                    .childOption(ChannelOption.SO_RCVBUF, 65536)
                    // 发送缓冲区大小
                    .childOption(ChannelOption.SO_SNDBUF, 65536)
                    // 子 Channel 初始化器
                    .childHandler(channelInitializer);

            // 绑定端口并启动
            ChannelFuture future = bootstrap.bind(port).sync();
            serverChannel = future.channel();

            log.info("========================================");
            log.info("VoiceNexus WebSocket Server started on port: {}", port);
            log.info("Boss threads: {}, Worker threads: {}", bossThreads, 
                    workerThreads == 0 ? Runtime.getRuntime().availableProcessors() * 2 : workerThreads);
            log.info("========================================");

            // 等待服务端关闭
            serverChannel.closeFuture().sync();
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
            log.error("WebSocket Server interrupted", e);
        } catch (Exception e) {
            log.error("WebSocket Server start failed", e);
        } finally {
            shutdown();
        }
    }

    @PreDestroy
    public void shutdown() {
        log.info("Shutting down WebSocket Server...");
        try {
            if (serverChannel != null) {
                serverChannel.close().sync();
            }
            if (bossGroup != null) {
                bossGroup.shutdownGracefully(0, 5, TimeUnit.SECONDS).sync();
            }
            if (workerGroup != null) {
                workerGroup.shutdownGracefully(0, 5, TimeUnit.SECONDS).sync();
            }
            log.info("WebSocket Server shutdown completed");
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
            log.error("WebSocket Server shutdown interrupted", e);
        }
    }
}