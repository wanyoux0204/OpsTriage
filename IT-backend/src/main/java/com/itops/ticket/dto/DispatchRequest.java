package com.itops.ticket.dto;

import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Size;
import lombok.Data;

@Data
public class DispatchRequest {

    @NotBlank(message = "工单号不能为空")
    private String ticketId;

    @NotNull(message = "处理人不能为空")
    private Long handlerId;

    /** 改派原因，MANUAL 必填 */
    @NotBlank(message = "改派原因不能为空")
    @Size(max = 200, message = "改派原因不能超过 200 字")
    private String reason;
}
