package com.voicenexus.controller;

import com.voicenexus.ai.prompt.PromptManager;
import com.voicenexus.common.result.Result;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.web.bind.annotation.*;

import java.util.Map;

/**
 * Prompt 管理 API
 * 支持查看、刷新 Prompt 配置
 */
@Slf4j
@RestController
@RequestMapping("/prompt")
@RequiredArgsConstructor
public class PromptController {

    private final PromptManager promptManager;

    /**
     * 列出所有 Prompt 配置
     */
    @GetMapping("/list")
    public Result<Map<String, PromptManager.PromptConfig>> listPrompts() {
        return Result.success(promptManager.listAll());
    }

    /**
     * 获取指定 Prompt 配置
     */
    @GetMapping("/{name}")
    public Result<PromptManager.PromptConfig> getPrompt(@PathVariable String name) {
        PromptManager.PromptConfig config = promptManager.getPrompt(name);
        if (config == null) {
            return Result.fail("Prompt not found: " + name);
        }
        return Result.success(config);
    }

    /**
     * 预览渲染后的 Prompt
     */
    @PostMapping("/{name}/preview")
    public Result<Map<String, String>> previewPrompt(
            @PathVariable String name,
            @RequestBody(required = false) Map<String, String> variables) {
        
        PromptManager.PromptConfig config = promptManager.getPrompt(name);
        if (config == null) {
            return Result.fail("Prompt not found: " + name);
        }

        String systemPrompt = promptManager.getFullPrompt(name, variables);
        String userPrompt = promptManager.getUserPrompt(name, variables);

        return Result.success(Map.of(
                "systemPrompt", systemPrompt != null ? systemPrompt : "",
                "userPrompt", userPrompt != null ? userPrompt : ""
        ));
    }

    /**
     * 热更新：重新加载所有 Prompt 配置
     * 修改 YAML 文件后调用此接口即可生效，无需重启服务
     */
    @PostMapping("/refresh")
    public Result<String> refreshPrompts() {
        promptManager.refresh();
        log.info("Prompts refreshed via API");
        return Result.success("Prompts refreshed successfully");
    }

    /**
     * 更新/创建 Prompt 配置
     * @param persist 是否持久化到文件（默认 true）
     */
    @PutMapping("/{name}")
    public Result<String> updatePrompt(
            @PathVariable String name,
            @RequestParam(defaultValue = "true") boolean persist,
            @RequestBody PromptManager.PromptConfig config) {
        if (persist) {
            promptManager.updatePromptAndPersist(name, config);
            log.info("Prompt updated and persisted via API: {}", name);
            return Result.success("Prompt updated and saved to file: " + name);
        } else {
            promptManager.updatePrompt(name, config);
            log.info("Prompt updated in memory via API: {}", name);
            return Result.success("Prompt updated in memory: " + name);
        }
    }

    /**
     * 快捷更新 System Prompt
     * @param persist 是否持久化到文件（默认 true）
     */
    @PutMapping("/{name}/system")
    public Result<String> updateSystemPrompt(
            @PathVariable String name,
            @RequestParam(defaultValue = "true") boolean persist,
            @RequestBody String systemPrompt) {
        if (persist) {
            promptManager.updateSystemPromptAndPersist(name, systemPrompt);
            log.info("System prompt updated and persisted via API: {}", name);
            return Result.success("System prompt updated and saved to file: " + name);
        } else {
            promptManager.updateSystemPrompt(name, systemPrompt);
            log.info("System prompt updated in memory via API: {}", name);
            return Result.success("System prompt updated in memory: " + name);
        }
    }

    /**
     * 删除 Prompt 配置
     * @param deleteFile 是否同时删除文件（默认 false）
     */
    @DeleteMapping("/{name}")
    public Result<String> deletePrompt(
            @PathVariable String name,
            @RequestParam(defaultValue = "false") boolean deleteFile) {
        if (deleteFile) {
            promptManager.deletePromptAndFile(name);
            log.info("Prompt and file deleted via API: {}", name);
            return Result.success("Prompt and file deleted: " + name);
        } else {
            promptManager.deletePrompt(name);
            log.info("Prompt deleted from memory via API: {}", name);
            return Result.success("Prompt deleted from memory: " + name);
        }
    }
}