package com.itops.ticket.service;

import com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper;
import com.itops.ticket.entity.SysUser;
import com.itops.ticket.entity.Ticket;
import com.itops.ticket.mapper.SysUserMapper;
import com.itops.ticket.mapper.TicketMapper;
import lombok.Data;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Service;

import java.util.ArrayList;
import java.util.List;
import java.util.Map;

/** 自动分派：大类 -> 规则 -> 处理队列 -> 部门 -> 当前负载最轻的处理人 */
@Service
@RequiredArgsConstructor
public class DispatchService {

    /** 处理队列编码与部门名称的对应关系，与 sys_config 中的 DISPATCH_RULE_* 取值配套 */
    public static final Map<String, String> DEPT_BY_QUEUE = Map.of(
            "DESK_OPS", "桌面运维组",
            "NET_OPS", "网络组",
            "LOGISTICS", "后勤支持",
            "DUTY_QUEUE", "值班网管队列"
    );

    private static final Map<String, String> DEFAULT_QUEUE = Map.of(
            "DEVICE", "DESK_OPS",
            "NETWORK", "NET_OPS",
            "ENVIRONMENT", "LOGISTICS",
            "OTHER", "DUTY_QUEUE"
    );

    private static final Map<String, String> RULE_CODE = Map.of(
            "DEVICE", "R-DEV-01",
            "NETWORK", "R-NET-01",
            "ENVIRONMENT", "R-ENV-01",
            "OTHER", "R-OTH-01"
    );

    private static final List<String> CATEGORIES = List.of("DEVICE", "NETWORK", "ENVIRONMENT", "OTHER");

    private final SysUserMapper userMapper;
    private final SysConfigService configService;
    private final TicketMapper ticketMapper;

    /** 类别对应的目标部门；配置缺失时按默认映射兜底 */
    public String departmentFor(String categoryMajor) {
        String category = normalizeCategory(categoryMajor);
        String queue = configService.get("DISPATCH_RULE_" + category, DEFAULT_QUEUE.get(category));
        return DEPT_BY_QUEUE.getOrDefault(queue, DEPT_BY_QUEUE.get(DEFAULT_QUEUE.get(category)));
    }

    /** 某部门负责处理的工单大类，供处理人列表和详情权限过滤使用 */
    public List<String> categoriesForDept(String dept) {
        List<String> categories = new ArrayList<>();
        for (String category : CATEGORIES) {
            if (departmentFor(category).equals(dept)) {
                categories.add(category);
            }
        }
        return categories;
    }

    public String ruleFor(String categoryMajor) {
        return RULE_CODE.getOrDefault(normalizeCategory(categoryMajor), RULE_CODE.get("OTHER"));
    }

    /**
     * 选择目标部门中当前未完成工单最少的在职处理人。
     * 每次建单都实时查库，后续新增的同部门用户会自动进入候选，不存在写死某个人。
     */
    public Plan resolve(String categoryMajor) {
        String category = normalizeCategory(categoryMajor);
        String dept = departmentFor(category);

        List<SysUser> candidates = userMapper.selectList(new LambdaQueryWrapper<SysUser>()
                .eq(SysUser::getRole, "HANDLER")
                .eq(SysUser::getStatus, "ACTIVE")
                .eq(SysUser::getDept, dept)
                .orderByAsc(SysUser::getId));

        Plan plan = new Plan();
        plan.rule = ruleFor(category);
        plan.queue = queueOf(category);
        plan.dept = dept;

        SysUser best = null;
        long bestLoad = Long.MAX_VALUE;
        for (SysUser candidate : candidates) {
            long load = ticketMapper.selectCount(new LambdaQueryWrapper<Ticket>()
                    .eq(Ticket::getHandlerId, candidate.getId())
                    .in(Ticket::getStatus, "ASSIGNED", "PROCESSING"));
            if (best == null || load < bestLoad
                    || (load == bestLoad && candidate.getId() < best.getId())) {
                best = candidate;
                bestLoad = load;
            }
        }

        if (best != null) {
            plan.handlerId = best.getId();
            plan.handlerName = best.getRealName();
        }
        return plan;
    }

    private String queueOf(String category) {
        return configService.get("DISPATCH_RULE_" + category, DEFAULT_QUEUE.get(category));
    }

    private String normalizeCategory(String categoryMajor) {
        return categoryMajor != null && DEFAULT_QUEUE.containsKey(categoryMajor) ? categoryMajor : "OTHER";
    }

    @Data
    public static class Plan {
        private String rule;
        private String queue;
        private String dept;
        private Long handlerId;
        private String handlerName;
    }
}
