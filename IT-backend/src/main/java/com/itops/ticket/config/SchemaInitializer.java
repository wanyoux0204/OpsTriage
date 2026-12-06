package com.itops.ticket.config;

import jakarta.annotation.PostConstruct;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Component;

/**
 * 启动时补齐运行期需要的表结构与兼容性修补。
 * <ul>
 *   <li>ticket_seq：靠数据库行锁原子取号，避免"select max + insert"在并发/多实例下取到同一个号；</li>
 *   <li>sys_user.employee_no：历史脚本里是 NOT NULL UNIQUE，管理员新增账号不填工号时会插入失败，
 *       这里统一改成可空（唯一索引允许多个 NULL），老库启动即自愈。</li>
 * </ul>
 */
@Slf4j
@Component
@RequiredArgsConstructor
public class SchemaInitializer {

    private final JdbcTemplate jdbcTemplate;

    @PostConstruct
    void init() {
        initTicketSeqTable();
        relaxEmployeeNo();
    }

    private void initTicketSeqTable() {
        jdbcTemplate.execute("""
                CREATE TABLE IF NOT EXISTS ticket_seq (
                    seq_date DATE NOT NULL,
                    seq_val INT NOT NULL,
                    PRIMARY KEY (seq_date)
                ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
                """);
    }

    /** 工号是可选信息，不填时存 NULL；NOT NULL 会让"没填工号"的账号直接建不出来 */
    private void relaxEmployeeNo() {
        try {
            jdbcTemplate.execute("ALTER TABLE sys_user MODIFY COLUMN employee_no VARCHAR(30) NULL COMMENT '工号'");
        } catch (Exception e) {
            // 视图/权限受限或表尚未创建时忽略，不影响主流程
            log.warn("sys_user.employee_no 可空化跳过：{}", e.getMessage());
        }
    }
}
