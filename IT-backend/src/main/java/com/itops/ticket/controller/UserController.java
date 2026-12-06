package com.itops.ticket.controller;

import com.itops.ticket.common.BizException;
import com.itops.ticket.common.ErrorCode;
import com.itops.ticket.common.Result;
import com.itops.ticket.common.UserContext;
import com.itops.ticket.dto.UserCreateRequest;
import com.itops.ticket.dto.UserUpdateRequest;
import com.itops.ticket.entity.SysUser;
import com.itops.ticket.mapper.SysUserMapper;
import com.itops.ticket.service.LogService;
import jakarta.validation.Valid;
import lombok.RequiredArgsConstructor;
import org.springframework.security.crypto.bcrypt.BCryptPasswordEncoder;
import org.springframework.web.bind.annotation.DeleteMapping;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.PutMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper;

import java.time.LocalDateTime;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;

@RestController
@RequestMapping("/api/user")
@RequiredArgsConstructor
public class UserController {

    private static final Set<String> ROLES = Set.of("REPORTER", "HANDLER", "ADMIN");
    private static final Set<String> STATUSES = Set.of("ACTIVE", "DISABLED");

    private final SysUserMapper userMapper;
    private final LogService logService;

    /**
     * 用户列表（用户与权限页、改派下拉用）。
     * 设计 5.2 只列了 PUT，这里补一条只读入口；管理员看全部，处理人列表供改派选择。
     */
    @GetMapping
    public Result<Map<String, Object>> list(@RequestParam(required = false) String role,
                                            @RequestParam(required = false) String status,
                                            @RequestParam(required = false, defaultValue = "false") boolean includeDeleted) {
        SysUser current = UserContext.require();
        if (!"ADMIN".equals(current.getRole())) {
            throw new BizException(ErrorCode.FORBIDDEN, "仅管理员可查看用户列表");
        }
        String statusFilter = normalizeStatus(status);
        LambdaQueryWrapper<SysUser> query = new LambdaQueryWrapper<>();
        if (statusFilter != null) {
            query.eq(SysUser::getStatus, statusFilter);
        } else if (!includeDeleted) {
            query.ne(SysUser::getStatus, "DELETED");
        }
        query.eq(role != null && !role.isBlank(), SysUser::getRole, role)
                .orderByAsc(SysUser::getId);
        List<SysUser> users = userMapper.selectList(query);
        List<Map<String, Object>> records = new ArrayList<>();
        for (SysUser user : users) {
            Map<String, Object> row = new LinkedHashMap<>();
            row.put("userId", user.getId());
            row.put("account", user.getUsername());
            row.put("realName", user.getRealName());
            row.put("employeeNo", user.getEmployeeNo());
            row.put("dept", user.getDept());
            row.put("role", user.getRole());
            row.put("status", user.getStatus());
            records.add(row);
        }
        Map<String, Object> data = new LinkedHashMap<>();
        data.put("records", records);
        data.put("total", records.size());
        return Result.ok(data);
    }

    /** 新增用户，仅管理员；初始密码缺省 123456，存 BCrypt 哈希 */
    @PostMapping
    public Result<Map<String, Object>> create(@Valid @RequestBody UserCreateRequest req) {
        SysUser admin = UserContext.require();
        if (!"ADMIN".equals(admin.getRole())) {
            throw new BizException(ErrorCode.FORBIDDEN, "仅管理员可新增用户");
        }
        if (!ROLES.contains(req.getRole())) {
            throw new BizException(ErrorCode.PARAM_INVALID, "角色只能是 REPORTER/HANDLER/ADMIN");
        }
        String status = normalizeStatus(req.getStatus());
        if (status == null || status.isBlank()) {
            status = "ACTIVE";
        }
        if (!STATUSES.contains(status)) {
            throw new BizException(ErrorCode.PARAM_INVALID, "账号状态只能是 ACTIVE/ENABLED/DISABLED");
        }
        String account = req.getAccount().trim();
        long exists = userMapper.selectCount(new LambdaQueryWrapper<SysUser>()
                .eq(SysUser::getUsername, account));
        if (exists > 0) {
            throw new BizException(ErrorCode.PARAM_INVALID, "账号已存在：" + account);
        }

        String rawPassword = req.getPassword() == null || req.getPassword().isBlank()
                ? "123456" : req.getPassword();
        SysUser user = new SysUser();
        user.setUsername(account);
        user.setPassword(new BCryptPasswordEncoder().encode(rawPassword));
        user.setRealName(req.getRealName().trim());
        // employee_no 是可选信息且带唯一索引：不填就存 NULL（唯一索引允许多个 NULL），
        // 不要兜成空串，否则第二个不填工号的账号会撞唯一键
        String employeeNo = req.getEmployeeNo() == null ? "" : req.getEmployeeNo().trim();
        user.setEmployeeNo(employeeNo.isEmpty() ? null : employeeNo);
        user.setDept(req.getDept());
        user.setRole(req.getRole());
        user.setStatus(status);
        user.setCreateTime(LocalDateTime.now());
        try {
            userMapper.insert(user);
        } catch (org.springframework.dao.DuplicateKeyException e) {
            // 并发新增同名账号时前面的 selectCount 拦不住，这里按唯一索引给出可读提示
            String cause = String.valueOf(e.getMostSpecificCause().getMessage());
            throw new BizException(ErrorCode.PARAM_INVALID,
                    cause.contains("employee_no") ? "工号已存在：" + employeeNo : "账号已存在：" + account);
        }

        logService.write(admin.getId(), "USER_CHANGE", "USER", String.valueOf(user.getId()),
                null, account + "/" + user.getRole() + "/" + status);

        Map<String, Object> data = new LinkedHashMap<>();
        data.put("userId", user.getId());
        data.put("account", user.getUsername());
        data.put("realName", user.getRealName());
        data.put("employeeNo", user.getEmployeeNo());
        data.put("dept", user.getDept());
        data.put("role", user.getRole());
        data.put("status", user.getStatus());

        return Result.ok(data);
    }

