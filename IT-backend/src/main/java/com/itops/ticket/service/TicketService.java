package com.itops.ticket.service;

import com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper;
import com.baomidou.mybatisplus.core.conditions.update.LambdaUpdateWrapper;
import com.baomidou.mybatisplus.extension.plugins.pagination.Page;
import com.itops.ticket.client.AiClient;
import com.itops.ticket.common.BizException;
import com.itops.ticket.common.ErrorCode;
import com.itops.ticket.common.PageResult;
import com.itops.ticket.common.UserContext;
import com.itops.ticket.dto.CreateTicketRequest;
import com.itops.ticket.dto.DispatchRequest;
import com.itops.ticket.dto.RateRequest;
import com.itops.ticket.dto.ResultRequest;
import com.itops.ticket.dto.TransitionRequest;
import com.itops.ticket.entity.CvResult;
import com.itops.ticket.entity.DispatchRecord;
import com.itops.ticket.entity.HandleRecord;
import com.itops.ticket.entity.OperationLog;
import com.itops.ticket.entity.SysUser;
import com.itops.ticket.entity.Ticket;
import com.itops.ticket.entity.TicketAttachment;
import com.itops.ticket.entity.TicketRating;
import com.itops.ticket.mapper.CvResultMapper;
import com.itops.ticket.mapper.DispatchRecordMapper;
import com.itops.ticket.mapper.HandleRecordMapper;
import com.itops.ticket.mapper.OperationLogMapper;
import com.itops.ticket.mapper.TicketAttachmentMapper;
import com.itops.ticket.mapper.TicketMapper;
import com.itops.ticket.mapper.TicketRatingMapper;
import com.itops.ticket.mapper.SysUserMapper;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.dao.DuplicateKeyException;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.math.BigDecimal;
import java.time.LocalDate;
import java.time.LocalDateTime;
import java.time.ZoneId;
import java.time.format.DateTimeFormatter;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.concurrent.ConcurrentHashMap;

/** 工单主流程：提交识别 -> 待受理 -> 处理人受理或管理员指派 -> 完成评价 */
@Slf4j
@Service
@RequiredArgsConstructor
public class TicketService {

    private static final ZoneId ZONE = ZoneId.of("Asia/Shanghai");
    private static final DateTimeFormatter DAY = DateTimeFormatter.ofPattern("yyyyMMdd");
    /** 幂等键占位值：同一个 key 正在建单时先写它，避免并发重复建单 */
    private static final String IDEMPOTENCY_PENDING = "__PENDING__";
    private static final Set<String> URGENCIES = Set.of("LOW", "MEDIUM", "HIGH");
    /** NLP 入参 affectedScope 枚举，只认大写 */
    private static final Set<String> SCOPES = Set.of("SINGLE", "MULTI", "TEAM", "ALL", "UNKNOWN");
    private static final Set<String> MAJORS = Set.of("DEVICE", "NETWORK", "ENVIRONMENT", "OTHER");

    /** 细标签 -> 大类 */
    private static final Map<String, String> MAJOR_BY_LABEL = Map.of(
            "SYSTEM_CRASH", "DEVICE",
            "APP_ERROR", "DEVICE",
            "PRINTER", "DEVICE",
            "DISK", "DEVICE",
            "ACCOUNT", "DEVICE",
            "HARDWARE", "DEVICE",
            "NETWORK", "NETWORK",
            "ENVIRONMENT", "ENVIRONMENT",
            "OTHER", "OTHER"
    );

    /** 允许的状态跳转，其余一律 STATE_TRANSITION_INVALID */
    private static final Map<String, Set<String>> ALLOWED = Map.of(
            "PENDING", Set.of("PROCESSING", "CANCELLED"),
            "ASSIGNED", Set.of("PROCESSING", "PENDING", "CANCELLED"),
            "PROCESSING", Set.of("DONE", "PENDING"),
            "DONE", Set.of("RATED"),
            "RATED", Set.of(),
            "CANCELLED", Set.of()
    );

    private static final Map<String, String> STATUS_CN = Map.of(
            "PENDING", "待受理", "ASSIGNED", "已分派", "PROCESSING", "处理中",
            "DONE", "已完成", "RATED", "已评价", "CANCELLED", "已撤销"
    );

    private final TicketMapper ticketMapper;
    private final TicketAttachmentMapper attachmentMapper;
    private final CvResultMapper cvResultMapper;
    private final DispatchRecordMapper dispatchRecordMapper;
    private final HandleRecordMapper handleRecordMapper;
    private final TicketRatingMapper ratingMapper;
    private final OperationLogMapper operationLogMapper;
    private final SysUserMapper userMapper;
    private final SysConfigService configService;
    private final DispatchService dispatchService;
    private final FileService fileService;
    private final AiClient aiClient;
    private final LogService logService;

    private final Map<String, String> idempotencyStore = new ConcurrentHashMap<>();
    private final JdbcTemplate jdbcTemplate;

    // ================= 创建工单 =================

    @Transactional(rollbackFor = Exception.class)
    public Map<String, Object> create(CreateTicketRequest req, SysUser user) {
        String idempotencyKey = req.getIdempotencyKey();
        // 用占位符抢占幂等键：原来的"先 get 再 put"在并发下两个请求都读不到，会各建一张单
        String occupied = idempotencyStore.putIfAbsent(idempotencyKey, IDEMPOTENCY_PENDING);
        if (occupied != null) {
            String done = waitIdempotentResult(idempotencyKey);
            if (done != null) {
                Map<String, Object> data = buildCreateResponse(getByNo(done));
                data.put("idempotent", true);
                return data;
            }
            throw new BizException(ErrorCode.PARAM_INVALID, "相同请求正在处理中，请稍后刷新列表确认");
        }
        try {
            return doCreate(req, user);
        } catch (RuntimeException e) {
            idempotencyStore.remove(idempotencyKey); // 建单失败就释放占位，允许用户重试
            throw e;
        }
    }

    /** 等待同键请求落库，最多 3 秒；返回工单号，超时返回 null */
    private String waitIdempotentResult(String key) {
        for (int i = 0; i < 30; i++) {
            String value = idempotencyStore.get(key);
            if (value == null) {
                return null;
            }
            if (!IDEMPOTENCY_PENDING.equals(value)) {
                return value;
            }
            try {
                Thread.sleep(100);
            } catch (InterruptedException e) {
                Thread.currentThread().interrupt();
                return null;
            }
        }
        return null;
    }

