package com.itops.ticket.dto;

import lombok.Data;

@Data
public class TransitionRequest {

    /** 当前状态，由前端回传，用于校验并发与非法跳转 */
    private String from;
    private String to;
    /** 处理意见；完成、退回时必填 */
    private String opinion;
}
