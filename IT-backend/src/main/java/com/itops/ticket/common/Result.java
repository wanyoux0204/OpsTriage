package com.itops.ticket.common;

import com.fasterxml.jackson.annotation.JsonPropertyOrder;
import lombok.Data;

/** 统一响应结构：code + errCode + message + data + requestId（字段顺序与概要设计 5.3 一致） */
@Data
@JsonPropertyOrder({"code", "errCode", "message", "data", "requestId"})
public class Result<T> {

    private int code;
    private String errCode;
    private String message;
    private T data;
    private String requestId;

    public static <T> Result<T> ok(T data) {
        return build(ErrorCode.SUCCESS, "ok", data);
    }

    public static <T> Result<T> ok() {
        return ok(null);
    }

    public static <T> Result<T> fail(ErrorCode errorCode) {
        return build(errorCode, errorCode.getDefaultMessage(), null);
    }

    public static <T> Result<T> fail(ErrorCode errorCode, String message) {
        return build(errorCode, message, null);
    }

    public static <T> Result<T> fail(ErrorCode errorCode, String message, T data) {
        return build(errorCode, message, data);
    }

    private static <T> Result<T> build(ErrorCode errorCode, String message, T data) {
        Result<T> r = new Result<>();
        r.code = errorCode.getCode();
        r.errCode = errorCode.name();
        r.message = message;
        r.data = data;
        r.requestId = RequestIdHolder.current();
        return r;
    }
}
