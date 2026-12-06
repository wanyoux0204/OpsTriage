package com.itops.ticket.config;

import com.itops.ticket.common.BizException;
import com.itops.ticket.common.ErrorCode;
import com.itops.ticket.common.UserContext;
import com.itops.ticket.entity.SysUser;
import com.itops.ticket.service.AuthService;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Component;
import org.springframework.web.servlet.HandlerInterceptor;

/** 除登录外所有接口要求 Bearer 令牌 */
@Component
@RequiredArgsConstructor
public class AuthInterceptor implements HandlerInterceptor {

    private final AuthService authService;

    @Override
    public boolean preHandle(HttpServletRequest request, HttpServletResponse response, Object handler) {
        String header = request.getHeader("Authorization");
        String token = header != null && header.startsWith("Bearer ") ? header.substring(7).trim() : null;
        // 图片/附件预览由浏览器 <img>/<a> 直接发起，带不了 Authorization 头，只对只读附件接口放行 query 令牌
        if (token == null && "GET".equals(request.getMethod())
                && request.getRequestURI().startsWith("/api/file/")) {
            String queryToken = request.getParameter("token");
            token = queryToken == null || queryToken.isBlank() ? null : queryToken.trim();
        }
        SysUser user = authService.findByToken(token);
        if (user == null) {
            throw new BizException(ErrorCode.UNAUTHORIZED, "未登录或登录已过期");
        }
        UserContext.set(user, token);
        return true;
    }

    @Override
    public void afterCompletion(HttpServletRequest request, HttpServletResponse response, Object handler, Exception ex) {
        UserContext.clear();
    }
}
