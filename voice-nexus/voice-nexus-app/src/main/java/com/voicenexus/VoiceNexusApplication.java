package com.voicenexus;

import lombok.extern.slf4j.Slf4j;
import org.springframework.boot.SpringApplication;
import org.springframework.boot.autoconfigure.SpringBootApplication;
import org.springframework.scheduling.annotation.EnableAsync;
import org.springframework.scheduling.annotation.EnableScheduling;

/**
 * VoiceNexus 智能语音助手平台启动类
 */
@Slf4j
@EnableAsync
@EnableScheduling
@SpringBootApplication
public class VoiceNexusApplication {

    public static void main(String[] args) {
        SpringApplication.run(VoiceNexusApplication.class, args);
        log.info("========================================");
        log.info("  VoiceNexus Application Started!");
        log.info("  Enterprise AI Voice Assistant Platform");
        log.info("========================================");
    }
}