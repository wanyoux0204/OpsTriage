package com.itops.ticket.entity;

import com.baomidou.mybatisplus.annotation.IdType;
import com.baomidou.mybatisplus.annotation.TableId;
import com.baomidou.mybatisplus.annotation.TableName;
import lombok.Data;

import java.time.LocalDateTime;

@Data
@TableName("sys_config")
public class SysConfig {

    @TableId(type = IdType.AUTO)
    private Long id;
    /** 如 CV_CONFIDENCE_THRESHOLD / DISPATCH_RULE_NETWORK / SLA_HIGH_MINUTES */
    private String configKey;
    private String configValue;
    /** 仅对新工单生效 */
    private String effectiveScope;
    private Long modifierId;
    private LocalDateTime modifyTime;
}
