package com.itops.ticket.entity;

import com.baomidou.mybatisplus.annotation.IdType;
import com.baomidou.mybatisplus.annotation.TableId;
import com.baomidou.mybatisplus.annotation.TableName;
import lombok.Data;

import java.time.LocalDateTime;

@Data
@TableName("ticket_attachment")
public class TicketAttachment {

    @TableId(type = IdType.AUTO)
    private Long id;
    private Long ticketId;
    /** FAULT_SCREENSHOT / COMPLETION_PHOTO */
    private String attachType;
    private String bucket;
    private String objectKey;
    private Long uploaderId;
    private Integer fileSize;
    private String checksum;
    private LocalDateTime uploadTime;
}
