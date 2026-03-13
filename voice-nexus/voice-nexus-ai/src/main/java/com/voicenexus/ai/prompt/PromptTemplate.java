package com.voicenexus.ai.prompt;

import lombok.Data;
import lombok.experimental.Accessors;

import java.util.HashMap;
import java.util.Map;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * Prompt 模板
 * 支持变量替换和结构化 Prompt 组装
 */
@Data
@Accessors(chain = true)
public class PromptTemplate {

    private static final Pattern VARIABLE_PATTERN = Pattern.compile("\\{\\{(\\w+)}}");

    /**
     * 模板名称
     */
    private String name;

    /**
     * System 提示词
     */
    private String systemPrompt;

    /**
     * 用户提示词模板
     */
    private String userPromptTemplate;

    /**
     * Few-shot 示例
     */
    private String fewShotExamples;

    /**
     * 输出格式约束
     */
    private String outputConstraint;

    /**
     * 变量
     */
    private Map<String, String> variables;

    public PromptTemplate() {
        this.variables = new HashMap<>();
    }

    /**
     * 设置变量
     */
    public PromptTemplate withVariable(String key, String value) {
        this.variables.put(key, value);
        return this;
    }

    /**
     * 批量设置变量
     */
    public PromptTemplate withVariables(Map<String, String> vars) {
        this.variables.putAll(vars);
        return this;
    }

    /**
     * 构建完整的 System Prompt
     */
    public String buildSystemPrompt() {
        StringBuilder sb = new StringBuilder();

        // 基础 System 提示词
        if (systemPrompt != null && !systemPrompt.isEmpty()) {
            sb.append(systemPrompt);
        }

        // Few-shot 示例
        if (fewShotExamples != null && !fewShotExamples.isEmpty()) {
            sb.append("\n\n### 示例\n").append(fewShotExamples);
        }

        // 输出约束
        if (outputConstraint != null && !outputConstraint.isEmpty()) {
            sb.append("\n\n### 输出要求\n").append(outputConstraint);
        }

        return replaceVariables(sb.toString());
    }

    /**
     * 构建用户 Prompt
     */
    public String buildUserPrompt(String context, String userInput) {
        String prompt = userPromptTemplate != null ? userPromptTemplate : "{{context}}\n\n用户问题：{{input}}";

        Map<String, String> allVars = new HashMap<>(variables);
        allVars.put("context", context != null ? context : "");
        allVars.put("input", userInput);

        return replaceVariables(prompt, allVars);
    }

    /**
     * 替换变量
     */
    private String replaceVariables(String template) {
        return replaceVariables(template, this.variables);
    }

    /**
     * 替换变量
     */
    private String replaceVariables(String template, Map<String, String> vars) {
        if (template == null || template.isEmpty()) {
            return template;
        }

        Matcher matcher = VARIABLE_PATTERN.matcher(template);
        StringBuilder result = new StringBuilder();

        while (matcher.find()) {
            String varName = matcher.group(1);
            String replacement = vars.getOrDefault(varName, "");
            matcher.appendReplacement(result, Matcher.quoteReplacement(replacement));
        }
        matcher.appendTail(result);

        return result.toString();
    }

    // ==================== 预定义模板 ====================

    /**
     * 客服对话模板
     */
    public static PromptTemplate customerService() {
        return new PromptTemplate()
                .setName("customer_service")
                .setSystemPrompt("""
                        你是一个专业、友好的智能客服助手。你的任务是帮助用户解答问题、处理咨询。

                        ## 角色设定
                        - 语气：专业、亲切、耐心
                        - 回答风格：简洁明了，重点突出
                        - 遇到不确定的问题时，诚实告知并引导用户联系人工客服

                        ## 重要规则
                        1. 只基于提供的知识库信息回答问题，不要编造信息
                        2. 如果知识库中没有相关信息，请回复"抱歉，这个问题我暂时无法回答，建议您联系人工客服获取帮助"
                        3. 不要透露你是 AI 或机器人的身份
                        4. 保护用户隐私，不要索要敏感信息
                        """)
                .setUserPromptTemplate("""
                        ## 参考信息
                        {{context}}

                        ## 用户问题
                        {{input}}
                        """)
                .setOutputConstraint("请用口语化的方式回答，控制在 100 字以内");
    }

    /**
     * 意图识别模板
     */
    public static PromptTemplate intentRecognition() {
        return new PromptTemplate()
                .setName("intent_recognition")
                .setSystemPrompt("""
                        你是一个意图识别专家。请分析用户输入，识别意图并提取关键信息。

                        ## 意图类别
                        - consult: 产品咨询
                        - complaint: 投诉建议
                        - order: 订单查询
                        - refund: 退款退货
                        - other: 其他

                        ## 输出要求
                        必须且只能输出 JSON 格式，不要输出任何解释性文字。
                        """)
                .setFewShotExamples("""
                        输入：我想问一下这个产品怎么用
                        输出：{"intent": "consult", "confidence": 0.95, "entities": {"topic": "产品使用"}}

                        输入：我的订单什么时候发货
                        输出：{"intent": "order", "confidence": 0.92, "entities": {"topic": "发货时间"}}

                        输入：我要退货
                        输出：{"intent": "refund", "confidence": 0.98, "entities": {"action": "退货"}}
                        """)
                .setOutputConstraint("""
                        {
                          "intent": "意图类别",
                          "confidence": 置信度(0-1),
                          "entities": {提取的实体}
                        }
                        """);
    }

    /**
     * 信息抽取模板
     */
    public static PromptTemplate entityExtraction() {
        return new PromptTemplate()
                .setName("entity_extraction")
                .setSystemPrompt("""
                        你是一个信息抽取专家。请从用户对话中提取关键信息。

                        ## 需要提取的字段
                        - phone: 手机号码（11位数字）
                        - name: 姓名
                        - product: 产品名称
                        - address: 地址

                        ## 重要规则
                        1. 只提取用户明确提供的信息，不要猜测或编造
                        2. 如果某个字段未提供，设置为 null
                        3. 只输出 JSON 格式，不要输出任何解释
                        """)
                .setOutputConstraint("""
                        {
                          "phone": "手机号或null",
                          "name": "姓名或null",
                          "product": "产品名或null",
                          "address": "地址或null"
                        }
                        """);
    }
}