package com.itops.ticket.dto;

import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Size;
import lombok.Data;

import java.util.List;

@Data
public class ResultRequest {

    @NotBlank(message = "处理意见不能为空")
    @Size(max = 500, message = "处理意见不能超过 500 字")
    private String opinion;

    /** 完成照片的 fileId 列表，最多 3 张 */
    private List<String> photoIds;
}
