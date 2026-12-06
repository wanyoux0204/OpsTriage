package com.itops.ticket.dto;

import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Size;
import lombok.Data;

@Data
public class UserCreateRequest {

    @NotBlank(message = "账号不能为空")
    @Size(max = 32, message = "账号不能超过 32 个字符")
    private String account;

    @NotBlank(message = "姓名不能为空")
    @Size(max = 32, message = "姓名不能超过 32 个字符")
    private String realName;

    @Size(max = 32, message = "工号不能超过 32 个字符")
    private String employeeNo;

    @Size(max = 64, message = "部门不能超过 64 个字符")
    private String dept;

    /** REPORTER/HANDLER/ADMIN */
    @NotBlank(message = "角色不能为空")
    private String role;

    /** ACTIVE/DISABLED，缺省 ACTIVE */
    private String status;

    /** 初始密码，缺省 123456 */
    private String password;
}
