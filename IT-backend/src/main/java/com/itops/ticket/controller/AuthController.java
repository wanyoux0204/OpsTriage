package com.itops.ticket.controller;

import com.itops.ticket.common.Result;
import com.itops.ticket.common.UserContext;
import com.itops.ticket.dto.LoginRequest;
import com.itops.ticket.service.AuthService;
import com.itops.ticket.service.LogService;
import jakarta.validation.Valid;
import lombok.RequiredArgsConstructor;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

import java.util.Map;

@RestController
@RequestMapping("/api/auth")
@RequiredArgsConstructor
public class AuthController {

    private final AuthService authService;
    private final LogService logService;

    @PostMapping("/login")
    public Result<Map<String, Object>> login(@Valid @RequestBody LoginRequest req) {
        Map<String, Object> data = authService.login(req);
        logService.write((Long) data.get("userId"), "LOGIN", "USER", req.getUsername(), null, "SUCCESS");
        return Result.ok(data);
    }

    @PostMapping("/logout")
    public Result<Void> logout() {
        authService.logout(UserContext.token());
        return Result.ok();
    }
}
