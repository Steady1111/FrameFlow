package com.voicenexus.ai.prompt;

import lombok.Data;
import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.core.io.Resource;
import org.springframework.core.io.support.PathMatchingResourcePatternResolver;
import org.springframework.stereotype.Component;
import org.yaml.snakeyaml.Yaml;

import jakarta.annotation.PostConstruct;
import java.io.File;
import java.io.FileWriter;
import java.io.InputStream;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.Paths;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * Prompt 管理器
 * 从 YAML 配置文件加载 Prompt，支持热更新
 */
@Slf4j
@Component
public class PromptManager {

    private static final Pattern VARIABLE_PATTERN = Pattern.compile("\\{\\{(\\w+)}}");

    @Value("${ai.prompt.path:classpath:prompts/*.yml}")
    private String promptPath;

    @Value("${ai.prompt.persist-path:}")
    private String persistPath;

    /**
     * Prompt 配置缓存：name -> PromptConfig
     */
    private final Map<String, PromptConfig> promptCache = new ConcurrentHashMap<>();

    @PostConstruct
    public void init() {
        loadAllPrompts();
    }

    /**
     * 加载所有 Prompt 配置
     */
    public void loadAllPrompts() {
        try {
            PathMatchingResourcePatternResolver resolver = new PathMatchingResourcePatternResolver();
            Resource[] resources = resolver.getResources(promptPath);

            Yaml yaml = new Yaml();
            for (Resource resource : resources) {
                try (InputStream is = resource.getInputStream()) {
                    Map<String, Object> data = yaml.load(is);
                    PromptConfig config = parseConfig(data);
                    promptCache.put(config.getName(), config);
                    log.info("Loaded prompt: {} (v{})", config.getName(), config.getVersion());
                }
            }
            log.info("Total prompts loaded: {}", promptCache.size());
        } catch (Exception e) {
            log.error("Failed to load prompts", e);
        }
    }

    /**
     * 获取 Prompt 配置
     */
    public PromptConfig getPrompt(String name) {
        return promptCache.get(name);
    }

    /**
     * 获取渲染后的 System Prompt
     */
    public String getSystemPrompt(String name) {
        PromptConfig config = promptCache.get(name);
        return config != null ? config.getSystemPrompt() : null;
    }

    /**
     * 获取渲染后的 User Prompt（变量替换）
     */
    public String getUserPrompt(String name, Map<String, String> variables) {
        PromptConfig config = promptCache.get(name);
        if (config == null) {
            return null;
        }
        return replaceVariables(config.getUserPromptTemplate(), variables);
    }

    /**
     * 获取完整 Prompt（System + User）
     */
    public String getFullPrompt(String name, Map<String, String> variables) {
        PromptConfig config = promptCache.get(name);
        if (config == null) {
            return null;
        }

        StringBuilder sb = new StringBuilder();

        // System Prompt
        if (config.getSystemPrompt() != null) {
            sb.append(config.getSystemPrompt());
        }

        // Few-shot 示例
        if (config.getFewShotExamples() != null) {
            sb.append("\n\n### 示例\n").append(config.getFewShotExamples());
        }

        // 输出约束
        if (config.getOutputConstraint() != null) {
            sb.append("\n\n### 输出要求\n").append(config.getOutputConstraint());
        }

        return sb.toString();
    }

    /**
     * 刷新 Prompt 缓存（热更新）
     */
    public void refresh() {
        promptCache.clear();
        loadAllPrompts();
        log.info("Prompt cache refreshed");
    }

    /**
     * 列出所有已加载的 Prompt
     */
    public Map<String, PromptConfig> listAll() {
        return Map.copyOf(promptCache);
    }

    /**
     * 更新 Prompt 配置（内存更新）
     */
    public void updatePrompt(String name, PromptConfig config) {
        config.setName(name);
        promptCache.put(name, config);
        log.info("Prompt updated in memory: {}", name);
    }

