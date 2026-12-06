package com.itops.ticket.service;

import com.itops.ticket.entity.OperationLog;
import com.itops.ticket.mapper.OperationLogMapper;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Service;
import org.springframework.web.context.request.RequestContextHolder;
import org.springframework.web.context.request.ServletRequestAttributes;

import java.time.LocalDateTime;

/** 操作日志：只增不改不删 */
@Service
@RequiredArgsConstructor
public class LogService {

    private final OperationLogMapper logMapper;

    public Long write(Long operatorId, String actionType, String objectType, String objectId,
                      String before, String after) {
        OperationLog log = new OperationLog();
        log.setOperatorId(operatorId);
        log.setActionType(actionType);
        log.setObjectType(objectType);
        log.setObjectId(objectId);
        log.setBeforeValue(before);
        log.setAfterValue(after);
        log.setIp(currentIp());
        log.setCreateTime(LocalDateTime.now());
        logMapper.insert(log);
        return log.getId();
    }

    private String currentIp() {
        ServletRequestAttributes attrs = (ServletRequestAttributes) RequestContextHolder.getRequestAttributes();
        if (attrs == null) {
            return null;
        }
        String forwarded = attrs.getRequest().getHeader("X-Forwarded-For");
        if (forwarded != null && !forwarded.isBlank()) {
            return forwarded.split(",")[0].trim();
        }
        return attrs.getRequest().getRemoteAddr();
    }
}
