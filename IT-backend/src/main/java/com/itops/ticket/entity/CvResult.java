package com.itops.ticket.entity;

import com.baomidou.mybatisplus.annotation.IdType;
import com.baomidou.mybatisplus.annotation.TableId;
import com.baomidou.mybatisplus.annotation.TableName;
import lombok.Data;

import java.math.BigDecimal;
import java.time.LocalDateTime;

@Data
@TableName("cv_result")
public class CvResult {

    @TableId(type = IdType.AUTO)
    private Long id;
    private Long ticketId;
    private String top1Label;
    private BigDecimal top1Prob;
    private String top2Label;
    private BigDecimal top2Prob;
    private String top3Label;
    private BigDecimal top3Prob;
    private BigDecimal confidence;
    /** 采信类别，人工修正后取用户值 */
    private String finalLabel;
    private Integer isManualCorrected;
    /** 1=识别服务降级 */
    private Integer degraded;
    /** NONE/LOW_CONFIDENCE/CORRECTED */
    private String reviewStatus;
    /** 1=无关或非故障图片 */
    private Integer isNonfault;
    private String modelVersion;
    private Integer costMs;
    private LocalDateTime createTime;
}