    /**
     * 更新 Prompt 配置并持久化到文件
     */
    public void updatePromptAndPersist(String name, PromptConfig config) {
        config.setName(name);
        promptCache.put(name, config);
        saveToFile(name, config);
        log.info("Prompt updated and persisted: {}", name);
    }

    /**
     * 更新 System Prompt（快捷方法）
     */
    public void updateSystemPrompt(String name, String systemPrompt) {
        PromptConfig config = promptCache.get(name);
        if (config != null) {
            config.setSystemPrompt(systemPrompt);
            log.info("System prompt updated for: {}", name);
        } else {
            // 新建配置
            config = new PromptConfig();
            config.setName(name);
            config.setSystemPrompt(systemPrompt);
            config.setVersion("1.0");
            promptCache.put(name, config);
            log.info("New prompt created: {}", name);
        }
    }

    /**
     * 更新 System Prompt 并持久化
     */
    public void updateSystemPromptAndPersist(String name, String systemPrompt) {
        updateSystemPrompt(name, systemPrompt);
        PromptConfig config = promptCache.get(name);
        if (config != null) {
            saveToFile(name, config);
        }
    }

    /**
     * 删除 Prompt 配置
     */
    public void deletePrompt(String name) {
        promptCache.remove(name);
        log.info("Prompt deleted from memory: {}", name);
    }

    /**
     * 删除 Prompt 配置并删除文件
     */
    public void deletePromptAndFile(String name) {
        promptCache.remove(name);
        deleteFile(name);
        log.info("Prompt deleted: {}", name);
    }

    /**
     * 保存配置到 YAML 文件
     */
    private void saveToFile(String name, PromptConfig config) {
        try {
            Path filePath = getPromptFilePath(name);
            if (filePath == null) {
                log.warn("Cannot determine file path for prompt: {}", name);
                return;
            }

            // 确保目录存在
            Files.createDirectories(filePath.getParent());

            // 构建 YAML 内容
            Map<String, Object> yamlMap = buildYamlMap(config);

            // 写入文件
            Yaml yaml = new Yaml();
            try (FileWriter writer = new FileWriter(filePath.toFile())) {
                writer.write("# Prompt 配置文件 - 由 API 自动生成\n");
                writer.write("# 修改时间: " + java.time.LocalDateTime.now() + "\n\n");
                yaml.dump(yamlMap, writer);
            }

            log.info("Prompt saved to file: {}", filePath);
        } catch (Exception e) {
            log.error("Failed to save prompt to file: {}", name, e);
        }
    }

    /**
     * 删除 Prompt 文件
     */
    private void deleteFile(String name) {
        try {
            Path filePath = getPromptFilePath(name);
            if (filePath != null && Files.exists(filePath)) {
                Files.delete(filePath);
                log.info("Prompt file deleted: {}", filePath);
            }
        } catch (Exception e) {
            log.error("Failed to delete prompt file: {}", name, e);
        }
    }

    /**
     * 获取 Prompt 文件路径
     */
    private Path getPromptFilePath(String name) {
        // 优先使用配置的持久化路径
        if (persistPath != null && !persistPath.isEmpty()) {
            return Paths.get(persistPath, name + ".yml");
        }

        // 尝试获取 classpath 对应的文件系统路径
        try {
            // 获取当前工作目录下的 resources/prompts
            Path resourcePath = Paths.get("src/main/resources/prompts");
            if (Files.exists(resourcePath)) {
                return resourcePath.resolve(name + ".yml");
            }

            // 获取 classpath 资源目录
            String classPath = getClass().getClassLoader().getResource("prompts")
                    .toURI().getPath();
            if (classPath != null) {
                return Paths.get(classPath, name + ".yml");
            }
        } catch (Exception e) {
            log.debug("Cannot resolve classpath: {}", e.getMessage());
        }

        // 默认使用当前目录
        Path defaultPath = Paths.get("prompts");
        try {
            Files.createDirectories(defaultPath);
        } catch (Exception e) {
            log.error("Failed to create prompts directory", e);
        }
        return defaultPath.resolve(name + ".yml");
    }

