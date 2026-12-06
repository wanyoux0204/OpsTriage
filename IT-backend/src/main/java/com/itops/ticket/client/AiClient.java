package com.itops.ticket.client;

import com.itops.ticket.common.BizException;
import com.itops.ticket.common.ErrorCode;
import com.itops.ticket.common.RequestIdHolder;
import com.itops.ticket.service.FileService;
import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.annotation.Qualifier;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.core.io.ByteArrayResource;
import org.springframework.http.ContentDisposition;
import org.springframework.http.HttpEntity;
import org.springframework.http.HttpHeaders;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.stereotype.Component;
import org.springframework.util.LinkedMultiValueMap;
import org.springframework.util.MultiValueMap;
import org.springframework.util.StringUtils;
import org.springframework.web.client.RestTemplate;
import tools.jackson.databind.json.JsonMapper;

import java.io.IOException;
import java.math.BigDecimal;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.time.Instant;
import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.Deque;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.UUID;

/**
 * Python 能力服务客户端。两个服务入参编码不同，必须分开拼包：
 * <ul>
 *   <li>NLP（8002）：application/json，RestTemplate 直接用 Jackson 序列化 Map；</li>
 *   <li>CV（8001）：multipart/form-data，字段名固定 file，需要手工拼 form 并逐段设置文件名与 Content-Type。</li>
 * </ul>
 * CV 超时 3 秒、不重试，超时即降级；1 分钟内降级 10 次进入 60 秒熔断窗口，窗口内不再调用模型。
 */
@Slf4j
@Component
public class AiClient {

    /** 与 FastAPI 的 file: UploadFile = File(...) 对齐，字段名写错 Python 侧直接 422 */
    private static final String FILE_FIELD = "file";

    private static final int FAIL_THRESHOLD = 10;
    private static final long WINDOW_SECONDS = 60;

    private static final MediaType JSON_UTF8 = new MediaType("application", "json", StandardCharsets.UTF_8);

    private final RestTemplate cvRestTemplate;
    private final RestTemplate nlpRestTemplate;
    private final String cvBaseUrl;
    private final String nlpBaseUrl;

    private final Deque<Instant> recentFailures = new ArrayDeque<>();
    private volatile long openUntil = 0L;
    /** 自己持有的 Jackson 3 映射器：不依赖 RestTemplate 的转换器与容器里的 ObjectMapper bean */
    private final JsonMapper mapper = JsonMapper.builder().build();

    public AiClient(@Qualifier("cvRestTemplate") RestTemplate cvRestTemplate,
                    @Qualifier("nlpRestTemplate") RestTemplate nlpRestTemplate,
                    @Value("${cv.base-url}") String cvBaseUrl,
                    @Value("${nlp.base-url}") String nlpBaseUrl) {
        this.cvRestTemplate = cvRestTemplate;
        this.nlpRestTemplate = nlpRestTemplate;
        this.cvBaseUrl = cvBaseUrl;
        this.nlpBaseUrl = nlpBaseUrl;
    }

    public boolean circuitOpen() {
        return System.currentTimeMillis() < openUntil;
    }

    /**
     * 图像识别：POST /api/cv/predict，multipart/form-data。
     * 成功返回 data；业务失败抛出 BizException，由调用方走降级分支。
     */
    public Map<String, Object> predict(FileService.StoredFile file) {
        if (circuitOpen()) {
            throw new BizException(ErrorCode.AI_UNAVAILABLE, "识别服务熔断中");
        }
        if (file == null || file.getPath() == null) {
            throw new BizException(ErrorCode.FILE_INVALID, "附件不存在，无法识别");
        }

        byte[] bytes;
        try {
            bytes = Files.readAllBytes(file.getPath());
        } catch (IOException e) {
            log.error("附件读取失败 path={}", file.getPath(), e);
            throw new BizException(ErrorCode.FILE_INVALID, "附件读取失败");
        }

        MediaType partType = sniffMediaType(bytes, file.getContentType());
        String filename = safeFilename(file.getOriginalName(), partType);

        MultiValueMap<String, Object> form = new LinkedMultiValueMap<>();
        form.add(FILE_FIELD, filePart(bytes, filename, partType));

        HttpHeaders headers = new HttpHeaders();
        // 边界值由 FormHttpMessageConverter 追加，这里只声明类型
        headers.setContentType(MediaType.MULTIPART_FORM_DATA);
        headers.setAccept(List.of(MediaType.APPLICATION_JSON, MediaType.ALL));
        appendRequestId(headers);

        HttpEntity<MultiValueMap<String, Object>> request = new HttpEntity<>(form, headers);
        Map<String, Object> envelope = exchange(cvRestTemplate, url(cvBaseUrl, "/api/cv/predict"), request, "CV");

        int code = codeOf(envelope);
        if (code != 0) {
            String message = messageOf(envelope);
            log.warn("CV 识别失败 code={} errCode={} requestId={}", code, envelope.get("errCode"), envelope.get("requestId"));
            if (code == ErrorCode.FILE_INVALID.getCode()) {
                throw new BizException(ErrorCode.FILE_INVALID, message);
            }
            // 2001 表示模型不可用，计入熔断统计
            markFailure();
            throw new BizException(ErrorCode.AI_UNAVAILABLE, message);
        }

        Map<String, Object> data = dataOf(envelope);
        if (data == null) {
            throw new BizException(ErrorCode.AI_UNAVAILABLE, "识别服务返回为空");
        }
        return data;
    }

