package com.voicenexus.websocket.server;

import com.voicenexus.websocket.handler.HeartbeatHandler;
import com.voicenexus.websocket.handler.WebSocketFrameHandler;
import io.netty.channel.ChannelInitializer;
import io.netty.channel.ChannelPipeline;
import io.netty.channel.socket.SocketChannel;
import io.netty.handler.codec.http.HttpObjectAggregator;
import io.netty.handler.codec.http.HttpServerCodec;
import io.netty.handler.codec.http.websocketx.WebSocketServerProtocolHandler;
import io.netty.handler.codec.http.websocketx.extensions.compression.WebSocketServerCompressionHandler;
import io.netty.handler.stream.ChunkedWriteHandler;
import io.netty.handler.timeout.IdleStateHandler;
import lombok.RequiredArgsConstructor;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Component;

import java.util.concurrent.TimeUnit;

/**
 * WebSocket Channel 初始化器
 */
@Component
@RequiredArgsConstructor
public class WebSocketChannelInitializer extends ChannelInitializer<SocketChannel> {

    private final WebSocketFrameHandler webSocketFrameHandler;
    private final HeartbeatHandler heartbeatHandler;

    @Value("${voice.websocket.path:/ws/voice}")
    private String websocketPath;

    @Value("${voice.websocket.max-frame-size:65536}")
    private int maxFrameSize;

    @Value("${voice.websocket.read-idle-seconds:60}")
    private int readIdleSeconds;

    @Value("${voice.websocket.write-idle-seconds:0}")
    private int writeIdleSeconds;

    @Value("${voice.websocket.all-idle-seconds:0}")
    private int allIdleSeconds;

    @Override
    protected void initChannel(SocketChannel ch) throws Exception {
        ChannelPipeline pipeline = ch.pipeline();

        // ==================== HTTP 协议支持 ====================
        // HTTP 编解码器
        pipeline.addLast("http-codec", new HttpServerCodec());
        // 大数据流写入支持
        pipeline.addLast("chunked-write", new ChunkedWriteHandler());
        // HTTP 消息聚合器（将 HTTP 消息聚合成完整的请求或响应）
        pipeline.addLast("http-aggregator", new HttpObjectAggregator(maxFrameSize));

        // ==================== WebSocket 协议支持 ====================
        // WebSocket 数据压缩
        pipeline.addLast("ws-compression", new WebSocketServerCompressionHandler());
        // WebSocket 协议处理（自动处理握手、Ping/Pong、Close 帧）
        pipeline.addLast("ws-protocol", new WebSocketServerProtocolHandler(
                websocketPath,      // WebSocket 路径
                null,               // 子协议（可选）
                true,               // 允许扩展
                maxFrameSize,       // 最大帧大小
                false,              // 允许掩码不匹配
                true,               // 检查起始帧
                10000               // 握手超时时间（毫秒）
        ));

        // ==================== 心跳检测 ====================
        // 空闲状态检测（读空闲、写空闲、读写空闲）
        pipeline.addLast("idle-state", new IdleStateHandler(
                readIdleSeconds,
                writeIdleSeconds,
                allIdleSeconds,
                TimeUnit.SECONDS
        ));
        // 心跳处理器
        pipeline.addLast("heartbeat", heartbeatHandler);

        // ==================== 业务处理 ====================
        // WebSocket 帧处理器
        pipeline.addLast("ws-frame-handler", webSocketFrameHandler);
    }
}