    /**
     * 构建 YAML Map
     */
    private Map<String, Object> buildYamlMap(PromptConfig config) {
        Map<String, Object> map = new LinkedHashMap<>();
        map.put("name", config.getName());
        map.put("version", config.getVersion() != null ? config.getVersion() : "1.0");
        
        if (config.getDescription() != null) {
            map.put("description", config.getDescription());
        }
        if (config.getSystemPrompt() != null) {
            map.put("system_prompt", config.getSystemPrompt());
        }
        if (config.getUserPromptTemplate() != null) {
            map.put("user_prompt_template", config.getUserPromptTemplate());
        }
        if (config.getOutputConstraint() != null) {
            map.put("output_constraint", config.getOutputConstraint());
        }
        if (config.getFewShotExamples() != null) {
            map.put("few_shot_examples", config.getFewShotExamples());
        }
        
        if (config.getParameters() != null) {
            Map<String, Object> params = new LinkedHashMap<>();
            params.put("temperature", config.getParameters().getTemperature());
            params.put("top_p", config.getParameters().getTopP());
            params.put("max_tokens", config.getParameters().getMaxTokens());
            map.put("parameters", params);
        }
        
        return map;
    }

    /**
     * 变量替换
     */
    private String replaceVariables(String template, Map<String, String> variables) {
        if (template == null || variables == null) {
            return template;
        }

        Matcher matcher = VARIABLE_PATTERN.matcher(template);
        StringBuilder result = new StringBuilder();

        while (matcher.find()) {
            String varName = matcher.group(1);
            String replacement = variables.getOrDefault(varName, "");
            matcher.appendReplacement(result, Matcher.quoteReplacement(replacement));
        }
        matcher.appendTail(result);

        return result.toString();
    }

    /**
     * 解析 YAML 配置
     */
    @SuppressWarnings("unchecked")
    private PromptConfig parseConfig(Map<String, Object> data) {
        PromptConfig config = new PromptConfig();
        config.setName((String) data.get("name"));
        config.setVersion((String) data.get("version"));
        config.setDescription((String) data.get("description"));
        config.setSystemPrompt((String) data.get("system_prompt"));
        config.setUserPromptTemplate((String) data.get("user_prompt_template"));
        config.setOutputConstraint((String) data.get("output_constraint"));
        config.setFewShotExamples((String) data.get("few_shot_examples"));

        Map<String, Object> params = (Map<String, Object>) data.get("parameters");
        if (params != null) {
            PromptConfig.Parameters parameters = new PromptConfig.Parameters();
            parameters.setTemperature(getDouble(params, "temperature", 0.7));
            parameters.setTopP(getDouble(params, "top_p", 0.9));
            parameters.setMaxTokens(getInteger(params, "max_tokens", 1024));
            config.setParameters(parameters);
        }

        return config;
    }

    private Double getDouble(Map<String, Object> map, String key, double defaultValue) {
        Object value = map.get(key);
        if (value instanceof Number) {
            return ((Number) value).doubleValue();
        }
        return defaultValue;
    }

    private Integer getInteger(Map<String, Object> map, String key, int defaultValue) {
        Object value = map.get(key);
        if (value instanceof Number) {
            return ((Number) value).intValue();
        }
        return defaultValue;
    }

    /**
     * Prompt 配置
     */
    @Data
    public static class PromptConfig {
        private String name;
        private String version;
        private String description;
        private String systemPrompt;
        private String userPromptTemplate;
        private String outputConstraint;
        private String fewShotExamples;
        private Parameters parameters;

        @Data
        public static class Parameters {
            private Double temperature;
            private Double topP;
            private Integer maxTokens;
        }
    }
}