    private Map<String, Object> doCreate(CreateTicketRequest req, SysUser user) {
        if (!Boolean.TRUE.equals(req.getConfirmDuplicate())) {
            checkDuplicate(req);
        }

        // 识别链路：先 CV 出类别与置信度，再 NLP 定紧急度；两段各自降级，任一段失败都不阻断建单
        FileService.StoredFile file = fileService.resolve(req.getFileId(), user.getId(), "ADMIN".equals(user.getRole()));
        CvOutcome cv = recognize(file);

        String labelSub = cv.label;
        boolean manualCorrection = false;
        String category;
        if (req.getCategory() != null && !req.getCategory().isBlank()) {
            category = normalizeCategory(req.getCategory());
            // 用户选的归口与模型建议不一致即视为人工修正，写 review_status=CORRECTED 并保留原判定
            manualCorrection = cv.hasResult && !category.equals(suggestedMajor(cv));
        } else {
            category = suggestedMajor(cv);
        }

        BigDecimal threshold = configService.getDecimal("CV_CONFIDENCE_THRESHOLD", new BigDecimal("0.60"));
        String finalLabel = applyCvDecision(cv, category, manualCorrection, threshold);

        UrgencyOutcome urgencyOutcome = resolveUrgency(req);
        String urgency = urgencyOutcome.urgency;
        LocalDateTime now = LocalDateTime.now();
        int slaMinutes = configService.getInt("SLA_" + urgency + "_MINUTES", defaultSla(urgency));
        LocalDateTime slaDeadline = now.plusMinutes(slaMinutes);

        DispatchService.Plan dispatchPlan = dispatchService.resolve(category);
        boolean autoAssigned = dispatchPlan.getHandlerId() != null;

        Ticket ticket = new Ticket();
        ticket.setReporterId(user.getId());
        ticket.setDeviceType(req.getDeviceType());
        ticket.setLabelSub(labelSub);
        ticket.setCategoryMajor(category);
        ticket.setUrgency(urgency);
        ticket.setUrgencySource(urgencyOutcome.source);
        ticket.setUrgencyBasis(cut(urgencyOutcome.basis, 500));
        ticket.setUrgencyKeywords(cut(joinKeywords(urgencyOutcome.keywords), 200));
        ticket.setDescription(req.getDescription());
        // 按类别自动分派到对应部门当前负载最轻的处理人；目标部门无人时进入待受理池
        ticket.setStatus(autoAssigned ? "ASSIGNED" : "PENDING");
        ticket.setHandlerId(dispatchPlan.getHandlerId());
        ticket.setSlaDeadline(slaDeadline);
        ticket.setReturnCount(0);
        ticket.setIsOverdue(0);
        ticket.setIsDeleted(0);
        ticket.setCreateTime(now);
        insertWithTicketNo(ticket);

        if (autoAssigned) {
            DispatchRecord dispatchRecord = new DispatchRecord();
            dispatchRecord.setTicketId(ticket.getId());
            dispatchRecord.setHitRule(dispatchPlan.getRule());
            dispatchRecord.setDispatchType("AUTO");
            dispatchRecord.setPrevHandlerId(null);
            dispatchRecord.setNewHandlerId(dispatchPlan.getHandlerId());
            dispatchRecord.setReason("按" + category + "类自动分派至" + dispatchPlan.getDept() + "当前负载最轻的处理人");
            dispatchRecord.setOperatorId(null);
            dispatchRecord.setCreateTime(now);
            dispatchRecordMapper.insert(dispatchRecord);
        }

        if (file != null) {
            TicketAttachment attachment = new TicketAttachment();
            attachment.setTicketId(ticket.getId());
            attachment.setAttachType("FAULT_SCREENSHOT");
            attachment.setBucket(file.getBucket());
            attachment.setObjectKey(file.getObjectKey());
            attachment.setUploaderId(user.getId());
            attachment.setFileSize(file.getSize() == null ? 0 : file.getSize().intValue());
            attachment.setChecksum(file.getChecksum());
            attachment.setUploadTime(now);
            attachmentMapper.insert(attachment);
            fileService.release(req.getFileId()); // 已落库，释放内存中的临时上传记录
        }

        if (cv.hasResult || cv.degraded) {
            CvResult result = new CvResult();
            result.setTicketId(ticket.getId());
            result.setTop1Label(cv.top1);
            result.setTop1Prob(cv.top1Prob);
            result.setTop2Label(cv.top2);
            result.setTop2Prob(cv.top2Prob);
            result.setTop3Label(cv.top3);
            result.setTop3Prob(cv.top3Prob);
            result.setConfidence(cv.confidence);
            result.setFinalLabel(finalLabel);
            result.setIsManualCorrected(cv.corrected ? 1 : 0);
            result.setDegraded(cv.degraded ? 1 : 0);
            result.setReviewStatus(cv.reviewStatus);
            result.setIsNonfault(cv.nonfault ? 1 : 0);
            result.setModelVersion(cv.modelVersion);
            result.setCostMs(cv.costMs);
            cvResultMapper.insert(result);
        }

        if (cv.degraded) {
            logService.write(user.getId(), "CV_DEGRADED", "TICKET", ticket.getTicketNo(), null,
                    "识别服务降级，cost_ms=" + cv.costMs);
        }

        logService.write(user.getId(), "SUBMIT", "TICKET", ticket.getTicketNo(), null, ticket.getStatus());
        logService.write(null, "AUTO_DISPATCH", "TICKET", ticket.getTicketNo(), null,
                autoAssigned
                        ? dispatchPlan.getDept() + "/" + dispatchPlan.getHandlerName()
                        : dispatchPlan.getDept() + "暂无可用处理人，转入待受理池");
        idempotencyStore.put(req.getIdempotencyKey(), ticket.getTicketNo());

        Map<String, Object> data = buildCreateResponse(ticket);
        if (cv.hasResult || cv.degraded) {
            Map<String, Object> cvMap = new LinkedHashMap<>();
            cvMap.put("label", cv.label == null ? "" : cv.label);
            cvMap.put("confidence", cv.confidence == null ? 0 : cv.confidence);
            cvMap.put("top3", cv.top3List);
            cvMap.put("degraded", cv.degraded);
            if (cv.degradeReason != null) {
                cvMap.put("degradeReason", cv.degradeReason);
            }
            cvMap.put("reviewStatus", cv.reviewStatus);
            cvMap.put("isNonfault", cv.nonfault);
            cvMap.put("manualCorrected", cv.corrected);
            cvMap.put("costMs", cv.costMs);
            cvMap.put("modelVersion", cv.modelVersion);
            data.put("cv", cvMap);
        }
        Map<String, Object> urgencyDetail = new LinkedHashMap<>();
        urgencyDetail.put("source", urgencyOutcome.source);
        if (urgencyOutcome.keywords != null) {
            urgencyDetail.put("keywords", urgencyOutcome.keywords);
        }
        if (urgencyOutcome.basis != null) {
            urgencyDetail.put("basis", urgencyOutcome.basis);
        }
        data.put("urgencyDetail", urgencyDetail);
        return data;
    }

