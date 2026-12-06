package com.itops.ticket.controller;

import com.itops.ticket.common.BizException;
import com.itops.ticket.common.ErrorCode;
import com.itops.ticket.common.Result;
import com.itops.ticket.common.UserContext;
import com.itops.ticket.dto.ConfigRequest;
import com.itops.ticket.entity.SysUser;
import com.itops.ticket.service.LogService;
import com.itops.ticket.service.SysConfigService;
import jakarta.validation.Valid;
import lombok.RequiredArgsConstructor;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PutMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

import java.util.List;
import java.util.Map;

@RestController
@RequestMapping("/api/config")
@RequiredArgsConstructor
public class ConfigController {

    private final SysConfigService configService;
    private final LogService logService;

    /** 管理端读取配置项（配置页表格用）。设计 5.2 只列了 PUT，这里补一条只读入口 */
    @GetMapping
    public Result<List<Map<String, Object>>> list() {
        SysUser user = UserContext.require();
        if (!"ADMIN".equals(user.getRole())) {
            throw new BizException(ErrorCode.FORBIDDEN, "仅管理员可查看配置");
        }
        return Result.ok(configService.list());
    }

    /** P1-R11 配置维护，仅管理员 */
    @PutMapping
    public Result<Map<String, Object>> update(@Valid @RequestBody ConfigRequest req) {
        SysUser user = UserContext.require();
        if (!"ADMIN".equals(user.getRole())) {
            throw new BizException(ErrorCode.FORBIDDEN, "仅管理员可修改配置");
        }
        Map<String, Object> data = configService.update(req.getKey(), req.getValue(), user.getId());
        logService.write(user.getId(), "CONFIG", "CONFIG", req.getKey(), null, req.getValue());
        return Result.ok(data);
    }
}
