package com.itops.ticket.controller;

import com.itops.ticket.common.Result;
import com.itops.ticket.common.UserContext;
import com.itops.ticket.service.FileService;
import lombok.RequiredArgsConstructor;
import org.springframework.core.io.FileSystemResource;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.multipart.MultipartFile;

import java.util.Map;

@RestController
@RequestMapping("/api/file")
@RequiredArgsConstructor
public class FileController {

    private final FileService fileService;

    @PostMapping("/upload")
    public Result<Map<String, Object>> upload(@RequestParam("file") MultipartFile file,
                                              @RequestParam(value = "attachType", defaultValue = "FAULT_SCREENSHOT") String attachType) {
        return Result.ok(fileService.upload(file, attachType, UserContext.require().getId()));
    }

    /** 本地存储实现下的预览入口，换 MinIO 后由签名地址替代；仅上传者本人或管理员可见 */
    @GetMapping("/{fileId}")
    public ResponseEntity<FileSystemResource> preview(@PathVariable String fileId) {
        com.itops.ticket.entity.SysUser user = UserContext.require();
        FileService.StoredFile file = fileService.resolve(fileId, user.getId(), "ADMIN".equals(user.getRole()));
        if (file == null) {
            return ResponseEntity.notFound().build();
        }
        return ResponseEntity.ok()
                .contentType(mediaType(file.getPath().getFileName().toString()))
                .body(new FileSystemResource(file.getPath()));
    }

    /** 按 objectKey 预览：工单详情里的历史附件走这条，重启后仍可访问 */
    @GetMapping("/raw")
    public ResponseEntity<FileSystemResource> raw(@RequestParam String objectKey) {
        java.nio.file.Path path = fileService.resolveObject(objectKey);
        return ResponseEntity.ok()
                .contentType(mediaType(path.getFileName().toString()))
                .body(new FileSystemResource(path));
    }

    private org.springframework.http.MediaType mediaType(String name) {
        String lower = name == null ? "" : name.toLowerCase();
        if (lower.endsWith(".png")) return org.springframework.http.MediaType.IMAGE_PNG;
        if (lower.endsWith(".jpg") || lower.endsWith(".jpeg")) return org.springframework.http.MediaType.IMAGE_JPEG;
        if (lower.endsWith(".webp")) return org.springframework.http.MediaType.parseMediaType("image/webp");
        if (lower.endsWith(".gif")) return org.springframework.http.MediaType.IMAGE_GIF;
        return org.springframework.http.MediaType.APPLICATION_OCTET_STREAM;
    }
}
