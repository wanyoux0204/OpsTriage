package com.itops.ticket.config;

import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.http.client.ClientHttpResponse;
import org.springframework.http.client.SimpleClientHttpRequestFactory;
import org.springframework.web.client.ResponseErrorHandler;
import org.springframework.web.client.RestTemplate;

/**
 * 两个超时口径：CV 3 秒（超时即降级，不重试），NLP 15 秒（推理稍慢）。
 *
 * <p>Python 侧把业务错误也放在响应体里（例如 CV 非图片时 HTTP 400 + code 1002），
 * 默认的 DefaultResponseErrorHandler 会在 4xx 抛 HttpClientErrorException，把响应体和业务码一起丢掉，
 * 调用方只能看到笼统的"请求失败"。这里换成不抛错的错误处理器，统一由响应体的 code 判定成败。</p>
 *
 * <p>这里只负责超时与"不因 4xx 抛异常"，不做 JSON 转换：Spring Boot 4 的 JSON 已换成 Jackson 3
 * （tools.jackson），RestTemplate 默认注册的转换器读不动 application/json，给 String/Map 目标类型会报
 * "Error while extracting response"。因此 AiClient 统一按 byte[] 收发、自己用 JsonMapper 解析。</p>
 */
@Configuration
public class RestTemplateConfig {

    @Bean("cvRestTemplate")
    public RestTemplate cvRestTemplate() {
        SimpleClientHttpRequestFactory factory = new SimpleClientHttpRequestFactory();
        factory.setConnectTimeout(1000);
        factory.setReadTimeout(3000);
        return noThrowRestTemplate(factory);
    }

    @Bean("nlpRestTemplate")
    public RestTemplate nlpRestTemplate() {
        SimpleClientHttpRequestFactory factory = new SimpleClientHttpRequestFactory();
        factory.setConnectTimeout(3000);
        factory.setReadTimeout(15000);
        return noThrowRestTemplate(factory);
    }

    private RestTemplate noThrowRestTemplate(SimpleClientHttpRequestFactory factory) {
        RestTemplate restTemplate = new RestTemplate(factory);
        restTemplate.setErrorHandler(new ResponseErrorHandler() {
            @Override
            public boolean hasError(ClientHttpResponse response) {
                // 4xx/5xx 都交给响应体判定，不在这里抛异常
                return false;
            }
        });
        return restTemplate;
    }
}
