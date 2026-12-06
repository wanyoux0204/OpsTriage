package com.itops.ticket.dto;

import jakarta.validation.constraints.NotBlank;
import lombok.Data;

@Data
public class LoginRequest {

    @NotBlank(message = "账号不能为空")
    private String username;

    @NotBlank(message = "密码不能为空")
    private String password;

    /** 登录页选择的工作台角色，REPORTER/HANDLER/ADMIN；不传则按账号真实角色登录 */
    private String role;
}
