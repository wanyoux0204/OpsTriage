package com.itops.ticket;

import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.condition.EnabledIfEnvironmentVariable;
import org.springframework.boot.test.context.SpringBootTest;

/**
 * 启动上下文冒烟测试。
 * <p>应用启动时会连 MySQL 并建 auth_token / ticket_seq 表，没有可用数据库时上下文必然起不来。
 * 默认跳过，避免本地或 CI 上 `mvn test` 因缺少数据库而变红；需要跑时先准备好库再执行：</p>
 * <pre>
 *   set IT_DB_TEST=true
 *   mvnw test -Dfrontend.skip=true
 * </pre>
 */
@SpringBootTest
@EnabledIfEnvironmentVariable(named = "IT_DB_TEST", matches = "true")
class ItTicketBackendApplicationTests {

	@Test
	void contextLoads() {
	}

}
