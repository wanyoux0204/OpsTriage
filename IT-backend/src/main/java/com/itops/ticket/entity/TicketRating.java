package com.itops.ticket.entity;

import com.baomidou.mybatisplus.annotation.IdType;
import com.baomidou.mybatisplus.annotation.TableId;
import com.baomidou.mybatisplus.annotation.TableName;
import lombok.Data;

import java.time.LocalDateTime;

@Data
@TableName("ticket_rating")
public class TicketRating {

    @TableId(type = IdType.AUTO)
    private Long id;
    private Long ticketId;
    /** 评分 1-5 */
    private Integer score;
    private String content;
    /** 1=7 日未评价自动评价 */
    private Integer isAuto;
    private LocalDateTime ratingTime;
}