    private void checkDuplicate(CreateTicketRequest req) {
        LocalDateTime from = LocalDateTime.now().minusHours(24);
        LambdaQueryWrapper<Ticket> wrapper = new LambdaQueryWrapper<Ticket>()
                .ge(Ticket::getCreateTime, from)
                .eq(req.getCategory() != null, Ticket::getCategoryMajor, req.getCategory())
                .eq(Ticket::getDescription, req.getDescription())
                .eq(Ticket::getIsDeleted, 0);
        Ticket similar = ticketMapper.selectOne(wrapper.last("LIMIT 1"));
        if (similar != null) {
            throw new BizException(ErrorCode.DUPLICATE_TICKET,
                    "24 小时内已有同类且描述相同的工单 " + similar.getTicketNo() + "，确认后仍可提交");
        }
    }

    private CvOutcome recognize(FileService.StoredFile file) {
        CvOutcome outcome = new CvOutcome();
        if (file == null) {
            outcome.hasResult = false;
            outcome.reviewStatus = "NONE";
            return outcome;
        }
        long start = System.currentTimeMillis();
        try {
            Map<String, Object> result = aiClient.predict(file);
            outcome.hasResult = true;
            outcome.costMs = toInt(result.get("cost_ms"), (int) (System.currentTimeMillis() - start));
            outcome.modelVersion = toStr(result.get("model_version"));
            outcome.label = toStr(result.get("label"));
            outcome.confidence = aiClient.toDecimal(result.get("confidence"), null);
            outcome.nonfault = toBool(result.get("is_nonfault"));
            outcome.top1 = outcome.label;
            outcome.top1Prob = outcome.confidence;
            outcome.top3List = aiClient.toTop3(result);
            fillTop(outcome, outcome.top3List);
            outcome.reviewStatus = "NONE";
        } catch (BizException e) {
            // 能走到这里的 fileId 已在 FileService.resolve 校验过（存在且属于当前用户），
            // 因此 CV 侧再报“图片无法解码/读取失败”都按降级处理，不能让用户上传成功却建不了单。
            outcome.degraded = true;
            outcome.degradeReason = e.getMessage();
            outcome.costMs = (int) (System.currentTimeMillis() - start);
            outcome.reviewStatus = "NONE";
            log.info("识别降级：{}", e.getMessage());
        }
        return outcome;
    }

    private void fillTop(CvOutcome outcome, List<Map<String, Object>> top3) {
        if (top3.size() > 1) {
            outcome.top2 = toStr(top3.get(1).get("label"));
            outcome.top2Prob = aiClient.toDecimal(top3.get(1).get("prob"), null);
        }
        if (top3.size() > 2) {
            outcome.top3 = toStr(top3.get(2).get("label"));
            outcome.top3Prob = aiClient.toDecimal(top3.get(2).get("prob"), null);
        }
    }

    private String normalizeCategory(String requested) {
        String value = requested.trim().toUpperCase(java.util.Locale.ROOT);
        if (!MAJORS.contains(value)) {
            throw new BizException(ErrorCode.PARAM_INVALID, "类别只能是 DEVICE/NETWORK/ENVIRONMENT/OTHER");
        }
        return value;
    }

    /** 模型建议归口：Top-1 为 OTHER 或判为非故障，一律归 OTHER 转值班网管 */
    private String suggestedMajor(CvOutcome cv) {
        if (!cv.hasResult || "OTHER".equals(cv.label) || cv.nonfault) {
            return "OTHER";
        }
        return majorOf(cv.label);
    }

    /**
     * 识别采信判定，对应设计 3.3 表 4 的四条分支：
     * A 置信度达标且非“其他”→ NONE、采信 Top-1；B 低于阈值 → LOW_CONFIDENCE、提示人工确认；
     * C Top-1 为“其他”或非故障图 → final_label=OTHER、is_nonfault=1、不计准确率；
     * D 降级 → 不写判定（final_label 为空，degraded=1）。
     * 报修人改选时无论置信度高低一律记 CORRECTED，final_label 取用户值。
     */
    private String applyCvDecision(CvOutcome cv, String category, boolean manualCorrection, BigDecimal threshold) {
        cv.corrected = manualCorrection;
        if (!cv.hasResult) {
            cv.reviewStatus = "NONE";
            cv.nonfault = cv.nonfault || "OTHER".equals(cv.label);
            return null;
        }
        cv.nonfault = cv.nonfault || "OTHER".equals(cv.label);
        if (manualCorrection) {
            cv.reviewStatus = "CORRECTED";
            return category;
        }
        if (cv.nonfault) {
            cv.reviewStatus = "NONE";
            return "OTHER";
        }
        if (cv.confidence == null || cv.confidence.compareTo(threshold) < 0) {
            cv.reviewStatus = "LOW_CONFIDENCE";
            return cv.label;
        }
        cv.reviewStatus = "NONE";
        return cv.label;
    }

    private String majorOf(String labelSub) {
        if (labelSub == null) {
            return "OTHER";
        }
        return MAJOR_BY_LABEL.getOrDefault(labelSub, "OTHER");
    }

