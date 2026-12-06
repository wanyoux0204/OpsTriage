package com.itops.ticket.entity;

import com.baomidou.mybatisplus.annotation.IdType;
import com.baomidou.mybatisplus.annotation.TableId;
import com.baomidou.mybatisplus.annotation.TableLogic;
import com.baomidou.mybatisplus.annotation.TableName;
import lombok.Data;

import java.time.LocalDateTime;

@Data
@TableName("ticket")
public class Ticket {

    @TableId(type = IdType.AUTO)
    private Long id;
    /** 工单号 TK+日期+4 位序号，对外唯一标识 */
    private String ticketNo;
    private Long reporterId;
    private String deviceType;
    /** CV 细标签 */
    private String labelSub;
    /** 大类 DEVICE/NETWORK/ENVIRONMENT/OTHER */
    private String categoryMajor;
    /** LOW/MEDIUM/HIGH */
    private String urgency;
    /** 紧急度来源 NLP/MANUAL/DEFAULT */
    private String urgencySource;
    /** 紧急度判定依据（NLP reason） */
    private String urgencyBasis;
    /** 紧急度命中关键词，顿号分隔 */
    private String urgencyKeywords;
    /** 故障描述 ≤50 字 */
    private String description;
    /** PENDING/ASSIGNED/PROCESSING/DONE/RATED/CANCELLED */
    private String status;
    private Long handlerId;
    private LocalDateTime acceptTime;
    private LocalDateTime finishTime;
    private LocalDateTime slaDeadline;
    private Integer returnCount;
    private Integer isOverdue;

    @TableLogic(value = "0", delval = "1")
    private Integer isDeleted;

    private LocalDateTime createTime;
}
