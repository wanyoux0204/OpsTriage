package com.itops.ticket.client;

import com.itops.ticket.common.BizException;
import com.itops.ticket.common.ErrorCode;
import com.itops.ticket.common.RequestIdHolder;
import com.itops.ticket.config.RestTemplateConfig;
import com.itops.ticket.service.FileService;
import com.sun.net.httpserver.HttpExchange;
import com.sun.net.httpserver.HttpServer;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;

import java.io.IOException;
import java.net.InetSocketAddress;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;
import java.util.Map;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicReference;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

/**
 * 用 JDK 自带的 HttpServer 当桩，检查真正发出去的报文：
 * CV 是 multipart（字段名 file、段落带 filename 与 Content-Type），NLP 是 JSON。
 * 这类问题容易在 RestTemplate 里被"看起来成功"掩盖，只能在字节层面断言。
 */
class AiClientWireFormatTest {

    private static final String CV_RESPONSE = """
            {"code":0,"errCode":"SUCCESS","message":"ok","data":{
              "label":"NETWORK","label_zh":"网络故障","category_major":"NETWORK","confidence":0.9875,
              "threshold":0.6,"need_confirm":false,"review_status":"NONE","decision":"AUTO_ACCEPT",
              "is_nonfault":false,"suggest_dept":"信息中心",
              "top3":[{"label":"NETWORK","label_zh":"网络故障","category_major":"NETWORK","prob":0.9875},
                      {"label":"ACCOUNT","label_zh":"账号异常","category_major":"OTHER","prob":0.0096},
                      {"label":"SYSTEM_CRASH","label_zh":"系统崩溃","category_major":"DEVICE","prob":0.0023}],
              "model_version":"v1.0.0","cost_ms":78,"image_width":1280,"image_height":800},
              "requestId":"req-cv0001"}
            """;

    private static final String CV_FILE_INVALID = """
            {"code":1002,"errCode":"FILE_INVALID","message":"仅支持 jpg/png 格式","data":null,"requestId":"req-cv0002"}
            """;

    private static final String NLP_DEGRADED = """
            {"code":2001,"errCode":"AI_UNAVAILABLE","message":"智能判定暂不可用，已按默认档兜底","data":{
              "urgency":"MEDIUM","urgency_zh":"中","intent":"I01","intent_zh":"设备报修",
              "keywords":[],"source":"FALLBACK","basis":{"rule_ids":["R-DEFAULT"]},"cost_ms":1},
              "requestId":"req-nlp0001"}
            """;

    private HttpServer server;
    private AiClient client;
    private final AtomicReference<String> lastPath = new AtomicReference<>();
    private final AtomicReference<String> lastBody = new AtomicReference<>();
    private final AtomicReference<String> lastContentType = new AtomicReference<>();
    private final AtomicReference<String> lastRequestId = new AtomicReference<>();
    private final AtomicBoolean badFile = new AtomicBoolean(false);

    @TempDir
    Path tempDir;

    @BeforeEach
    void startServer() throws IOException {
        server = HttpServer.create(new InetSocketAddress("127.0.0.1", 0), 0);
        server.createContext("/", this::handle);
        server.start();

        RestTemplateConfig config = new RestTemplateConfig();
        String baseUrl = "http://127.0.0.1:" + server.getAddress().getPort();
        client = new AiClient(config.cvRestTemplate(), config.nlpRestTemplate(), baseUrl, baseUrl);
    }

    @AfterEach
    void stopServer() {
        RequestIdHolder.clear();
        if (server != null) {
            server.stop(0);
        }
    }

    private void handle(HttpExchange exchange) throws IOException {
        lastPath.set(exchange.getRequestURI().getPath());
        lastRequestId.set(exchange.getRequestHeaders().getFirst("X-Request-Id"));
        lastContentType.set(exchange.getRequestHeaders().getFirst("Content-Type"));
        lastBody.set(new String(exchange.getRequestBody().readAllBytes(), StandardCharsets.UTF_8));

        int status = 200;
        String response;
        if (lastPath.get().endsWith("/api/cv/predict")) {
            if (badFile.get()) {
                status = 400;
                response = CV_FILE_INVALID;
            } else {
                response = CV_RESPONSE;
            }
        } else {
            response = NLP_DEGRADED;
        }
        byte[] bytes = response.getBytes(StandardCharsets.UTF_8);
        exchange.getResponseHeaders().set("Content-Type", "application/json; charset=utf-8");
        exchange.sendResponseHeaders(status, bytes.length);
        exchange.getResponseBody().write(bytes);
        exchange.close();
    }

    @Test
    void cvPredictSendsFilePartWithFilenameAndContentType() throws Exception {
        FileService.StoredFile file = pngFile("故障截图 2026.png");

        Map<String, Object> data = client.predict(file);

        String body = lastBody.get();
        assertTrue(body.contains("name=\"file\""), "字段名必须是 file");
        assertTrue(body.contains("filename=\""), "段落必须带 filename");
        assertTrue(body.contains(".png"), "扩展名要保留，Python 侧按扩展名兜底");
        assertTrue(body.contains("Content-Type: image/png"), "段落必须带 Content-Type");
        assertFalse(body.contains("故障"), "段落头不能出现中文，否则按 ISO-8859-1 落字节会乱码");

        assertEquals("NETWORK", data.get("label"));
        List<Map<String, Object>> top3 = client.toTop3(data);
        assertEquals(3, top3.size());
        assertEquals("ACCOUNT", top3.get(1).get("label"));
        assertNotNull(client.toDecimal(top3.get(1).get("prob"), null));
    }

    @Test
    void cvBusinessErrorIsReadFromResponseBody() throws Exception {
        badFile.set(true);
        FileService.StoredFile file = pngFile("broken.png");

        BizException ex = assertThrows(BizException.class, () -> client.predict(file));
        assertEquals(ErrorCode.FILE_INVALID, ex.getErrorCode(), "4xx 也要读响应体里的业务码");
        assertEquals("仅支持 jpg/png 格式", ex.getMessage());
    }

    @Test
    void nlpSendsJsonWithUppercaseScopeAndKeepsFallback() throws Exception {
        RequestIdHolder.set("req-test01");

        Map<String, Object> data = client.classifyUrgency("整组电脑连不上共享盘，马上要开会用", "single");

        assertTrue(lastContentType.get().startsWith("application/json"), "NLP 必须走 JSON，不能是 multipart");
        assertTrue(lastBody.get().contains("\"affectedScope\":\"SINGLE\""), "枚举只认大写");
        assertTrue(lastBody.get().contains("整组电脑连不上共享盘"));
        assertEquals("req-test01", lastRequestId.get(), "追踪号要透传给 Python 侧");

        assertNotNull(data, "2001 降级时契约仍返回兜底档位");
        assertEquals("MEDIUM", data.get("urgency"));
        assertEquals("FALLBACK", data.get("source"));
    }

    private FileService.StoredFile pngFile(String originalName) throws IOException {
        byte[] content = new byte[64];
        byte[] magic = {(byte) 0x89, 'P', 'N', 'G', 0x0D, 0x0A, 0x1A, 0x0A};
        System.arraycopy(magic, 0, content, 0, magic.length);
        Path path = tempDir.resolve("src.png");
        Files.write(path, content);

        FileService.StoredFile file = new FileService.StoredFile();
        file.setPath(path);
        file.setOriginalName(originalName);
        file.setContentType("image/png");
        file.setSize((long) content.length);
        return file;
    }
}