    /**
     * 紧急度判定：urgencyHint 给死档位就直接用（MANUAL），否则或为 AUTO 调 NLP（NLP）。
     * NLP 失败、返回非法档位时退回 MEDIUM，并在响应里标 source=DEFAULT，前端据此提示“自动判定不可用”。
     * affectedScope 只认 SINGLE/MULTI/TEAM/ALL/UNKNOWN，缺省 SINGLE。
     */
    private UrgencyOutcome resolveUrgency(CreateTicketRequest req) {
        String hint = req.getUrgencyHint() == null ? null : req.getUrgencyHint().trim().toUpperCase(java.util.Locale.ROOT);
        if (hint != null && !hint.isEmpty() && !"AUTO".equals(hint)) {
            if (!URGENCIES.contains(hint)) {
                throw new BizException(ErrorCode.PARAM_INVALID, "urgencyHint 只能是 AUTO 或 LOW/MEDIUM/HIGH");
            }
            return new UrgencyOutcome(hint, "MANUAL", null, null);
        }

        String scope = normalizeScope(req.getAffectedScope());
        Map<String, Object> nlp = aiClient.classifyUrgency(req.getDescription(), scope);
        if (nlp == null) {
            log.info("NLP 紧急度判定不可用，按 MEDIUM 兜底");
            return new UrgencyOutcome("MEDIUM", "DEFAULT", null, null);
        }
        String urgency = toStr(nlp.get("urgency"));
        urgency = urgency == null ? null : urgency.toUpperCase(java.util.Locale.ROOT);
        List<?> keywords = nlp.get("keywords") instanceof List<?> list ? list : null;
        // NLP v1.4 的 basis 是对象（rule_ids/hit_words/scope/reason），取 reason 作为展示依据；
        // 旧版或模拟服务返回字符串时直接使用
        String basis;
        Object rawBasis = nlp.get("basis");
        if (rawBasis instanceof Map<?, ?> basisMap && basisMap.get("reason") != null) {
            basis = String.valueOf(basisMap.get("reason"));
        } else {
            basis = toStr(rawBasis);
        }
        if (!URGENCIES.contains(urgency)) {
            log.warn("NLP 返回非法档位 {}，按 MEDIUM 兜底", urgency);
            return new UrgencyOutcome("MEDIUM", "DEFAULT", keywords, basis);
        }
        return new UrgencyOutcome(urgency, "NLP", keywords, basis);
    }

    private String normalizeScope(String affectedScope) {
        if (affectedScope == null || affectedScope.isBlank()) {
            return "SINGLE";
        }
        String scope = affectedScope.trim().toUpperCase(java.util.Locale.ROOT);
        if (!SCOPES.contains(scope)) {
            throw new BizException(ErrorCode.PARAM_INVALID, "affectedScope 只能是 SINGLE/MULTI/TEAM/ALL/UNKNOWN");
        }
        return scope;
    }

    private static String joinKeywords(List<?> keywords) {
        if (keywords == null || keywords.isEmpty()) {
            return null;
        }
        return keywords.stream().map(String::valueOf)
                .collect(java.util.stream.Collectors.joining("、"));
    }

    private static String cut(String text, int max) {
        if (text == null) {
            return null;
        }
        return text.length() <= max ? text : text.substring(0, max);
    }

    private int defaultSla(String urgency) {
        switch (urgency) {
            case "HIGH":
                return 60;
            case "LOW":
                return 1440;
            default:
                return 240;
        }
    }

    /** 工单号从 ticket_seq 表原子取号：ON DUPLICATE KEY UPDATE 会对当日那行加行锁，
     *  并发请求串行拿到不同序号；比 select max 更可靠（后者读不到其他事务未提交的插入）。 */
    private String nextTicketNo() {
        java.time.LocalDate today = LocalDate.now(ZONE);
        jdbcTemplate.update(
                "INSERT INTO ticket_seq(seq_date, seq_val) VALUES (?, LAST_INSERT_ID(1)) "
                        + "ON DUPLICATE KEY UPDATE seq_val = LAST_INSERT_ID(seq_val + 1)", today);
        Long seq = jdbcTemplate.queryForObject("SELECT LAST_INSERT_ID()", Long.class);
        if (seq == null || seq < 1 || seq > 9999) {
            throw new BizException(ErrorCode.INTERNAL_ERROR, "当日工单量已达上限（9999），请先归档历史工单");
        }
        return "TK" + today.format(DAY) + "-" + String.format("%04d", seq);
    }

    /** 取号后插入；万一仍有冲突（极端并发或人工改过序列），换号重试几次 */
    private void insertWithTicketNo(Ticket ticket) {
        for (int attempt = 1; attempt <= 3; attempt++) {
            ticket.setTicketNo(nextTicketNo());
            try {
                ticketMapper.insert(ticket);
                return;
            } catch (DuplicateKeyException e) {
                ticket.setId(null); // 清掉自增主键，重试时重新插入
                log.warn("工单号冲突，第 {} 次重试：{}", attempt, ticket.getTicketNo());
            }
        }
        throw new BizException(ErrorCode.INTERNAL_ERROR, "工单号生成冲突，请稍后重试");
    }

    private Map<String, Object> buildCreateResponse(Ticket ticket) {
        String handlerName = null;
        SysUser handler = null;
        if (ticket.getHandlerId() != null) {
            handler = userMapper.selectById(ticket.getHandlerId());
            handlerName = handler == null ? null : handler.getRealName();
        }
        DispatchRecord lastDispatch = dispatchRecordMapper.selectOne(new LambdaQueryWrapper<DispatchRecord>()
                .eq(DispatchRecord::getTicketId, ticket.getId())
                .orderByDesc(DispatchRecord::getId)
                .last("LIMIT 1"));
        Map<String, Object> dispatch = new LinkedHashMap<>();
        dispatch.put("rule", lastDispatch == null ? dispatchService.ruleFor(ticket.getCategoryMajor())
                : lastDispatch.getHitRule());
        dispatch.put("dept", handler == null ? dispatchService.departmentFor(ticket.getCategoryMajor())
                : handler.getDept());
        dispatch.put("handler", handlerName);
        dispatch.put("type", lastDispatch == null ? null : lastDispatch.getDispatchType());

        Map<String, Object> data = new LinkedHashMap<>();
        data.put("ticketNo", ticket.getTicketNo());
        data.put("status", ticket.getStatus());
        data.put("category", ticket.getCategoryMajor());
        data.put("urgency", ticket.getUrgency());
        data.put("handlerId", ticket.getHandlerId());
        data.put("dispatch", dispatch);
        data.put("slaDeadline", iso(ticket.getSlaDeadline()));
        return data;
    }

    // ================= 查询 =================