    /**
     * 紧急度判定：POST /api/nlp/urgency，application/json。
     * 契约规定 2001 降级时 data 仍带兜底档位，因此这里照常返回 data；
     * 网络异常或参数被拒时返回 null，由调用方取默认值。
     */
    public Map<String, Object> classifyUrgency(String text, String affectedScope) {
        Map<String, Object> payload = new LinkedHashMap<>();
        payload.put("text", text);
        if (StringUtils.hasText(affectedScope)) {
            // 枚举只认大写：SINGLE/MULTI/TEAM/ALL/UNKNOWN，小写会被判 1001
            payload.put("affectedScope", affectedScope.trim().toUpperCase(Locale.ROOT));
        }

        HttpHeaders headers = new HttpHeaders();
        headers.setContentType(JSON_UTF8);
        headers.setAccept(List.of(MediaType.APPLICATION_JSON, MediaType.ALL));
        appendRequestId(headers);

        try {
            // 请求体自己序列化成字节再发：Spring Boot 4 换成 Jackson 3 后，
            // RestTemplate 自带的转换器读不动 application/json，统一走 byte[] 收发最稳。
            byte[] json = mapper.writeValueAsBytes(payload);
            Map<String, Object> envelope = exchange(nlpRestTemplate,
                    url(nlpBaseUrl, "/api/nlp/urgency"), new HttpEntity<>(json, headers), "NLP");
            int code = codeOf(envelope);
            Map<String, Object> data = dataOf(envelope);
            if (code == 0) {
                return data;
            }
            if (code == ErrorCode.AI_UNAVAILABLE.getCode() && data != null) {
                log.warn("NLP 判定降级，使用兜底档位 requestId={}", envelope.get("requestId"));
                return data;
            }
            log.warn("NLP 判定失败 code={} errCode={} message={}", code, envelope.get("errCode"), messageOf(envelope));
            return null;
        } catch (Exception e) {
            log.warn("NLP 紧急度判定失败，使用默认值: {}", e.getMessage());
            return null;
        }
    }

    // ---------------------------------------------------------------- multipart 拼装

    /**
     * 单个文件段。文件名与 Content-Type 都要显式写进段落头：
     * 只给 Resource 不设头时，段落退化成普通表单字段，Python 侧 filename 为空、Content-Type 缺失，
     * FastAPI 的 UploadFile 收不到文件（或按 text/plain 当文本字段处理）。
     */
    private HttpEntity<ByteArrayResource> filePart(byte[] bytes, final String filename, MediaType partType) {
        ByteArrayResource resource = new ByteArrayResource(bytes) {
            @Override
            public String getFilename() {
                return filename;
            }
        };
        HttpHeaders partHeaders = new HttpHeaders();
        partHeaders.setContentType(partType);
        partHeaders.setContentDisposition(ContentDisposition.formData()
                .name(FILE_FIELD)
                .filename(filename)
                .build());
        partHeaders.setContentLength(bytes.length);
        return new HttpEntity<>(resource, partHeaders);
    }

    /** 按文件头判定真实类型，前端声明的 Content-Type 只作兜底 */
    static MediaType sniffMediaType(byte[] raw, String declared) {
        if (raw.length >= 8
                && raw[0] == (byte) 0x89 && raw[1] == 'P' && raw[2] == 'N' && raw[3] == 'G'
                && raw[4] == 0x0D && raw[5] == 0x0A && raw[6] == 0x1A && raw[7] == 0x0A) {
            return MediaType.IMAGE_PNG;
        }
        if (raw.length >= 3 && raw[0] == (byte) 0xFF && raw[1] == (byte) 0xD8 && raw[2] == (byte) 0xFF) {
            return MediaType.IMAGE_JPEG;
        }
        if (StringUtils.hasText(declared)) {
            try {
                return MediaType.parseMediaType(declared);
            } catch (Exception ignored) {
                // 声明非法就继续用默认值
            }
        }
        return MediaType.IMAGE_JPEG;
    }

    /**
     * 归一化文件名。multipart 的段落头按 ISO-8859-1 落字节，
     * 中文名、空格、引号、反斜杠都可能让 Python 侧收到乱码或直接报头解析错误，
     * 这里只保留 ASCII 字母数字并补上扩展名。
     */
    static String safeFilename(String originalName, MediaType partType) {
        String ext = extensionOf(originalName, partType);
        String base = "";
        if (StringUtils.hasText(originalName)) {
            String name = originalName.substring(Math.max(originalName.lastIndexOf('/'),
                    originalName.lastIndexOf('\\')) + 1);
            int dot = name.lastIndexOf('.');
            if (dot > 0) {
                name = name.substring(0, dot);
            }
            base = name.replaceAll("[^A-Za-z0-9-]", "");
        }
        if (base.isEmpty()) {
            base = "upload";
        }
        if (base.length() > 32) {
            base = base.substring(0, 32);
        }
        return base + "-" + UUID.randomUUID().toString().replace("-", "").substring(0, 8) + "." + ext;
    }

