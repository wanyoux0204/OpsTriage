package com.itops.ticket.common;

import lombok.extern.slf4j.Slf4j;
import org.springframework.http.ResponseEntity;
import org.springframework.http.converter.HttpMessageNotReadableException;
import org.springframework.validation.FieldError;
import org.springframework.web.bind.MethodArgumentNotValidException;
import org.springframework.web.bind.MissingServletRequestParameterException;
import org.springframework.web.bind.annotation.ExceptionHandler;
import org.springframework.web.bind.annotation.RestControllerAdvice;
import org.springframework.web.multipart.MaxUploadSizeExceededException;

import java.util.stream.Collectors;

/** 统一异常处理：把异常转成结构化 Result，并带上 requestId */
@Slf4j
@RestControllerAdvice
public class GlobalExceptionHandler {

    @ExceptionHandler(MethodArgumentNotValidException.class)
    public Result<?> handleValid(MethodArgumentNotValidException e) {
        String msg = e.getBindingResult().getFieldErrors().stream()
                .map(FieldError::getDefaultMessage)
                .collect(Collectors.joining("；"));
        return Result.fail(ErrorCode.PARAM_INVALID, msg);
    }

    @ExceptionHandler({MissingServletRequestParameterException.class, HttpMessageNotReadableException.class,
            IllegalArgumentException.class})
    public Result<?> handleBadRequest(Exception e) {
        return Result.fail(ErrorCode.PARAM_INVALID, "请求参数不合法");
    }

    @ExceptionHandler(MaxUploadSizeExceededException.class)
    public Result<?> handleSize(MaxUploadSizeExceededException e) {
        return Result.fail(ErrorCode.FILE_INVALID, "文件超过 5MB，请压缩后重试");
    }

    /** 唯一键冲突属于并发写冲突，不该当成 5001 内部错误抛给前端 */
    @ExceptionHandler(org.springframework.dao.DataIntegrityViolationException.class)
    public Result<?> handleConflict(org.springframework.dao.DataIntegrityViolationException e) {
        log.warn("数据完整性冲突 requestId={}：{}", RequestIdHolder.current(), e.getMostSpecificCause().getMessage());
        return Result.fail(ErrorCode.PARAM_INVALID, "数据冲突，请刷新后重试");
    }

    @ExceptionHandler(BizException.class)
    public ResponseEntity<Result<?>> handleBiz(BizException e) {
        // 未登录/会话过期返 401，前端据此清会话回登录页；普通越权返 403
        int status = switch (e.getErrorCode()) {
            case UNAUTHORIZED -> 401;
            case FORBIDDEN -> 403;
            default -> 200;
        };
        return ResponseEntity.status(status).body(Result.fail(e.getErrorCode(), e.getMessage()));
    }

    @ExceptionHandler(Exception.class)
    public Result<?> handleAll(Exception e) {
        String requestId = RequestIdHolder.current();
        log.error("未捕获异常 requestId={}", requestId, e);
        return Result.fail(ErrorCode.INTERNAL_ERROR, "系统繁忙，请稍后重试（错误号 " + requestId + "）");
    }
}