    public PageResult<Map<String, Object>> list(long page, long size, String status, String category,
                                                String urgency, SysUser user) {
        Page<Ticket> pager = new Page<>(Math.max(page, 1), Math.min(Math.max(size, 1), 200));
        LambdaQueryWrapper<Ticket> wrapper = new LambdaQueryWrapper<Ticket>()
                .eq(status != null && !status.isBlank(), Ticket::getStatus, status)
                .eq(category != null && !category.isBlank(), Ticket::getCategoryMajor, category)
                .eq(urgency != null && !urgency.isBlank(), Ticket::getUrgency, urgency)
                // 紧急度按业务档位排序（字符串直接 DESC 会把 MEDIUM 排到 HIGH 前面）
                .last("ORDER BY FIELD(urgency, 'HIGH', 'MEDIUM', 'LOW'), create_time DESC");

        if ("REPORTER".equals(user.getRole())) {
            wrapper.eq(Ticket::getReporterId, user.getId());
        } else if ("HANDLER".equals(user.getRole())) {
            // 处理人可见：本人被分派的工单 + 本部门负责类别的未分派待受理工单
            List<String> poolCategories = dispatchService.categoriesForDept(user.getDept());
            wrapper.and(w -> {
                w.eq(Ticket::getHandlerId, user.getId());
                if (!poolCategories.isEmpty()) {
                    w.or(q -> q.isNull(Ticket::getHandlerId)
                            .eq(Ticket::getStatus, "PENDING")
                            .in(Ticket::getCategoryMajor, poolCategories));
                }
            });
        }

        Page<Ticket> result = ticketMapper.selectPage(pager, wrapper);
        List<Map<String, Object>> records = new ArrayList<>();
        for (Ticket t : result.getRecords()) {
            records.add(brief(t));
        }

        PageResult<Map<String, Object>> pageResult = new PageResult<>();
        pageResult.setTotal(result.getTotal());
        pageResult.setPage(result.getCurrent());
        pageResult.setSize(result.getSize());
        pageResult.setRecords(records);
        return pageResult;
    }

    private Map<String, Object> brief(Ticket t) {
        Map<String, Object> item = new LinkedHashMap<>();
        item.put("ticketNo", t.getTicketNo());
        item.put("category", t.getCategoryMajor());
        item.put("labelSub", t.getLabelSub());
        item.put("urgency", t.getUrgency());
        item.put("status", t.getStatus());
        item.put("description", t.getDescription());
        item.put("isOverdue", t.getIsOverdue());
        item.put("createTime", iso(t.getCreateTime()));
        item.put("slaDeadline", iso(t.getSlaDeadline()));
        SysUser handler = t.getHandlerId() == null ? null : userMapper.selectById(t.getHandlerId());
        item.put("handler", handler == null ? null : handler.getRealName());
        item.put("handlerDept", handler == null ? null : handler.getDept());
        SysUser reporter = t.getReporterId() == null ? null : userMapper.selectById(t.getReporterId());
        item.put("reporter", reporter == null ? null : reporter.getRealName());
        item.put("reporterDept", reporter == null ? null : reporter.getDept());
        return item;
    }

    public Map<String, Object> detail(String ticketNo, SysUser user) {
        Ticket ticket = getByNo(ticketNo);
        checkScope(ticket, user);

        Map<String, Object> data = new LinkedHashMap<>();
        data.put("ticketNo", ticket.getTicketNo());
        data.put("labelSub", ticket.getLabelSub());
        data.put("category", ticket.getCategoryMajor());
        data.put("urgency", ticket.getUrgency());
        Map<String, Object> urgencyDetail = new LinkedHashMap<>();
        urgencyDetail.put("source", ticket.getUrgencySource());
        urgencyDetail.put("basis", ticket.getUrgencyBasis());
        urgencyDetail.put("keywords", ticket.getUrgencyKeywords() == null ? List.of()
                : List.of(ticket.getUrgencyKeywords().split("、")));
        data.put("urgencyDetail", urgencyDetail);
        data.put("description", ticket.getDescription());
        data.put("status", ticket.getStatus());
        data.put("statusText", STATUS_CN.get(ticket.getStatus()));
        data.put("deviceType", ticket.getDeviceType());
        data.put("reporterId", ticket.getReporterId());
        data.put("handlerId", ticket.getHandlerId());
        SysUser reporter = ticket.getReporterId() == null ? null : userMapper.selectById(ticket.getReporterId());
        SysUser handler = ticket.getHandlerId() == null ? null : userMapper.selectById(ticket.getHandlerId());
        data.put("reporter", reporter == null ? null : reporter.getRealName());
        data.put("reporterDept", reporter == null ? null : reporter.getDept());
        data.put("handler", handler == null ? null : handler.getRealName());
        data.put("handlerDept", handler == null ? null : handler.getDept());
        data.put("targetDept", dispatchService.departmentFor(ticket.getCategoryMajor()));
        List<DispatchRecord> dispatchRecords = dispatchRecordMapper.selectList(
                new LambdaQueryWrapper<DispatchRecord>()
                        .eq(DispatchRecord::getTicketId, ticket.getId())
                        .orderByDesc(DispatchRecord::getId)
                        .last("LIMIT 1"));
        if (ticket.getHandlerId() != null && !dispatchRecords.isEmpty()) {
            DispatchRecord dr = dispatchRecords.get(0);
            // 只展示与当前处理人一致的派单记录，避免工单被重新受理后仍显示旧的自动分派信息
            if (ticket.getHandlerId().equals(dr.getNewHandlerId())) {
                data.put("dispatchRule", dr.getHitRule());
                data.put("dispatchType", dr.getDispatchType());
                data.put("dispatchAt", iso(dr.getCreateTime()));
            }
        }
        data.put("acceptTime", iso(ticket.getAcceptTime()));
        data.put("finishTime", iso(ticket.getFinishTime()));
        data.put("slaDeadline", iso(ticket.getSlaDeadline()));
        data.put("returnCount", ticket.getReturnCount());
        data.put("isOverdue", ticket.getIsOverdue());
        data.put("createTime", iso(ticket.getCreateTime()));

        CvResult cv = cvResultMapper.selectOne(new LambdaQueryWrapper<CvResult>()
                .eq(CvResult::getTicketId, ticket.getId()).orderByDesc(CvResult::getId).last("LIMIT 1"));
        if (cv != null) {
            Map<String, Object> cvMap = new LinkedHashMap<>();
            cvMap.put("top1Label", cv.getTop1Label());
            cvMap.put("top1Prob", cv.getTop1Prob());
            cvMap.put("top2Label", cv.getTop2Label());
            cvMap.put("top2Prob", cv.getTop2Prob());
            cvMap.put("top3Label", cv.getTop3Label());
            cvMap.put("top3Prob", cv.getTop3Prob());
            cvMap.put("confidence", cv.getConfidence());
            cvMap.put("finalLabel", cv.getFinalLabel());
            cvMap.put("reviewStatus", cv.getReviewStatus());
            cvMap.put("degraded", cv.getDegraded());
            cvMap.put("isNonfault", cv.getIsNonfault());
            cvMap.put("modelVersion", cv.getModelVersion());
            cvMap.put("costMs", cv.getCostMs());
            data.put("cvResult", cvMap);
        }

        List<TicketAttachment> attachments = attachmentMapper.selectList(
                new LambdaQueryWrapper<TicketAttachment>().eq(TicketAttachment::getTicketId, ticket.getId()));
        List<Map<String, Object>> files = new ArrayList<>();
        for (TicketAttachment a : attachments) {
            Map<String, Object> item = new LinkedHashMap<>();
            item.put("attachType", a.getAttachType());
            item.put("objectKey", a.getObjectKey());
            item.put("bucket", a.getBucket());
            item.put("size", a.getFileSize());
            item.put("url", "/api/file/raw?objectKey=" + java.net.URLEncoder.encode(
                    a.getObjectKey() == null ? "" : a.getObjectKey(), java.nio.charset.StandardCharsets.UTF_8));
            item.put("uploadTime", iso(a.getUploadTime()));
            files.add(item);
        }
        data.put("attachments", files);

        List<OperationLog> logs = operationLogMapper.selectList(new LambdaQueryWrapper<OperationLog>()
                .eq(OperationLog::getObjectType, "TICKET")
                .eq(OperationLog::getObjectId, ticket.getTicketNo())
                .orderByAsc(OperationLog::getCreateTime));
        List<Map<String, Object>> timeline = new ArrayList<>();
        for (OperationLog l : logs) {
            String operatorName = null;
            if (l.getOperatorId() != null) {
                SysUser op = userMapper.selectById(l.getOperatorId());
                operatorName = op == null ? null : op.getRealName();
            }
            Map<String, Object> item = new LinkedHashMap<>();
            item.put("action", l.getActionType());
            item.put("operatorId", l.getOperatorId());
            item.put("operatorName", operatorName);
            item.put("before", l.getBeforeValue());
            item.put("after", l.getAfterValue());
            item.put("time", iso(l.getCreateTime()));
            timeline.add(item);
        }
        data.put("timeline", timeline);

        List<HandleRecord> handles = handleRecordMapper.selectList(new LambdaQueryWrapper<HandleRecord>()
                .eq(HandleRecord::getTicketId, ticket.getId())
                .orderByDesc(HandleRecord::getId).last("LIMIT 1"));
        if (!handles.isEmpty() && handles.get(0).getOpinion() != null) {
            data.put("resultOpinion", handles.get(0).getOpinion());
        }

        TicketRating rating = ratingMapper.selectOne(new LambdaQueryWrapper<TicketRating>()
                .eq(TicketRating::getTicketId, ticket.getId()));
        if (rating != null) {
            Map<String, Object> rateMap = new LinkedHashMap<>();
            rateMap.put("score", rating.getScore());
            rateMap.put("content", rating.getContent());
            rateMap.put("isAuto", rating.getIsAuto());
            rateMap.put("ratingTime", iso(rating.getRatingTime()));
            data.put("rating", rateMap);
        }
        return data;
    }

