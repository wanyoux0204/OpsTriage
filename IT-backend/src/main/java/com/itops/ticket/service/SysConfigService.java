package com.itops.ticket.service;

import com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper;
import com.itops.ticket.common.BizException;
import com.itops.ticket.common.ErrorCode;
import com.itops.ticket.entity.SysConfig;
import com.itops.ticket.mapper.SysConfigMapper;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Service;

import java.math.BigDecimal;
import java.time.LocalDateTime;
import java.util.Map;
import java.util.Set;

/** 配置项：分派映射、置信度阈值、SLA 时限；修改仅对新工单生效 */
@Service
@RequiredArgsConstructor
public class SysConfigService {

    private static final Set<String> QUEUE_CODES = Set.of("DESK_OPS", "NET_OPS", "LOGISTICS", "DUTY_QUEUE");

    private final SysConfigMapper mapper;

    public String get(String key, String defaultValue) {
        SysConfig config = mapper.selectOne(new LambdaQueryWrapper<SysConfig>()
                .eq(SysConfig::getConfigKey, key));
        return config == null ? defaultValue : config.getConfigValue();
    }

    public int getInt(String key, int defaultValue) {
        try {
            return Integer.parseInt(get(key, String.valueOf(defaultValue)));
        } catch (NumberFormatException e) {
            return defaultValue;
        }
    }

    public BigDecimal getDecimal(String key, BigDecimal defaultValue) {
        try {
            return new BigDecimal(get(key, defaultValue.toPlainString()));
        } catch (NumberFormatException e) {
            return defaultValue;
        }
    }

    /** 管理端读取全部配置项，供配置页表格展示（分组由前端按 key 前缀归并） */
    public java.util.List<Map<String, Object>> list() {
        java.util.List<Map<String, Object>> rows = new java.util.ArrayList<>();
        for (SysConfig config : mapper.selectList(new LambdaQueryWrapper<SysConfig>()
                .orderByAsc(SysConfig::getConfigKey))) {
            Map<String, Object> row = new java.util.LinkedHashMap<>();
            row.put("key", config.getConfigKey());
            row.put("value", config.getConfigValue());
            row.put("effectiveScope", config.getEffectiveScope());
            row.put("modifierId", config.getModifierId());
            row.put("updatedAt", config.getModifyTime() == null ? null : config.getModifyTime().toString());
            rows.add(row);
        }
        return rows;
    }

    public Map<String, Object> update(String key, String value, Long modifierId) {
        validate(key, value);
        SysConfig config = mapper.selectOne(new LambdaQueryWrapper<SysConfig>()
                .eq(SysConfig::getConfigKey, key));
        if (config == null) {
            // 后台配置页支持“新增配置项”，未知 key 直接落库；新键只对新工单生效
            config = new SysConfig();
            config.setConfigKey(key);
            config.setConfigValue(value);
            config.setEffectiveScope("NEW_TICKET");
            config.setModifierId(modifierId);
            config.setModifyTime(LocalDateTime.now());
            mapper.insert(config);
        } else {
            config.setConfigValue(value);
            config.setModifierId(modifierId);
            config.setModifyTime(LocalDateTime.now());
            mapper.updateById(config);
        }
        return Map.of("key", key, "value", value,
                "effectiveScope", config.getEffectiveScope(),
                "updatedAt", config.getModifyTime().toString());
    }

    private void validate(String key, String value) {
        if (key == null || key.isBlank()) {
            throw new BizException(ErrorCode.PARAM_INVALID, "配置键不能为空");
        }
        if ("CV_CONFIDENCE_THRESHOLD".equals(key)) {
            BigDecimal v = toDecimal(value);
            if (v.compareTo(BigDecimal.ZERO) < 0 || v.compareTo(BigDecimal.ONE) > 0) {
                throw new BizException(ErrorCode.PARAM_INVALID, "置信度阈值必须在 0-1 之间");
            }
        } else if (key.startsWith("SLA_") && key.endsWith("_MINUTES")) {
            int v = toInt(value);
            if (v <= 0 || v > 10080) {
                throw new BizException(ErrorCode.PARAM_INVALID, "SLA 时限必须在 1-10080 分钟之间");
            }
        } else if (key.startsWith("DISPATCH_RULE_") && !QUEUE_CODES.contains(value)) {
            throw new BizException(ErrorCode.PARAM_INVALID, "分派队列只能是 " + QUEUE_CODES);
        }
    }

    private BigDecimal toDecimal(String value) {
        try {
            return new BigDecimal(value);
        } catch (NumberFormatException e) {
            throw new BizException(ErrorCode.PARAM_INVALID, "配置值必须是数字");
        }
    }

    private int toInt(String value) {
        try {
            return Integer.parseInt(value);
        } catch (NumberFormatException e) {
            throw new BizException(ErrorCode.PARAM_INVALID, "配置值必须是整数");
        }
    }
}
