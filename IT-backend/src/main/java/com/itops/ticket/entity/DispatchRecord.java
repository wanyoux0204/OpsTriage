package com.itops.ticket.entity;

import com.baomidou.mybatisplus.annotation.IdType;
import com.baomidou.mybatisplus.annotation.TableId;
import com.baomidou.mybatisplus.annotation.TableName;
import lombok.Data;

import java.time.LocalDateTime;

@Data
@TableName("dispatch_record")
public class DispatchRecord {

    @TableId(type = IdType.AUTO)
    private Long id;
    private Long ticketId;
    /** 命中规则编号，如 R-NET-01 */
    private String hitRule;
    /** AUTO / MANUAL */
    private String dispatchType;
    private Long prevHandlerId;
    private Long newHandlerId;
    /** 改派原因，MANUAL 必填 */
    private String reason;
    private Long operatorId;
    private LocalDateTime createTime;
}
