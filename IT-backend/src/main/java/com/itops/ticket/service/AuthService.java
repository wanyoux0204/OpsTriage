package com.itops.ticket.service;

import com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper;
import com.itops.ticket.common.BizException;
import com.itops.ticket.common.ErrorCode;
import com.itops.ticket.dto.LoginRequest;
import com.itops.ticket.entity.SysUser;
import com.itops.ticket.mapper.SysUserMapper;
import jakarta.annotation.PostConstruct;
import lombok.RequiredArgsConstructor;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.security.crypto.bcrypt.BCryptPasswordEncoder;
import org.springframework.stereotype.Service;

import java.sql.Timestamp;
import java.time.Duration;
import java.time.LocalDateTime;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.UUID;

/**
 * 登录与令牌。
 * 令牌落库而不是放内存：后端重启（改代码、重新打包）后登录态仍然有效，
 * 不会出现“明明刚登录，一会儿就提示未登录”。
 */
@Service
@RequiredArgsConstructor
public class AuthService {

    /** 演示环境登录态保留 7 天，过期后需要重新登录 */
    private static final Duration TOKEN_TTL = Duration.ofDays(7);

    private final SysUserMapper userMapper;
    private final JdbcTemplate jdbcTemplate;
    private final BCryptPasswordEncoder encoder = new BCryptPasswordEncoder();

    @PostConstruct
    void initTokenTable() {
        jdbcTemplate.execute("""
                CREATE TABLE IF NOT EXISTS auth_token (
                    token VARCHAR(64) NOT NULL,
                    user_id BIGINT NOT NULL,
                    expires_at DATETIME NOT NULL,
                    create_time DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    PRIMARY KEY (token),
                    KEY idx_auth_token_user (user_id)
                ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
                """);
    }

    public Map<String, Object> login(LoginRequest req) {
        SysUser user = userMapper.selectOne(new LambdaQueryWrapper<SysUser>()
                .eq(SysUser::getUsername, req.getUsername()));
        if (user == null || !encoder.matches(req.getPassword(), user.getPassword())) {
            throw new BizException(ErrorCode.PARAM_INVALID, "账号或密码错误");
        }
        if ("DELETED".equals(user.getStatus())) {
            throw new BizException(ErrorCode.ACCOUNT_DISABLED, "账号已删除，请联系管理员");
        }
        if (!"ACTIVE".equals(user.getStatus())) {
            throw new BizException(ErrorCode.ACCOUNT_DISABLED, "账号已停用，请联系管理员");
        }
        String selectedRole = req.getRole();
        if (selectedRole != null && !selectedRole.isBlank() && !selectedRole.equals(user.getRole())) {
            // 不暴露账号真实角色，角色不匹配与账号密码错误使用同一提示
            throw new BizException(ErrorCode.PARAM_INVALID, "账号或密码错误");
        }

        String token = UUID.randomUUID().toString().replace("-", "");
        LocalDateTime now = LocalDateTime.now();
        jdbcTemplate.update("DELETE FROM auth_token WHERE expires_at <= ?", Timestamp.valueOf(now));
        jdbcTemplate.update("INSERT INTO auth_token(token, user_id, expires_at) VALUES (?, ?, ?)",
                token, user.getId(), Timestamp.valueOf(now.plus(TOKEN_TTL)));

        Map<String, Object> data = new LinkedHashMap<>();
        data.put("token", token);
        data.put("userId", user.getId());
        data.put("account", user.getUsername());
        data.put("name", user.getRealName());
        data.put("realName", user.getRealName());
        data.put("employeeNo", user.getEmployeeNo());
        data.put("role", user.getRole());
        data.put("dept", user.getDept());
        return data;
    }

    public SysUser findByToken(String token) {
        if (token == null || token.isBlank()) {
            return null;
        }
        List<Long> userIds = jdbcTemplate.queryForList(
                "SELECT user_id FROM auth_token WHERE token = ? AND expires_at > ?",
                Long.class, token, Timestamp.valueOf(LocalDateTime.now()));
        if (userIds.isEmpty()) {
            jdbcTemplate.update("DELETE FROM auth_token WHERE token = ?", token);
            return null;
        }
        SysUser user = userMapper.selectById(userIds.get(0));
        if (user == null || !"ACTIVE".equals(user.getStatus())) {
            jdbcTemplate.update("DELETE FROM auth_token WHERE token = ?", token);
            return null;
        }
        return user;
    }

    public void logout(String token) {
        if (token != null) {
            jdbcTemplate.update("DELETE FROM auth_token WHERE token = ?", token);
        }
    }
}
