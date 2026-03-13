package com.voicenexus.websocket.manager;

import io.netty.channel.Channel;
import io.netty.channel.group.ChannelGroup;
import io.netty.channel.group.DefaultChannelGroup;
import io.netty.util.concurrent.GlobalEventExecutor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.stereotype.Component;

import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;

/**
 * Channel 管理器
 * 管理所有 WebSocket 连接
 */
@Slf4j
@Component
public class ChannelManager {

    /**
     * 所有活跃的 Channel
     */
    private final ChannelGroup allChannels = new DefaultChannelGroup("all-channels", GlobalEventExecutor.INSTANCE);

    /**
     * Session ID -> Channel 映射
     */
    private final Map<String, Channel> sessionChannelMap = new ConcurrentHashMap<>();

    /**
     * Channel ID -> Session ID 映射
     */
    private final Map<String, String> channelSessionMap = new ConcurrentHashMap<>();

    /**
     * 添加 Channel
     */
    public void addChannel(String sessionId, Channel channel) {
        allChannels.add(channel);
        sessionChannelMap.put(sessionId, channel);
        channelSessionMap.put(channel.id().asLongText(), sessionId);
        log.info("Channel added, sessionId: {}, channelId: {}, total channels: {}",
                sessionId, channel.id(), allChannels.size());
    }

    /**
     * 移除 Channel
     */
    public void removeChannel(String sessionId) {
        Channel channel = sessionChannelMap.remove(sessionId);
        if (channel != null) {
            channelSessionMap.remove(channel.id().asLongText());
            allChannels.remove(channel);
            log.info("Channel removed, sessionId: {}, total channels: {}", sessionId, allChannels.size());
        }
    }

    /**
     * 根据 Session ID 获取 Channel
     */
    public Channel getChannel(String sessionId) {
        return sessionChannelMap.get(sessionId);
    }

    /**
     * 根据 Channel ID 获取 Session ID
     */
    public String getSessionId(String channelId) {
        return channelSessionMap.get(channelId);
    }

    /**
     * 检查 Session 是否存在
     */
    public boolean hasSession(String sessionId) {
        return sessionChannelMap.containsKey(sessionId);
    }

    /**
     * 获取当前连接数
     */
    public int getConnectionCount() {
        return allChannels.size();
    }

    /**
     * 获取所有 Channel
     */
    public ChannelGroup getAllChannels() {
        return allChannels;
    }

    /**
     * 广播消息到所有 Channel
     */
    public void broadcast(Object msg) {
        allChannels.writeAndFlush(msg);
    }

    /**
     * 关闭所有连接
     */
    public void closeAll() {
        allChannels.close();
        sessionChannelMap.clear();
        channelSessionMap.clear();
        log.info("All channels closed");
    }
}