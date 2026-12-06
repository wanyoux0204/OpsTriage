package com.itops.ticket.mapper;

import com.baomidou.mybatisplus.core.mapper.BaseMapper;
import com.itops.ticket.entity.Ticket;
import org.apache.ibatis.annotations.Mapper;
import org.apache.ibatis.annotations.Param;
import org.apache.ibatis.annotations.Select;

@Mapper
public interface TicketMapper extends BaseMapper<Ticket> {

    /** 取当天已用的最大工单号，用于生成 TK+日期+4 位序号 */
    @Select("SELECT MAX(ticket_no) FROM ticket WHERE ticket_no LIKE CONCAT(#{prefix}, '%')")
    String selectMaxTicketNo(@Param("prefix") String prefix);
}