    /** P1-R13 用户与权限维护，仅管理员 */
    @PutMapping
    public Result<Map<String, Object>> update(@Valid @RequestBody UserUpdateRequest req) {
        SysUser admin = UserContext.require();
        if (!"ADMIN".equals(admin.getRole())) {
            throw new BizException(ErrorCode.FORBIDDEN, "仅管理员可修改用户与权限");
        }
        SysUser target = userMapper.selectById(req.getUserId());
        if (target == null) {
            throw new BizException(ErrorCode.PARAM_INVALID, "用户不存在");
        }
        if (req.getRole() != null && !ROLES.contains(req.getRole())) {
            throw new BizException(ErrorCode.PARAM_INVALID, "角色只能是 REPORTER/HANDLER/ADMIN");
        }
        String status = normalizeStatus(req.getStatus());
        if (status != null && !STATUSES.contains(status)) {
            throw new BizException(ErrorCode.PARAM_INVALID, "账号状态只能是 ACTIVE/ENABLED/DISABLED");
        }

        String before = target.getRole() + "/" + target.getStatus() + "/" + target.getDept();
        if (req.getDept() != null) {
            target.setDept(req.getDept());
        }
        if (req.getRole() != null) {
            target.setRole(req.getRole());
        }
        if (status != null) {
            target.setStatus(status);
        }
        userMapper.updateById(target);

        String after = target.getRole() + "/" + target.getStatus() + "/" + target.getDept();
        String reason = req.getReason() == null ? "" : req.getReason().trim();
        if (!reason.isEmpty()) {
            after = after + "（原因：" + reason + "）";
        }
        logService.write(admin.getId(), "USER_CHANGE", "USER", String.valueOf(target.getId()), before, after);

        Map<String, Object> data = new LinkedHashMap<>();
        data.put("ok", true);
        data.put("effectiveAt", LocalDateTime.now().toString());
        return Result.ok(data);
    }

    /**
     * 删除用户：逻辑删除，状态置为 DELETED，历史工单与操作日志保留。
     * 管理员账号不允许删除，需要先移交权限。
     */
    @DeleteMapping("/{account}")
    public Result<Map<String, Object>> delete(@PathVariable String account,
                                              @RequestBody(required = false) Map<String, Object> body) {
        SysUser admin = UserContext.require();
        if (!"ADMIN".equals(admin.getRole())) {
            throw new BizException(ErrorCode.FORBIDDEN, "仅管理员可删除用户");
        }
        SysUser target = userMapper.selectOne(new LambdaQueryWrapper<SysUser>()
                .eq(SysUser::getUsername, account));
        if (target == null) {
            throw new BizException(ErrorCode.PARAM_INVALID, "用户不存在：" + account);
        }
        if ("ADMIN".equals(target.getRole()) || target.getId().equals(admin.getId())) {
            throw new BizException(ErrorCode.FORBIDDEN, "系统管理员账号不能删除，请先移交权限");
        }

        String before = target.getRole() + "/" + target.getStatus() + "/" + target.getDept();
        target.setStatus("DELETED");
        userMapper.updateById(target);

        String reason = body != null && body.get("reason") != null
                ? String.valueOf(body.get("reason")).trim() : "";
        String after = "DELETED" + (reason.isEmpty() ? "" : "（" + reason + "）");
        logService.write(admin.getId(), "USER_CHANGE", "USER", String.valueOf(target.getId()), before, after);

        Map<String, Object> data = new LinkedHashMap<>();
        data.put("ok", true);
        return Result.ok(data);
    }

    /** 前端使用 ENABLED/DISABLED；数据库与登录校验使用 ACTIVE/DISABLED，这里统一转换 */
    private String normalizeStatus(String status) {
        if (status == null || status.isBlank()) {
            return null;
        }
        String value = status.trim().toUpperCase();
        return "ENABLED".equals(value) || "ENABLE".equals(value) ? "ACTIVE" : value;
    }
}