    // ================= 状态流转 =================

    @Transactional(rollbackFor = Exception.class)
    public Map<String, Object> transition(String ticketNo, TransitionRequest req, SysUser user) {
        Ticket ticket = getByNo(ticketNo);
        checkScope(ticket, user);
        String to = req.getTo() == null ? "" : req.getTo().toUpperCase();
        String from = req.getFrom();
        if (from != null && !from.equals(ticket.getStatus())) {
            throw new BizException(ErrorCode.STATE_TRANSITION_INVALID,
                    "当前状态（" + STATUS_CN.getOrDefault(ticket.getStatus(), ticket.getStatus()) + "）已变化，请刷新后重试");
        }
        if (to.equals(ticket.getStatus())) {
            return Map.of("status", ticket.getStatus(), "statusText", STATUS_CN.get(ticket.getStatus()));
        }
        boolean adminClose = "ADMIN".equals(user.getRole())
                && "CANCELLED".equals(to)
                && Set.of("PENDING", "ASSIGNED", "PROCESSING").contains(ticket.getStatus());
        if (!adminClose && !ALLOWED.getOrDefault(ticket.getStatus(), Set.of()).contains(to)) {
            throw new BizException(ErrorCode.STATE_TRANSITION_INVALID,
                    "当前状态（" + STATUS_CN.getOrDefault(ticket.getStatus(), ticket.getStatus()) + "）不允许该操作");
        }

        String before = ticket.getStatus();
        LocalDateTime now = LocalDateTime.now();
        boolean claimed = false;
        int newReturnCount = ticket.getReturnCount() == null ? 0 : ticket.getReturnCount();
        String closeReason = null;
        switch (to) {
            case "CANCELLED":
                if ("ADMIN".equals(user.getRole())) {
                    if (req.getOpinion() == null || req.getOpinion().isBlank()) {
                        throw new BizException(ErrorCode.PARAM_INVALID, "关闭工单必须填写原因");
                    }
                    closeReason = req.getOpinion().trim();
                } else if (!"REPORTER".equals(user.getRole()) || !user.getId().equals(ticket.getReporterId())) {
                    throw new BizException(ErrorCode.FORBIDDEN, "仅报修人本人可撤销工单，或由管理员关闭工单");
                }
                break;
            case "PROCESSING":
                if (ticket.getHandlerId() == null) {
                    // 待受理池抢单：条件更新保证多个处理人同时受理时只有一人成功
                    if (!"HANDLER".equals(user.getRole())) {
                        throw new BizException(ErrorCode.FORBIDDEN, "仅处理人可受理待受理工单");
                    }
                    int updated = ticketMapper.update(null, new LambdaUpdateWrapper<Ticket>()
                            .eq(Ticket::getId, ticket.getId())
                            .eq(Ticket::getStatus, "PENDING")
                            .isNull(Ticket::getHandlerId)
                            .set(Ticket::getHandlerId, user.getId())
                            .set(Ticket::getStatus, "PROCESSING")
                            .set(Ticket::getAcceptTime, now));
                    if (updated == 0) {
                        throw new BizException(ErrorCode.STATE_TRANSITION_INVALID,
                                "该工单已被其他处理人受理，请刷新列表");
                    }
                    claimed = true;
                    ticket.setHandlerId(user.getId());
                } else {
                    requireHandler(ticket, user);
                }
                ticket.setAcceptTime(now);
                break;
            case "PENDING":
                requireHandler(ticket, user);
                int count = ticket.getReturnCount() == null ? 0 : ticket.getReturnCount();
                if (count >= 2) {
                    throw new BizException(ErrorCode.RETURN_LIMIT_EXCEEDED,
                            "已退回 2 次，须由管理员改派或关闭");
                }
                if (req.getOpinion() == null || req.getOpinion().isBlank()) {
                    throw new BizException(ErrorCode.PARAM_INVALID, "退回必须填写原因");
                }
                newReturnCount = count + 1;
                ticket.setReturnCount(newReturnCount);
                LocalDateTime returnStart = ticket.getAcceptTime();
                // 退回后回到共享池，必须释放原处理人和受理时间，否则其他处理人无法受理
                ticket.setHandlerId(null);
                ticket.setAcceptTime(null);
                HandleRecord back = new HandleRecord();
                back.setTicketId(ticket.getId());
                back.setOperatorId(user.getId());
                back.setOpinion(req.getOpinion());
                back.setReturnReason(req.getOpinion());
                back.setStartTime(returnStart);
                back.setEndTime(now);
                back.setCreateTime(now);
                handleRecordMapper.insert(back);
                break;
            case "DONE":
                requireHandler(ticket, user);
                if (req.getOpinion() == null || req.getOpinion().isBlank()) {
                    throw new BizException(ErrorCode.PARAM_INVALID, "完成必须填写处理意见");
                }
                ticket.setFinishTime(now);
                HandleRecord done = new HandleRecord();
                done.setTicketId(ticket.getId());
                done.setOperatorId(user.getId());
                done.setOpinion(req.getOpinion());
                done.setStartTime(ticket.getAcceptTime());
                done.setEndTime(now);
                done.setCreateTime(now);
                handleRecordMapper.insert(done);
                break;
            case "ASSIGNED":
                requireAdmin(user);
                break;
            default:
                throw new BizException(ErrorCode.STATE_TRANSITION_INVALID, "不支持流转到 " + to);
        }

        ticket.setStatus(to);
        if ("PENDING".equals(to)) {
            // MyBatis-Plus 的 updateById 默认忽略 null，处理人和受理时间必须显式 set 才能清空
            ticketMapper.update(null, new LambdaUpdateWrapper<Ticket>()
                    .eq(Ticket::getId, ticket.getId())
                    .set(Ticket::getStatus, "PENDING")
                    .set(Ticket::getHandlerId, null)
                    .set(Ticket::getAcceptTime, null)
                    .set(Ticket::getReturnCount, newReturnCount));
        } else if (!claimed) {
            ticketMapper.updateById(ticket);
        }
        Long logId = logService.write(user.getId(), "TRANSITION", "TICKET", ticket.getTicketNo(), before, to);
        if (adminClose) {
            // 关闭原因单独落一条日志，便于追溯；状态本身仍复用 CANCELLED
            logService.write(user.getId(), "CLOSE", "TICKET", ticket.getTicketNo(), before, closeReason);
        }

        Map<String, Object> data = new LinkedHashMap<>();
        data.put("status", to);
        data.put("statusText", STATUS_CN.get(to));
        data.put("logId", logId);
        return data;
    }

