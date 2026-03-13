package com.voicenexus.message.dto;

import lombok.Data;
import lombok.experimental.Accessors;

import java.io.Serializable;
import java.time.LocalDateTime;

/**
 * 音频上传消息
 */
@Data
@Accessors(chain = true)
public class AudioUploadMessage implements Serializable {

    private static final long serialVersionUID = 1L;

    /**
     * 会话 ID
     */
    private String sessionId;

    /**
     * 音频文件 OSS Key
     */
    private String ossKey;

    /**
     * 音频时长（秒）
     */
    private Integer duration;

    /**
     * 音频大小（字节）
     */
    private Long fileSize;

    /**
     * 音频格式
     */
    private String format;

    /**
     * 用户 ID
     */
    private String userId;

    /**
     * 租户 ID
     */
    private String tenantId;

    /**
     * 上传时间
     */
    private LocalDateTime uploadTime;

    /**
     * 是否需要审计
     */
    private Boolean needAudit;
}