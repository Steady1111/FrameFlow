package com.voicenexus.ai.fallback;

import lombok.extern.slf4j.Slf4j;
import org.springframework.stereotype.Service;

import java.util.*;
import java.util.concurrent.ConcurrentHashMap;

/**
 * 兜底话术服务
 * 当 AI 服务不可用时，提供预设的兜底回复
 */
@Slf4j
@Service
public class FallbackService {

    /**
     * 兜底话术库：场景 -> 话术列表
     */
    private final Map<String, List<String>> fallbackScripts = new ConcurrentHashMap<>();

    /**
     * 随机数生成器
     */
    private final Random random = new Random();

    public FallbackService() {
        initDefaultScripts();
    }

    /**
     * 初始化默认兜底话术
     */
    private void initDefaultScripts() {
        // 通用兜底
        fallbackScripts.put("default", Arrays.asList(
                "抱歉，我没有完全理解您的问题，能否请您换个方式描述一下？",
                "不好意思，我这边信号不太好，您能再说一遍吗？",
                "抱歉让您久等了，您的问题我已记录，稍后会有专人联系您。",
                "您好，您的问题我已经收到了，请稍等我为您查询一下。"
        ));

        // 系统繁忙
        fallbackScripts.put("busy", Arrays.asList(
                "当前咨询人数较多，请您稍等片刻。",
                "系统正在处理中，请您耐心等待。",
                "抱歉让您等待了，我们会尽快为您处理。"
        ));

        // 超时兜底
        fallbackScripts.put("timeout", Arrays.asList(
                "抱歉，系统响应较慢，请您稍后再试。",
                "网络好像有点问题，我重新为您查询一下。",
                "请稍等，正在为您加载信息..."
        ));

        // 未识别意图
        fallbackScripts.put("unknown_intent", Arrays.asList(
                "您说的是关于什么问题呢？可以详细描述一下吗？",
                "抱歉，我不太确定您的需求，能具体说说吗？",
                "请问您是想咨询产品信息，还是有其他问题需要帮助？"
        ));

        // 信息确认
        fallbackScripts.put("confirm", Arrays.asList(
                "好的，请问您的联系方式是多少呢？方便我们后续跟进。",
                "收到，请问怎么称呼您呢？",
                "了解了，请问您方便留下电话号码吗？"
        ));

        // 结束语
        fallbackScripts.put("goodbye", Arrays.asList(
                "好的，感谢您的咨询，祝您生活愉快！",
                "非常感谢您的来电，期待下次为您服务！",
                "再见，如有问题随时联系我们！"
        ));

        // 无法回答
        fallbackScripts.put("cannot_answer", Arrays.asList(
                "抱歉，这个问题我暂时无法回答，建议您联系人工客服获取帮助。",
                "您的问题比较专业，我帮您转接人工客服好吗？",
                "这个问题我需要进一步确认，稍后会有专人联系您。"
        ));

        // 产品咨询
        fallbackScripts.put("product_consult", Arrays.asList(
                "关于产品详情，您可以在我们官网查看，或者我帮您转接专业顾问。",
                "您对哪款产品感兴趣呢？我可以为您详细介绍。",
                "我们有多款产品可供选择，请问您主要关注哪方面功能呢？"
        ));

        // 价格咨询
        fallbackScripts.put("price", Arrays.asList(
                "关于价格问题，我需要了解您的具体需求后才能给出准确报价。",
                "我们有多种套餐可选，请问您的预算范围是多少呢？",
                "产品价格根据配置不同会有所差异，我帮您转接销售顾问详细了解。"
        ));

        log.info("Fallback scripts initialized, total scenarios: {}", fallbackScripts.size());
    }

    /**
     * 获取兜底回复
     */
    public String getFallback(String scenario) {
        List<String> scripts = fallbackScripts.getOrDefault(scenario, fallbackScripts.get("default"));
        if (scripts == null || scripts.isEmpty()) {
            return "抱歉，请稍后再试。";
        }
        return scripts.get(random.nextInt(scripts.size()));
    }

    /**
     * 获取默认兜底回复
     */
    public String getDefaultFallback() {
        return getFallback("default");
    }

    /**
     * 获取超时兜底回复
     */
    public String getTimeoutFallback() {
        return getFallback("timeout");
    }

    /**
     * 获取系统繁忙兜底回复
     */
    public String getBusyFallback() {
        return getFallback("busy");
    }

    /**
     * 添加自定义兜底话术
     */
    public void addFallbackScripts(String scenario, List<String> scripts) {
        fallbackScripts.put(scenario, new ArrayList<>(scripts));
        log.info("Added fallback scripts for scenario: {}, count: {}", scenario, scripts.size());
    }

    /**
     * 根据意图获取兜底回复
     */
    public String getFallbackByIntent(String intent) {
        return switch (intent) {
            case "consult", "product" -> getFallback("product_consult");
            case "price" -> getFallback("price");
            case "goodbye", "bye" -> getFallback("goodbye");
            default -> getFallback("default");
        };
    }

    /**
     * 获取反问话术（用于信息不完整时）
     */
    public String getProbeQuestion(String missingField) {
        return switch (missingField) {
            case "phone" -> "方便留下您的联系电话吗？";
            case "name" -> "请问怎么称呼您呢？";
            case "product" -> "请问您对哪款产品感兴趣呢？";
            case "address" -> "请问您的收货地址是哪里呢？";
            default -> "能否提供更多信息呢？";
        };
    }
}