    @Transactional(rollbackFor = Exception.class)
    public Map<String, Object> finish(String ticketNo, ResultRequest req, SysUser user) {
        Ticket ticket = getByNo(ticketNo);
        checkScope(ticket, user);
        if (!"PROCESSING".equals(ticket.getStatus())) {
            throw new BizException(ErrorCode.STATE_TRANSITION_INVALID,
                    "当前状态（" + STATUS_CN.getOrDefault(ticket.getStatus(), ticket.getStatus()) + "）不允许提交处理结果");
        }
        requireHandler(ticket, user);

        LocalDateTime now = LocalDateTime.now();
        HandleRecord record = new HandleRecord();
        record.setTicketId(ticket.getId());
        record.setOperatorId(user.getId());
        record.setOpinion(req.getOpinion());
        record.setStartTime(ticket.getAcceptTime());
        record.setEndTime(now);
        record.setCreateTime(now);
        handleRecordMapper.insert(record);

        if (req.getPhotoIds() != null && !req.getPhotoIds().isEmpty()) {
            if (req.getPhotoIds().size() > 3) {
                throw new BizException(ErrorCode.PARAM_INVALID, "完成照片最多 3 张");
            }
            for (String fileId : req.getPhotoIds()) {
                FileService.StoredFile file = fileService.resolve(fileId, user.getId(), "ADMIN".equals(user.getRole()));
                if (file == null) {
                    continue;
                }
                TicketAttachment photo = new TicketAttachment();
                photo.setTicketId(ticket.getId());
                photo.setAttachType("COMPLETION_PHOTO");
                photo.setBucket(file.getBucket());
                photo.setObjectKey(file.getObjectKey());
                photo.setUploaderId(user.getId());
                photo.setFileSize(file.getSize() == null ? 0 : file.getSize().intValue());
                photo.setChecksum(file.getChecksum());
                photo.setUploadTime(now);
                attachmentMapper.insert(photo);
                fileService.release(fileId);
            }
        }

        ticket.setStatus("DONE");
        ticket.setFinishTime(now);
        ticketMapper.updateById(ticket);
        logService.write(user.getId(), "TRANSITION", "TICKET", ticket.getTicketNo(), "PROCESSING", "DONE");

        Map<String, Object> data = new LinkedHashMap<>();
        data.put("status", "DONE");
        data.put("finishTime", iso(now));
        return data;
    }

    @Transactional(rollbackFor = Exception.class)
    public Map<String, Object> rate(String ticketNo, RateRequest req, SysUser user) {
        Ticket ticket = getByNo(ticketNo);
        checkScope(ticket, user);
        if (!"DONE".equals(ticket.getStatus())) {
            throw new BizException(ErrorCode.STATE_TRANSITION_INVALID, "仅已完成的工单可以评价");
        }
        if (!user.getId().equals(ticket.getReporterId())) {
            throw new BizException(ErrorCode.FORBIDDEN, "仅报修人本人可以评价");
        }
        TicketRating exists = ratingMapper.selectOne(new LambdaQueryWrapper<TicketRating>()
                .eq(TicketRating::getTicketId, ticket.getId()));
        if (exists != null) {
            return Map.of("status", ticket.getStatus(), "isAuto", exists.getIsAuto());
        }

        TicketRating rating = new TicketRating();
        rating.setTicketId(ticket.getId());
        rating.setScore(req.getScore());
        rating.setContent(req.getContent());
        rating.setIsAuto(0);
        rating.setRatingTime(LocalDateTime.now());
        ratingMapper.insert(rating);

        ticket.setStatus("RATED");
        ticketMapper.updateById(ticket);
        logService.write(user.getId(), "TRANSITION", "TICKET", ticket.getTicketNo(), "DONE", "RATED");

        Map<String, Object> data = new LinkedHashMap<>();
        data.put("status", "RATED");
        data.put("isAuto", 0);
        return data;
    }