    private static String extensionOf(String originalName, MediaType partType) {
        if (originalName != null) {
            String lower = originalName.toLowerCase(Locale.ROOT);
            if (lower.endsWith(".png")) {
                return "png";
            }
            if (lower.endsWith(".jpg") || lower.endsWith(".jpeg")) {
                return "jpg";
            }
        }
        return MediaType.IMAGE_PNG.equalsTypeAndSubtype(partType) ? "png" : "jpg";
    }

    // ---------------------------------------------------------------- 响应解析

    /** Python 侧统一返回 code/errCode/message/data/requestId，4xx 也带响应体，所以不按 HTTP 状态码判失败 */
    @SuppressWarnings({"unchecked", "rawtypes"})
    private Map<String, Object> exchange(RestTemplate template, String url, HttpEntity<?> request, String tag) {
        try {
            // 按 byte[] 取回再手工反序列化，避开 RestTemplate 的消息转换器差异
            ResponseEntity<byte[]> response = template.postForEntity(url, request, byte[].class);
            byte[] body = response.getBody();
            if (body == null || body.length == 0) {
                throw new BizException(ErrorCode.AI_UNAVAILABLE, tag + "服务返回为空");
            }
            return mapper.readValue(body, Map.class);
        } catch (BizException e) {
            throw e;
        } catch (Exception e) {
            log.warn("{} 调用异常 url={} cause={}", tag, url, e.toString(), e);
            throw new BizException(ErrorCode.AI_UNAVAILABLE, tag + "服务暂时不可用");
        }
    }

    static int codeOf(Map<String, Object> envelope) {
        Object code = envelope.get("code");
        if (code instanceof Number number) {
            return number.intValue();
        }
        try {
            return code == null ? -1 : Integer.parseInt(String.valueOf(code));
        } catch (NumberFormatException e) {
            return -1;
        }
    }

    static String messageOf(Map<String, Object> envelope) {
        Object message = envelope.get("message");
        return message == null ? "能力服务返回异常" : String.valueOf(message);
    }

    @SuppressWarnings("unchecked")
    static Map<String, Object> dataOf(Map<String, Object> envelope) {
        Object data = envelope.get("data");
        return data instanceof Map ? (Map<String, Object>) data : null;
    }

    private void appendRequestId(HttpHeaders headers) {
        String requestId = RequestIdHolder.current();
        if (StringUtils.hasText(requestId)) {
            headers.set("X-Request-Id", requestId);
        }
    }

    private String url(String baseUrl, String path) {
        String base = baseUrl == null ? "" : baseUrl.trim();
        if (base.endsWith("/")) {
            base = base.substring(0, base.length() - 1);
        }
        return base + path;
    }

    public BigDecimal toDecimal(Object value, BigDecimal defaultValue) {
        if (value == null) {
            return defaultValue;
        }
        try {
            return new BigDecimal(String.valueOf(value));
        } catch (NumberFormatException e) {
            return defaultValue;
        }
    }

    /** CV 返回 top3 数组，每项 label/label_zh/prob；兼容旧版分字段返回 */
    public List<Map<String, Object>> toTop3(Map<String, Object> result) {
        List<Map<String, Object>> top3 = new ArrayList<>();
        Object candidates = result.get("top3");
        if (candidates instanceof List<?> list) {
            for (Object item : list) {
                if (!(item instanceof Map<?, ?> candidate)) {
                    continue;
                }
                Map<String, Object> row = new LinkedHashMap<>();
                row.put("label", candidate.get("label"));
                row.put("labelZh", candidate.get("label_zh"));
                row.put("prob", candidate.get("prob"));
                top3.add(row);
                if (top3.size() == 3) {
                    break;
                }
            }
        }
        if (!top3.isEmpty()) {
            return top3;
        }
        for (int i = 1; i <= 3; i++) {
            Object label = result.get("top" + i + "_label");
            if (label == null) {
                continue;
            }
            Map<String, Object> row = new LinkedHashMap<>();
            row.put("label", label);
            row.put("prob", result.get("top" + i + "_prob"));
            top3.add(row);
        }
        return top3;
    }

    private synchronized void markFailure() {
        Instant now = Instant.now();
        while (!recentFailures.isEmpty()
                && now.getEpochSecond() - recentFailures.peekFirst().getEpochSecond() > WINDOW_SECONDS) {
            recentFailures.pollFirst();
        }
        recentFailures.addLast(now);
        if (recentFailures.size() >= FAIL_THRESHOLD) {
            openUntil = System.currentTimeMillis() + WINDOW_SECONDS * 1000;
            log.warn("识别服务降级次数达阈值，进入 {} 秒熔断窗口", WINDOW_SECONDS);
        }
    }
}
