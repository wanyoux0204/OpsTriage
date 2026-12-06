package com.itops.ticket.common;

import lombok.Getter;

/** 错误码表（与概要设计 5.4 一致） */
@Getter
public enum ErrorCode {

    SUCCESS(0, "成功"),
    PARAM_INVALID(1001, "参数校验失败"),
    FILE_INVALID(1002, "文件类型或大小不合法"),
    DUPLICATE_TICKET(1003, "疑似重复工单"),
    AI_UNAVAILABLE(2001, "识别服务不可用"),
    LOW_CONFIDENCE(2002, "置信度低于阈值"),
    STATE_TRANSITION_INVALID(3001, "状态流转非法"),
    RETURN_LIMIT_EXCEEDED(3002, "退回次数已达上限"),
    FORBIDDEN(4001, "无权限或越权访问"),
    UNAUTHORIZED(4003, "未登录或登录已过期"),
    ACCOUNT_DISABLED(4002, "账号已停用"),
    INTERNAL_ERROR(5001, "服务内部错误");

    private final int code;
    private final String defaultMessage;

    ErrorCode(int code, String defaultMessage) {
        this.code = code;
        this.defaultMessage = defaultMessage;
    }
}
