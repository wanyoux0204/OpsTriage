package com.itops.ticket.controller;

import com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper;
import com.baomidou.mybatisplus.extension.plugins.pagination.Page;
import com.itops.ticket.common.BizException;
import com.itops.ticket.common.ErrorCode;
import com.itops.ticket.common.PageResult;
import com.itops.ticket.common.Result;
import com.itops.ticket.common.UserContext;
import com.itops.ticket.entity.OperationLog;
import com.itops.ticket.entity.SysUser;
import com.itops.ticket.mapper.OperationLogMapper;
import lombok.RequiredArgsConstructor;
import org.springframework.format.annotation.DateTimeFormat;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import java.time.LocalDateTime;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

@RestController
@RequestMapping("/api/log")
@RequiredArgsConstructor
public class LogController {

    private final OperationLogMapper logMapper;
    private final com.itops.ticket.mapper.SysUserMapper userMapper;

    /**
     * 筛选下拉的可选值：直接从库里取 distinct，避免前端硬编码的枚举和真实 actionType 对不上
     * （曾经前端写死 DISPATCH/NOTIFY，后端实际写的是 AUTO_DISPATCH/USER_CHANGE，选了永远查不到数据）
     */
    @GetMapping("/options")
    public Result<Map<String, Object>> options() {
        SysUser user = UserContext.require();
        if (!"ADMIN".equals(user.getRole())) {
            throw new BizException(ErrorCode.FORBIDDEN, "仅管理员可查看操作日志");
        }
        List<Map<String, Object>> actions = logMapper.selectObjs(
                new LambdaQueryWrapper<OperationLog>()
                        .select(OperationLog::getActionType)
                        .groupBy(OperationLog::getActionType)
                        .orderByAsc(OperationLog::getActionType)).stream()
                .filter(java.util.Objects::nonNull)
                .map(v -> {
                    Map<String, Object> m = new LinkedHashMap<>();
                    m.put("value", String.valueOf(v));
                    m.put("label", String.valueOf(v));
                    return m;
                }).toList();
        List<Map<String, Object>> objectTypes = logMapper.selectObjs(
                new LambdaQueryWrapper<OperationLog>()
                        .select(OperationLog::getObjectType)
                        .groupBy(OperationLog::getObjectType)
                        .orderByAsc(OperationLog::getObjectType)).stream()
                .filter(java.util.Objects::nonNull)
                .map(v -> {
                    Map<String, Object> m = new LinkedHashMap<>();
                    m.put("value", String.valueOf(v));
                    m.put("label", String.valueOf(v));
                    return m;
                }).toList();
        Map<String, Object> data = new LinkedHashMap<>();
        data.put("actions", actions);
        data.put("objectTypes", objectTypes);
        return Result.ok(data);
    }

    /** P1-R12 操作日志查询，仅管理员 */
    @GetMapping
    public Result<PageResult<Map<String, Object>>> list(
            @RequestParam(defaultValue = "1") long page,
            @RequestParam(defaultValue = "10") long size,
            @RequestParam(required = false) Long operator,
            @RequestParam(required = false) String objectType,
            @RequestParam(required = false) String action,
            @RequestParam(required = false) @DateTimeFormat(iso = DateTimeFormat.ISO.DATE_TIME) LocalDateTime from,
            @RequestParam(required = false) @DateTimeFormat(iso = DateTimeFormat.ISO.DATE_TIME) LocalDateTime to) {
        SysUser user = UserContext.require();
        if (!"ADMIN".equals(user.getRole())) {
            throw new BizException(ErrorCode.FORBIDDEN, "仅管理员可查看操作日志");
        }
        Page<OperationLog> pager = new Page<>(Math.max(page, 1), Math.min(Math.max(size, 1), 200));
        LambdaQueryWrapper<OperationLog> wrapper = new LambdaQueryWrapper<OperationLog>()
                .eq(operator != null, OperationLog::getOperatorId, operator)
                .eq(objectType != null && !objectType.isBlank(), OperationLog::getObjectType, objectType)
                .eq(action != null && !action.isBlank(), OperationLog::getActionType, action)
                .ge(from != null, OperationLog::getCreateTime, from)
                .le(to != null, OperationLog::getCreateTime, to)
                .orderByDesc(OperationLog::getCreateTime);
        Page<OperationLog> raw = logMapper.selectPage(pager, wrapper);
        List<Map<String, Object>> records = new ArrayList<>();
        for (OperationLog l : raw.getRecords()) {
            Map<String, Object> item = new LinkedHashMap<>();
            String operatorName = null;
            if (l.getOperatorId() != null) {
                SysUser op = userMapper.selectById(l.getOperatorId());
                operatorName = op == null ? null : op.getRealName();
            }
            item.put("time", l.getCreateTime() == null ? null
                    : l.getCreateTime().atZone(java.time.ZoneId.systemDefault()).toOffsetDateTime().toString());
            item.put("operatorId", l.getOperatorId());
            item.put("operator", operatorName);
            item.put("action", l.getActionType());
            item.put("objectType", l.getObjectType());
            item.put("objectId", l.getObjectId());
            item.put("before", l.getBeforeValue());
            item.put("after", l.getAfterValue());
            item.put("ip", l.getIp());
            records.add(item);
        }
        PageResult<Map<String, Object>> result = new PageResult<>();
        result.setTotal(raw.getTotal());
        result.setPage(raw.getCurrent());
        result.setSize(raw.getSize());
        result.setRecords(records);
        return Result.ok(result);
    }
}
