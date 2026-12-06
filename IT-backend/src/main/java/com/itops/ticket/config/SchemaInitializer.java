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
 *       这里统一改成可空（唯一索引允许多个 NULL），老库启动即自愈；</li>
 *   <li>ticket.urgency_*：早期脚本没有这三列，老库直接跑会报 Unknown column 'urgency_source'，
 *       启动时按需 ADD COLUMN（已有就跳过）。</li>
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
        // 老库缺列自愈：column -> 定义，缺哪列补哪列
        ensureColumn("ticket", "urgency_source",
                "VARCHAR(16) NULL COMMENT '紧急度来源 NLP/MANUAL/DEFAULT'");
        ensureColumn("ticket", "urgency_basis",
                "VARCHAR(500) NULL COMMENT '紧急度判定依据，NLP 返回 reason'");
        ensureColumn("ticket", "urgency_keywords",
                "VARCHAR(200) NULL COMMENT '紧急度命中关键词，顿号分隔'");
    }

    /** 列不存在才加，避免老库升级后接口一查就报 Unknown column */
    private void ensureColumn(String table, String column, String definition) {
        try {
            Integer count = jdbcTemplate.queryForObject("""
                    SELECT COUNT(*) FROM information_schema.columns
                    WHERE table_schema = DATABASE() AND table_name = ? AND column_name = ?
                    """, Integer.class, table, column);
            if (count != null && count > 0) {
                return;
            }
            jdbcTemplate.execute("ALTER TABLE " + table + " ADD COLUMN " + column + " " + definition);
            log.warn("已为表 {} 补齐历史缺失列 {}", table, column);
        } catch (Exception e) {
            // 表还没建、权限不足等都不该阻断启动
            log.warn("为 {}.{} 补列跳过：{}", table, column, e.getMessage());
        }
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
