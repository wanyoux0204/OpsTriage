package com.itops.ticket.service;

import com.itops.ticket.common.BizException;
import com.itops.ticket.common.ErrorCode;
import lombok.Data;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Service;
import org.springframework.web.multipart.MultipartFile;

import java.io.IOException;
import java.io.InputStream;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.Paths;
import java.security.MessageDigest;
import java.time.LocalDate;
import java.time.format.DateTimeFormatter;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.Set;
import java.util.UUID;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.atomic.AtomicInteger;

/**
 * 附件服务。设计目标是 MinIO：库内只存 bucket/objectKey/size/checksum。
 * 实训环境先用本地目录实现同一套语义，后续换 MinIO 只需替换本类实现。
 */
@Slf4j
@Service
@RequiredArgsConstructor
public class FileService {

    private static final Set<String> ALLOWED_TYPES = Set.of("image/jpeg", "image/png");
    private static final long MAX_SIZE = 5L * 1024 * 1024;
    private static final DateTimeFormatter DAY = DateTimeFormatter.ofPattern("yyyyMMdd");

    @Value("${app.upload-dir:./uploads}")
    private String uploadDir;

    /** fileId -> 已上传但尚未绑定工单的文件 */
    private final Map<String, StoredFile> pending = new ConcurrentHashMap<>();
    private final AtomicInteger seq = new AtomicInteger();

    public Map<String, Object> upload(MultipartFile file, String attachType, Long uploaderId) {
        if (file == null || file.isEmpty()) {
            throw new BizException(ErrorCode.FILE_INVALID, "请选择要上传的图片");
        }
        String contentType = file.getContentType();
        String name = file.getOriginalFilename() == null ? "" : file.getOriginalFilename().toLowerCase();
        boolean extOk = name.endsWith(".jpg") || name.endsWith(".jpeg") || name.endsWith(".png");
        boolean typeOk = contentType == null || "application/octet-stream".equals(contentType)
                ? extOk : ALLOWED_TYPES.contains(contentType);
        if (!typeOk) {
            throw new BizException(ErrorCode.FILE_INVALID, "仅支持 jpg/png，且不超过 5MB");
        }
        if (file.getSize() > MAX_SIZE) {
            throw new BizException(ErrorCode.FILE_INVALID, "仅支持 jpg/png，且不超过 5MB");
        }
        String type = "COMPLETION_PHOTO".equals(attachType) ? "COMPLETION_PHOTO" : "FAULT_SCREENSHOT";

        StoredFile stored = store(file, type, uploaderId);
        pending.put(stored.getFileId(), stored);

        Map<String, Object> data = new LinkedHashMap<>();
        data.put("fileId", stored.getFileId());
        data.put("signedUrl", "/api/file/" + stored.getFileId());
        data.put("size", stored.getSize());
        return data;
    }

    /**
     * 按 objectKey 取磁盘文件，供工单详情里的附件预览使用。
     * 数据库只存 bucket/objectKey，重启后 pending 缓存清空，按 fileId 已取不到，
     * 所以详情页统一走 /api/file/raw?objectKey=... 这条只读入口。
     */
    public Path resolveObject(String objectKey) {
        if (objectKey == null || objectKey.isBlank()) {
            throw new BizException(ErrorCode.FILE_INVALID, "附件不存在");
        }
        String key = objectKey.replace('\\', '/').trim();
        if (key.contains("..")
                || !(key.startsWith("FAULT_SCREENSHOT/") || key.startsWith("COMPLETION_PHOTO/"))) {
            throw new BizException(ErrorCode.FILE_INVALID, "附件路径不合法");
        }
        Path base = Paths.get(uploadDir).toAbsolutePath().normalize();
        Path target = base.resolve(key).normalize();
        if (!target.startsWith(base) || !Files.isRegularFile(target)) {
            throw new BizException(ErrorCode.FILE_INVALID, "附件不存在或已被清理");
        }
        return target;
    }


    /**
     * 按 fileId 取“上传后尚未绑定工单”的临时文件。
     * fileId 是按上传顺序递增的编号，可被遍历，因此必须校验归属：
     * 只有上传者本人（或管理员）能预览、能把它绑到自己的工单上。
     */
    public StoredFile resolve(String fileId, Long requesterId, boolean admin) {
        if (fileId == null || fileId.isBlank()) {
            return null;
        }
        StoredFile file = pending.get(fileId);
        if (file == null) {
            throw new BizException(ErrorCode.FILE_INVALID, "附件不存在或已过期，请重新上传");
        }
        if (!admin && (file.getUploaderId() == null || !file.getUploaderId().equals(requesterId))) {
            throw new BizException(ErrorCode.FORBIDDEN, "无权访问该附件");
        }
        return file;
    }

    /** 附件已经绑定到工单并落库，临时记录可以释放，避免 pending 常驻内存 */
    public void release(String fileId) {
        if (fileId != null) {
            pending.remove(fileId);
        }
    }

    private StoredFile store(MultipartFile file, String attachType, Long uploaderId) {
        try {
            String day = LocalDate.now().format(DAY);
            String original = file.getOriginalFilename() == null ? "" : file.getOriginalFilename().toLowerCase();
            String ext = original.endsWith(".png") || "image/png".equals(file.getContentType()) ? "png" : "jpg";
            String objectKey = attachType + "/" + day + "/" + UUID.randomUUID().toString().replace("-", "") + "." + ext;
            Path target = Paths.get(uploadDir, objectKey).toAbsolutePath().normalize();
            Files.createDirectories(target.getParent());
            file.transferTo(target.toFile());

            StoredFile stored = new StoredFile();
            stored.setFileId("F" + day + String.format("%04d", seq.incrementAndGet()));
            stored.setBucket("local");
            stored.setObjectKey(objectKey);
            stored.setSize(file.getSize());
            stored.setChecksum(sha256(target));
            stored.setPath(target);
            stored.setContentType(file.getContentType());
            stored.setOriginalName(file.getOriginalFilename());
            stored.setAttachType(attachType);
            stored.setUploaderId(uploaderId);
            return stored;
        } catch (IOException e) {
            log.error("附件保存失败", e);
            throw new BizException(ErrorCode.FILE_INVALID, "附件保存失败，请重试");
        }
    }

    private String sha256(Path path) throws IOException {
        try (InputStream in = Files.newInputStream(path)) {
            MessageDigest digest = MessageDigest.getInstance("SHA-256");
            byte[] buffer = new byte[8192];
            int read;
            while ((read = in.read(buffer)) > 0) {
                digest.update(buffer, 0, read);
            }
            StringBuilder sb = new StringBuilder();
            for (byte b : digest.digest()) {
                sb.append(String.format("%02x", b));
            }
            return sb.toString();
        } catch (java.security.NoSuchAlgorithmException e) {
            return null;
        }
    }

    @Data
    public static class StoredFile {
        private String fileId;
        private String bucket;
        private String objectKey;
        private Long size;
        private String checksum;
        private Path path;
        private String contentType;
        private String originalName;
        private String attachType;
        private Long uploaderId;
    }
}
