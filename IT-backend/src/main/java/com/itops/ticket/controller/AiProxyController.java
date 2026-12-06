package com.itops.ticket.controller;

import jakarta.servlet.http.HttpServletRequest;
import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.util.StringUtils;

import java.io.IOException;
import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.net.http.HttpResponse.BodyHandlers;
import java.nio.charset.StandardCharsets;
import java.time.Duration;

/**
 * CV / NLP 能力服务的同源转发。
 * <p>合并部署后浏览器只访问 8080 端口，前端仍然调用 /api/cv、/api/nlp；
 * 这里按原路径（含 query）转发到配置的 Python 服务地址，
 * 不再依赖 Vite 开发代理或额外的 Nginx 规则。</p>
 * <p>服务未启动时返回 503，前端的识别预览会走“手动选择类别”的降级分支。</p>
 */
@Slf4j
@RestController
public class AiProxyController {

    private static final Duration CONNECT_TIMEOUT = Duration.ofSeconds(3);
    private static final Duration REQUEST_TIMEOUT = Duration.ofSeconds(15);
    private static final MediaType JSON = new MediaType("application", "json", StandardCharsets.UTF_8);

    private final HttpClient httpClient = HttpClient.newBuilder()
            .connectTimeout(CONNECT_TIMEOUT)
            // Python 服务（uvicorn/h11）不接受带请求体的 h2c 升级请求，会直接返回 400；固定 HTTP/1.1
            .version(HttpClient.Version.HTTP_1_1)
            .build();

    private final String cvBaseUrl;
    private final String nlpBaseUrl;

    public AiProxyController(@Value("${cv.base-url}") String cvBaseUrl,
                             @Value("${nlp.base-url}") String nlpBaseUrl) {
        this.cvBaseUrl = trimTrailingSlash(cvBaseUrl);
        this.nlpBaseUrl = trimTrailingSlash(nlpBaseUrl);
    }

    /** 截图识别：POST /api/cv/predict、GET /api/cv/health 等 */
    @RequestMapping("/api/cv/**")
    public ResponseEntity<byte[]> forwardCv(HttpServletRequest request) {
        return forward("CV", cvBaseUrl, request);
    }

    /** 紧急度判定：POST /api/nlp/urgency、GET /api/nlp/health 等 */
    @RequestMapping("/api/nlp/**")
    public ResponseEntity<byte[]> forwardNlp(HttpServletRequest request) {
        return forward("NLP", nlpBaseUrl, request);
    }

    private ResponseEntity<byte[]> forward(String name, String baseUrl, HttpServletRequest request) {
        String path = request.getRequestURI().substring(request.getContextPath().length());
        String query = request.getQueryString();
        URI target = URI.create(baseUrl + path + (StringUtils.hasText(query) ? "?" + query : ""));

        try {
            HttpRequest.Builder builder = HttpRequest.newBuilder(target).timeout(REQUEST_TIMEOUT);

            String contentType = request.getContentType();
            if (StringUtils.hasText(contentType)) {
                builder.header("Content-Type", contentType);
            }
            String accept = request.getHeader("Accept");
            if (StringUtils.hasText(accept)) {
                builder.header("Accept", accept);
            }

            byte[] body = hasBody(request) ? request.getInputStream().readAllBytes() : null;
            builder.method(request.getMethod(), body != null
                    ? HttpRequest.BodyPublishers.ofByteArray(body)
                    : HttpRequest.BodyPublishers.noBody());

            HttpResponse<byte[]> upstream = httpClient.send(builder.build(), BodyHandlers.ofByteArray());

            ResponseEntity.BodyBuilder response = ResponseEntity.status(upstream.statusCode());
            String upstreamType = upstream.headers().firstValue("Content-Type").orElse(null);
            if (StringUtils.hasText(upstreamType)) {
                try {
                    response.contentType(MediaType.parseMediaType(upstreamType));
                } catch (IllegalArgumentException ignored) {
                    response.contentType(JSON);
                }
            }
            return response.body(upstream.body());
        } catch (IOException e) {
            log.warn("{} 服务转发失败：{} {} -> {}", name, request.getMethod(), path, e.getMessage());
            return unavailable(name + " 服务暂不可用");
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
            return unavailable(name + " 服务请求被中断");
        }
    }

    private ResponseEntity<byte[]> unavailable(String message) {
        String body = "{\"code\":5030,\"errCode\":\"AI_SERVICE_UNAVAILABLE\",\"message\":\""
                + message + "\",\"data\":null,\"requestId\":null}";
        return ResponseEntity.status(HttpStatus.SERVICE_UNAVAILABLE)
                .contentType(JSON)
                .body(body.getBytes(StandardCharsets.UTF_8));
    }

    private boolean hasBody(HttpServletRequest request) {
        String method = request.getMethod();
        if (!"POST".equals(method) && !"PUT".equals(method) && !"PATCH".equals(method)) {
            return false;
        }
        return request.getContentLengthLong() != 0;
    }

    private String trimTrailingSlash(String url) {
        if (url == null || url.isBlank()) {
            return "";
        }
        String trimmed = url.trim();
        return trimmed.endsWith("/") ? trimmed.substring(0, trimmed.length() - 1) : trimmed;
    }
}
