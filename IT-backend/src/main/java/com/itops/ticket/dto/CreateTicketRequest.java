package com.itops.ticket.dto;

import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Size;
import lombok.Data;

@Data
public class CreateTicketRequest {

    /** 幂等键，网络重发时返回同一工单号 */
    @NotBlank(message = "idempotencyKey 不能为空")
    private String idempotencyKey;

    /** 已上传附件的 fileId（/api/file/upload 返回） */
    private String fileId;

    @NotBlank(message = "故障描述不能为空")
    @Size(max = 50, message = "故障描述不能超过 50 字")
    private String description;

    /** 报修人确认后的类别，缺省取识别结论 */
    private String category;

    /** AUTO 表示由 NLP 判定，也可直接给 LOW/MEDIUM/HIGH */
    private String urgencyHint;

    /** 受影响范围，传给 NLP：SINGLE/MULTI/TEAM/ALL/UNKNOWN，缺省 SINGLE */
    private String affectedScope;

    /** PC/显示器/打印机/网络 */
    private String deviceType;

    /** 疑似重复工单时，二次确认后传 true */
    private Boolean confirmDuplicate;
}
