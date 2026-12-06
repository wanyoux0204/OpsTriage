package com.itops.ticket.controller;

import com.itops.ticket.common.PageResult;
import com.itops.ticket.common.Result;
import com.itops.ticket.common.UserContext;
import com.itops.ticket.dto.CreateTicketRequest;
import com.itops.ticket.dto.DispatchRequest;
import com.itops.ticket.dto.RateRequest;
import com.itops.ticket.dto.ResultRequest;
import com.itops.ticket.dto.TransitionRequest;
import com.itops.ticket.service.TicketService;
import jakarta.validation.Valid;
import lombok.RequiredArgsConstructor;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.PutMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import java.util.Map;

@RestController
@RequestMapping("/api/ticket")
@RequiredArgsConstructor
public class TicketController {

    private final TicketService ticketService;

    /** P1-R01 创建工单（携带幂等键与已上传附件 fileId） */
    @PostMapping("/create")
    public Result<Map<String, Object>> create(@Valid @RequestBody CreateTicketRequest req) {
        return Result.ok(ticketService.create(req, UserContext.require()));
    }

    /** P1-R03、P1-R05 工单列表，按角色过滤数据范围 */
    @GetMapping("/list")
    public Result<PageResult<Map<String, Object>>> list(
            @RequestParam(defaultValue = "1") long page,
            @RequestParam(defaultValue = "10") long size,
            @RequestParam(required = false) String status,
            @RequestParam(required = false) String category,
            @RequestParam(required = false) String urgency) {
        return Result.ok(ticketService.list(page, size, status, category, urgency, UserContext.require()));
    }

    /** P1-R05 工单详情（识别结果、附件、流转时间线） */
    @GetMapping("/{id}")
    public Result<Map<String, Object>> detail(@PathVariable String id) {
        return Result.ok(ticketService.detail(id, UserContext.require()));
    }

    /** P1-R04 分派与改派 */
    @PostMapping("/dispatch")
    public Result<Map<String, Object>> dispatch(@Valid @RequestBody DispatchRequest req) {
        return Result.ok(ticketService.manualDispatch(req, UserContext.require()));
    }

    /** P1-R05 状态流转 */
    @PostMapping("/{id}/transition")
    public Result<Map<String, Object>> transition(@PathVariable String id,
                                                  @RequestBody TransitionRequest req) {
        return Result.ok(ticketService.transition(id, req, UserContext.require()));
    }

    /** P1-R06 提交处理结果（处理意见 + 完成照片） */
    @PutMapping("/{id}/result")
    public Result<Map<String, Object>> result(@PathVariable String id,
                                              @Valid @RequestBody ResultRequest req) {
        return Result.ok(ticketService.finish(id, req, UserContext.require()));
    }

    /** P1-R05、P1-R06 评价 */
    @PostMapping("/{id}/rate")
    public Result<Map<String, Object>> rate(@PathVariable String id, @Valid @RequestBody RateRequest req) {
        return Result.ok(ticketService.rate(id, req, UserContext.require()));
    }
}
