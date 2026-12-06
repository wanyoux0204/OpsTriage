package com.itops.ticket.config;

import jakarta.servlet.FilterChain;
import jakarta.servlet.ServletException;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import org.springframework.core.Ordered;
import org.springframework.core.annotation.Order;
import org.springframework.core.io.ClassPathResource;
import org.springframework.stereotype.Component;
import org.springframework.util.StringUtils;
import org.springframework.web.filter.OncePerRequestFilter;

import java.io.IOException;

/**
 * 前后端合并后的单页应用路由回落。
 * <p>前端使用 vue-router 的 history 模式，/login、/tickets/12 这类地址在服务端没有对应资源，
 * 直接刷新会 404。这里把非接口、非静态资源的 GET 请求转发到 classpath:/static/index.html，
 * 交给前端路由解析。</p>
 * <p>未打包前端（static/index.html 不存在）时不做任何处理，行为与合并前一致。</p>
 */
@Component
@Order(Ordered.LOWEST_PRECEDENCE)
public class SpaForwardFilter extends OncePerRequestFilter {

    private static final String INDEX_PAGE = "/index.html";

    /** 只探测一次，避免每个请求都访问 classpath */
    private volatile Boolean indexAvailable;

    @Override
    protected void doFilterInternal(HttpServletRequest request, HttpServletResponse response, FilterChain chain)
            throws ServletException, IOException {
        String path = request.getRequestURI().substring(request.getContextPath().length());
        if (isSpaRoute(request, path) && indexAvailable()) {
            request.getRequestDispatcher(INDEX_PAGE).forward(request, response);
            return;
        }
        chain.doFilter(request, response);
    }

    private boolean isSpaRoute(HttpServletRequest request, String path) {
        if (!"GET".equalsIgnoreCase(request.getMethod())) {
            return false;
        }
        if (!StringUtils.hasText(path) || "/".equals(path)) {
            return true;
        }
        // 接口、错误页、监控端点交回原有处理链路
        if (path.startsWith("/api") || path.startsWith("/error") || path.startsWith("/actuator")) {
            return false;
        }
        // 带扩展名的按静态资源/附件处理，例如 /assets/index-xxx.js、/favicon.svg
        return path.lastIndexOf('.') <= path.lastIndexOf('/');
    }

    private boolean indexAvailable() {
        Boolean cached = indexAvailable;
        if (cached == null) {
            cached = new ClassPathResource("static/index.html").exists();
            indexAvailable = cached;
        }
        return cached;
    }
}
