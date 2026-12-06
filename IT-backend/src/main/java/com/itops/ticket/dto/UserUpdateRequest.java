package com.itops.ticket.dto;

import jakarta.validation.constraints.NotNull;
import lombok.Data;

@Data
public class UserUpdateRequest {

    @NotNull(message = "用户 ID 不能为空")
    private Long userId;

    private String dept;

    /** REPORTER/HANDLER/ADMIN */
    private String role;

    /** ACTIVE/DISABLED */
    private String status;

    /** 操作原因，写入操作日志 */
    private String reason;
}
