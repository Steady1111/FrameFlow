package com.voicenexus.websocket.handler;

import io.netty.channel.ChannelHandler.Sharable;
import io.netty.channel.ChannelHandlerContext;
import io.netty.channel.ChannelInboundHandlerAdapter;
import io.netty.handler.timeout.IdleState;
import io.netty.handler.timeout.IdleStateEvent;
import lombok.extern.slf4j.Slf4j;
import org.springframework.stereotype.Component;

/**
 * 心跳检测处理器
 * 检测连接假死，及时释放资源
 */
@Slf4j
@Sharable
@Component
public class HeartbeatHandler extends ChannelInboundHandlerAdapter {

    /**
     * 最大空闲次数（超过此次数则断开连接）
     */
    private static final int MAX_IDLE_COUNT = 3;

    @Override
    public void userEventTriggered(ChannelHandlerContext ctx, Object evt) throws Exception {
        if (evt instanceof IdleStateEvent idleStateEvent) {
            if (idleStateEvent.state() == IdleState.READER_IDLE) {
                // 读空闲：客户端长时间未发送数据
                Integer idleCount = ctx.channel().attr(ChannelAttributes.IDLE_COUNT).get();
                if (idleCount == null) {
                    idleCount = 0;
                }
                idleCount++;
                ctx.channel().attr(ChannelAttributes.IDLE_COUNT).set(idleCount);

                log.debug("Channel {} read idle, count: {}", ctx.channel().id(), idleCount);

                if (idleCount >= MAX_IDLE_COUNT) {
                    // 超过最大空闲次数，断开连接
                    String sessionId = ctx.channel().attr(ChannelAttributes.SESSION_ID).get();
                    log.warn("Channel {} (session: {}) exceeded max idle count, closing connection",
                            ctx.channel().id(), sessionId);
                    ctx.close();
                }
            } else if (idleStateEvent.state() == IdleState.WRITER_IDLE) {
                // 写空闲：服务端长时间未发送数据
                log.debug("Channel {} write idle", ctx.channel().id());
            } else if (idleStateEvent.state() == IdleState.ALL_IDLE) {
                // 读写都空闲
                log.debug("Channel {} all idle", ctx.channel().id());
            }
        } else {
            super.userEventTriggered(ctx, evt);
        }
    }

    @Override
    public void exceptionCaught(ChannelHandlerContext ctx, Throwable cause) throws Exception {
        String sessionId = ctx.channel().attr(ChannelAttributes.SESSION_ID).get();
        log.error("Channel {} (session: {}) exception caught: {}",
                ctx.channel().id(), sessionId, cause.getMessage());
        ctx.close();
    }
}