    @Transactional(rollbackFor = Exception.class)
    public Map<String, Object> manualDispatch(DispatchRequest req, SysUser user) {
        requireAdmin(user);
        Ticket ticket = getByNo(req.getTicketId());
        if (Set.of("DONE", "RATED", "CANCELLED").contains(ticket.getStatus())) {
            throw new BizException(ErrorCode.STATE_TRANSITION_INVALID, "已结束的工单不能派单或改派");
        }
        SysUser handler = userMapper.selectById(req.getHandlerId());
        if (handler == null || !"HANDLER".equals(handler.getRole()) || !"ACTIVE".equals(handler.getStatus())) {
            throw new BizException(ErrorCode.PARAM_INVALID, "处理人不存在或已停用");
        }

        Long prev = ticket.getHandlerId();
        DispatchRecord record = new DispatchRecord();
        record.setTicketId(ticket.getId());
        record.setDispatchType("MANUAL");
        record.setPrevHandlerId(prev);
        record.setNewHandlerId(handler.getId());
        record.setReason(req.getReason());
        record.setOperatorId(user.getId());
        record.setCreateTime(LocalDateTime.now());
        dispatchRecordMapper.insert(record);

        ticket.setHandlerId(handler.getId());
        // 管理员指派后进入“已分派”，由被指派人确认受理；改派时也重新走受理确认
        ticket.setStatus("ASSIGNED");
        ticket.setAcceptTime(null);
        ticketMapper.updateById(ticket);
        logService.write(user.getId(), prev == null ? "DISPATCH" : "REASSIGN", "TICKET",
                ticket.getTicketNo(), prev == null ? null : String.valueOf(prev),
                String.valueOf(handler.getId()));

        Map<String, Object> data = new LinkedHashMap<>();
        data.put("status", ticket.getStatus());
        data.put("dept", handler.getDept());
        data.put("handler", handler.getRealName());
        return data;
    }

    // ================= 校验与工具 =================

    public Ticket getByNo(String ticketNo) {
        Ticket ticket = ticketMapper.selectOne(new LambdaQueryWrapper<Ticket>()
                .eq(Ticket::getTicketNo, ticketNo));
        if (ticket == null) {
            throw new BizException(ErrorCode.PARAM_INVALID, "工单不存在：" + ticketNo);
        }
        return ticket;
    }

    private void checkScope(Ticket ticket, SysUser user) {
        switch (user.getRole()) {
            case "ADMIN":
                return;
            case "REPORTER":
                if (!user.getId().equals(ticket.getReporterId())) {
                    throw new BizException(ErrorCode.FORBIDDEN, "只能查看本人提交的工单");
                }
                return;
            case "HANDLER":
                if (user.getId().equals(ticket.getHandlerId())) {
                    return;
                }
                // 未分派的待受理工单，只允许目标部门的处理人查看和受理
                if (ticket.getHandlerId() == null && "PENDING".equals(ticket.getStatus())
                        && dispatchService.departmentFor(ticket.getCategoryMajor()).equals(user.getDept())) {
                    return;
                }
                throw new BizException(ErrorCode.FORBIDDEN, "只能查看本部门待受理工单或分派给本人的工单");
            default:
                throw new BizException(ErrorCode.FORBIDDEN, "角色无访问权限");
        }
    }

    private void requireHandler(Ticket ticket, SysUser user) {
        if ("ADMIN".equals(user.getRole())) {
            return;
        }
        if (!"HANDLER".equals(user.getRole()) || !user.getId().equals(ticket.getHandlerId())) {
            throw new BizException(ErrorCode.FORBIDDEN, "仅当前处理人可执行该操作");
        }
    }

    private void requireAdmin(SysUser user) {
        if (!"ADMIN".equals(user.getRole())) {
            throw new BizException(ErrorCode.FORBIDDEN, "仅管理员可执行该操作");
        }
    }

    private String iso(LocalDateTime time) {
        return time == null ? null : time.withNano(0).atZone(ZONE).toOffsetDateTime().toString();
    }

    private String toStr(Object value) {
        return value == null ? null : String.valueOf(value);
    }

    private int toInt(Object value, int defaultValue) {
        if (value == null) {
            return defaultValue;
        }
        try {
            return Integer.parseInt(String.valueOf(value));
        } catch (NumberFormatException e) {
            return defaultValue;
        }
    }

    /** CV 的 is_nonfault 可能是布尔，也可能是 0/1 */
    private boolean toBool(Object value) {
        if (value instanceof Boolean b) {
            return b;
        }
        if (value instanceof Number n) {
            return n.intValue() != 0;
        }
        return value != null && "true".equalsIgnoreCase(String.valueOf(value));
    }

    /** 本次识别的中间结果 */
    private static class CvOutcome {
        private boolean hasResult;
        private boolean degraded;
        /** 降级原因，回给前端提示“请手动选择类别” */
        private String degradeReason;
        private boolean corrected;
        /** 1=无关或非故障图片，归 OTHER 且不计入准确率 */
        private boolean nonfault;
        private String reviewStatus = "NONE";
        private String label;
        private BigDecimal confidence;
        private String top1;
        private BigDecimal top1Prob;
        private String top2;
        private BigDecimal top2Prob;
        private String top3;
        private BigDecimal top3Prob;
        private List<Map<String, Object>> top3List = new ArrayList<>();
        private String modelVersion;
        private int costMs;
    }

    /** NLP 紧急度判定的结果，带上档位来源与判定依据 */
    private static class UrgencyOutcome {
        private final String urgency;
        /** MANUAL=用户指定，NLP=模型判定，DEFAULT=模型不可用按 MEDIUM 兜底 */
        private final String source;
        private final List<?> keywords;
        private final String basis;

        UrgencyOutcome(String urgency, String source, List<?> keywords, String basis) {
            this.urgency = urgency;
            this.source = source;
            this.keywords = keywords;
            this.basis = basis;
        }
    }
}
