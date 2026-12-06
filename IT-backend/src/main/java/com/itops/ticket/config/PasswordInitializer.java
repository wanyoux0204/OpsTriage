package com.itops.ticket.config;

import com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper;
import com.itops.ticket.entity.SysUser;
import com.itops.ticket.mapper.SysUserMapper;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.boot.ApplicationArguments;
import org.springframework.boot.ApplicationRunner;
import org.springframework.security.crypto.bcrypt.BCryptPasswordEncoder;
import org.springframework.stereotype.Component;

import java.util.List;

/**
 * 建表脚本里的口令是占位散列值，无法直接登录。
 * 启动时把仍是占位值的账号初始化为统一演示口令，便于联调；上线前应删除本类。
 */
@Slf4j
@Component
@RequiredArgsConstructor
public class PasswordInitializer implements ApplicationRunner {

    private static final String PLACEHOLDER = "$2a$10$PLACEHOLDER";
    private static final String DEMO_PASSWORD = "123456";

    private final SysUserMapper userMapper;

    @Override
    public void run(ApplicationArguments args) {
        try {
            List<SysUser> users = userMapper.selectList(new LambdaQueryWrapper<SysUser>()
                    .eq(SysUser::getPassword, PLACEHOLDER));
            BCryptPasswordEncoder encoder = new BCryptPasswordEncoder();
            for (SysUser user : users) {
                user.setPassword(encoder.encode(DEMO_PASSWORD));
                userMapper.updateById(user);
            }
            if (!users.isEmpty()) {
                log.warn("已把 {} 个占位口令账号初始化为演示口令 {}", users.size(), DEMO_PASSWORD);
            }
        } catch (Exception e) {
            log.warn("数据库不可用或结构未初始化，跳过演示口令初始化：{}", e.getMessage());
        }
    }
}
