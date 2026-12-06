package com.itops.ticket.common;

import com.itops.ticket.entity.SysUser;

/** 当前登录用户上下文，由 AuthInterceptor 写入 */
public final class UserContext {

    private static final ThreadLocal<SysUser> USER = new ThreadLocal<>();
    private static final ThreadLocal<String> TOKEN = new ThreadLocal<>();

    private UserContext() {
    }

    public static void set(SysUser user, String token) {
        USER.set(user);
        TOKEN.set(token);
    }

    public static SysUser get() {
        return USER.get();
    }

    public static SysUser require() {
        SysUser user = USER.get();
        if (user == null) {
            throw new BizException(ErrorCode.UNAUTHORIZED, "未登录或登录已过期");
        }
        return user;
    }

    public static String token() {
        return TOKEN.get();
    }

    public static void clear() {
        USER.remove();
        TOKEN.remove();
    }
}
