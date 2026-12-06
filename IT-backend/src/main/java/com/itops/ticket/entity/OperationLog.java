package com.itops.ticket.entity;

import com.baomidou.mybatisplus.annotation.IdType;
import com.baomidou.mybatisplus.annotation.TableId;
import com.baomidou.mybatisplus.annotation.TableName;
import lombok.Data;

import java.time.LocalDateTime;

@Data
@TableName("operation_log")
public class OperationLog {

    @TableId(type = IdType.AUTO)
    private Long id;
    private Long operatorId;
    /** LOGIN/SUBMIT/DISPATCH/REASSIGN/TRANSITION/CONFIG/EXPORT/USER_CHANGE/DELETE/CV_DEGRADED */
    private String actionType;
    /** TICKET/USER/CONFIG */
    private String objectType;
    /** 对象标识，工单为工单号 */
    private String objectId;
    private String beforeValue;
    private String afterValue;
    private String ip;
    private LocalDateTime createTime;
}
