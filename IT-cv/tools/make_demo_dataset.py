"""合成演示数据集生成器（无真实照片时先把链路跑通）。

用途与边界：
- 实训第 4 章要求每类 ≥60 张真实照片。在没有采集到真实图片之前，本脚本按 8 个
  细标签生成“屏幕故障截图”风格的合成图片，用于验证训练、导出、推理、接口全链路。
- 合成图只解决“链路能跑通、接口有真实输出”的问题，不能代替真实数据。真实数据
  到位后把照片按 dataset/raw/<类别>/ 放好，直接重跑 train.py 即可，无需改代码。

用法：
    python tools/make_demo_dataset.py                  # 默认每类 70 张，写入 dataset/raw
    python tools/make_demo_dataset.py --per-class 60 --photo-prob 0.3
"""

from __future__ import annotations

import argparse
import json
import math
import random
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont

CLASSES = [
    "SYSTEM_CRASH",
    "APP_ERROR",
    "NETWORK",
    "PRINTER",
    "DISK",
    "ACCOUNT",
    "HARDWARE",
    "OTHER",
]

FONT_CN = r"C:\Windows\Fonts\msyh.ttc"
FONT_CN_BOLD = r"C:\Windows\Fonts\msyhbd.ttc"
FONT_MONO = r"C:\Windows\Fonts\consola.ttf"


def font(size: int, bold: bool = False, mono: bool = False) -> ImageFont.FreeTypeFont:
    path = FONT_MONO if mono else (FONT_CN_BOLD if bold else FONT_CN)
    try:
        return ImageFont.truetype(path, size)
    except Exception:
        return ImageFont.truetype(FONT_CN, size)


def gradient(w: int, h: int, c1, c2) -> Image.Image:
    """线性渐变背景，避免所有样本背景完全相同。"""
    base = Image.new("RGB", (w, h), c1)
    top = np.zeros((h, w, 3), dtype=np.float32)
    for y in range(h):
        t = y / max(1, h - 1)
        top[y, :, :] = np.array(c1) * (1 - t) + np.array(c2) * t
    return Image.fromarray(top.astype(np.uint8))


def jitter(color, rng: random.Random, amount: int = 12):
    return tuple(int(max(0, min(255, c + rng.randint(-amount, amount)))) for c in color)


def add_noise(img: Image.Image, rng: random.Random, sigma: float = 6.0) -> Image.Image:
    arr = np.asarray(img).astype(np.float32)
    arr += np.random.default_rng(rng.randint(0, 2 ** 31)).normal(0, sigma, arr.shape)
    return Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8))


def draw_taskbar(d: ImageDraw.ImageDraw, w: int, h: int, rng: random.Random, dark: bool = True):
    bar_h = 44
    d.rectangle([0, h - bar_h, w, h], fill=(32, 32, 32) if dark else (240, 240, 240))
    x = 18
    for _ in range(rng.randint(3, 6)):
        s = rng.randint(20, 28)
        color = jitter((120, 160, 210), rng, 40)
        d.rectangle([x, h - bar_h + (bar_h - s) // 2, x + s, h - bar_h + (bar_h + s) // 2], fill=color)
        x += s + 14


def draw_desktop_icons(d: ImageDraw.ImageDraw, w: int, h: int, rng: random.Random):
    cols = rng.randint(2, 5)
    for i in range(cols):
        for j in range(rng.randint(2, 4)):
            x, y = 40 + i * 96, 50 + j * 96
            color = jitter((200, 205, 210), rng, 35)
            d.rectangle([x, y, x + 56, y + 56], fill=color, outline=(150, 150, 155))
            d.rectangle([x + 8, y + 14, x + 48, y + 40], fill=(245, 245, 248))


def draw_qr(d: ImageDraw.ImageDraw, x: int, y: int, size: int, rng: random.Random, fg=(255, 255, 255), bg=(0, 0, 0)):
    d.rectangle([x, y, x + size, y + size], fill=bg, outline=fg, width=2)
    n = 21
    cell = (size - 8) / n
    for i in range(n):
        for j in range(n):
            if rng.random() < 0.45:
                d.rectangle(
                    [x + 4 + i * cell, y + 4 + j * cell,
                     x + 4 + (i + 1) * cell - 1, y + 4 + (j + 1) * cell - 1],
                    fill=fg,
                )


# ------------------------------------------------------------------ 各分类渲染
def render_system_crash(w: int, h: int, rng: random.Random) -> Image.Image:
    style = rng.choice(["blue", "blue", "black"])
    bg = (12, 62, 122) if style == "blue" else (10, 10, 12)
    img = Image.new("RGB", (w, h), jitter(bg, rng, 8))
    d = ImageDraw.Draw(img)
    text_c = (255, 255, 255)

    if rng.random() < 0.7:
        d.text((w * 0.06, h * 0.18), ":", font=font(int(h * 0.16)), fill=text_c)
        d.text((w * 0.11, h * 0.18), "(", font=font(int(h * 0.16)), fill=text_c)
        lines = [
            "你的设备遇到问题，需要重新启动。",
            "我们只收集某些错误信息，然后为你重新启动。",
        ]
        y = h * 0.48
        for line in lines:
            d.text((w * 0.06, y), line, font=font(int(h * 0.036)), fill=text_c)
            y += h * 0.075
        pct = rng.choice(["0% 完成", "37% 完成", "68% 完成", "100% 完成"])
        d.text((w * 0.06, h * 0.63), pct, font=font(int(h * 0.028)), fill=text_c)
        code = rng.choice(["CRITICAL_PROCESS_DIED", "MEMORY_MANAGEMENT",
                           "IRQL_NOT_LESS_OR_EQUAL", "KERNEL_SECURITY_CHECK_FAILURE"])
        d.text((w * 0.06, h * 0.80), "终止代码: " + code, font=font(int(h * 0.024)), fill=text_c)
        draw_qr(d, int(w * 0.78), int(h * 0.53), int(h * 0.16), rng, fg=text_c, bg=bg)
    else:
        # 全黑屏 + 极简报错，作为同一类别的另一种外观
        d.text((w * 0.1, h * 0.32), "系统无响应", font=font(int(h * 0.09), bold=True), fill=text_c)
        d.text((w * 0.1, h * 0.48), "无法加载操作系统，请重启或联系管理员。",
               font=font(int(h * 0.03)), fill=(200, 200, 200))
        d.text((w * 0.1, h * 0.7), "STOP: 0x0000007B", font=font(int(h * 0.032), mono=True), fill=text_c)
    return img


def _dialog(img: Image.Image, rng: random.Random, w: int, h: int,
            title: str, body_lines, icon: str = "error",
            buttons=("确定", "取消"), accent=(196, 43, 28)):
    d = ImageDraw.Draw(img)
    dw, dh = int(w * rng.uniform(0.42, 0.52)), int(h * rng.uniform(0.30, 0.38))
    x = int((w - dw) / 2 + rng.randint(-40, 40))
    y = int((h - dh) / 2 + rng.randint(-30, 30))
    # 阴影
    d.rectangle([x + 10, y + 12, x + dw + 10, y + dh + 12], fill=(90, 90, 95))
    d.rectangle([x, y, x + dw, y + dh], fill=(246, 246, 248), outline=(120, 120, 125))
    # 标题栏
    d.rectangle([x, y, x + dw, y + 40], fill=(240, 240, 243))
    d.line([x, y + 40, x + dw, y + 40], fill=(170, 170, 175))
    d.text((x + 16, y + 10), title, font=font(21, bold=True), fill=(30, 30, 30))
    d.text((x + dw - 34, y + 8), "×", font=font(28), fill=(70, 70, 70))
    # 图标
    ix, iy, s = x + 30, y + 76, 46
    if icon == "error":
        d.ellipse([ix, iy, ix + s, iy + s], fill=accent)
        d.line([ix + 14, iy + 14, ix + s - 14, iy + s - 14], fill=(255, 255, 255), width=4)
        d.line([ix + s - 14, iy + 14, ix + 14, iy + s - 14], fill=(255, 255, 255), width=4)
    elif icon == "warn":
        d.polygon([(ix + s // 2, iy), (ix + s, iy + s), (ix, iy + s)], fill=(245, 190, 40))
        d.text((ix + s // 2 - 7, iy + 12), "!", font=font(28, bold=True), fill=(30, 30, 30))
    else:
        d.ellipse([ix, iy, ix + s, iy + s], fill=(0, 120, 215))
        d.text((ix + s // 2 - 8, iy + 6), "i", font=font(30, bold=True), fill=(255, 255, 255))
    # 正文
    ty = y + 76
    for line in body_lines:
        d.text((x + 96, ty), line, font=font(20), fill=(35, 35, 35))
        ty += 34
    # 按钮
    bw, bh = 104, 38
    bx = x + dw - (bw + 16) * len(buttons) - 8
    for label in buttons:
        d.rectangle([bx, y + dh - bh - 20, bx + bw, y + dh - 20], fill=(235, 235, 238),
                    outline=(140, 140, 145))
        d.text((bx + 34, y + dh - bh - 14), label, font=font(18), fill=(30, 30, 30))
        bx += bw + 16


def render_app_error(w: int, h: int, rng: random.Random) -> Image.Image:
    bg = rng.choice([(58, 110, 165), (72, 130, 180), (245, 246, 248), (40, 44, 52)])
    img = gradient(w, h, jitter(bg, rng, 6), jitter(tuple(min(255, c + 22) for c in bg), rng, 6))
    if bg[0] > 200:
        draw_taskbar(ImageDraw.Draw(img), w, h, rng, dark=False)
    variants = [
        ("应用程序错误", ["应用程序无法正常启动（0xc000007b）。", "请单击“确定”关闭应用程序。"], "error"),
        ("Java 运行时错误", ["Exception in thread \"main\" java.lang.NullPointerException",
                          "at com.example.TicketService.query(TicketService.java:88)"], "error"),
        ("程序无响应", ["该程序未响应。如果继续等待，该程序可能会响应。", "是否要结束此程序？"], "warn"),
        ("Office 已停止工作", ["Microsoft Word 已停止工作。", "Windows 可以联机检查该问题的解决方案。"], "error"),
    ]
    title, lines, icon = rng.choice(variants)
    _dialog(img, rng, w, h, title, lines, icon=icon,
            buttons=("确定",) if icon == "error" else ("结束程序", "取消"))
    # 一部分样本叠一个错误码小窗，强化“应用报错”的视觉特征
    if rng.random() < 0.4:
        d = ImageDraw.Draw(img)
        x, y = int(w * 0.58), int(h * 0.60)
        d.rectangle([x, y, x + 380, y + 120], fill=(250, 250, 250), outline=(180, 60, 50))
        d.text((x + 16, y + 14), "错误代码: 0x80070005", font=font(19, mono=True), fill=(170, 40, 30))
        d.text((x + 16, y + 48), "拒绝访问 / Access is denied", font=font(18), fill=(60, 60, 60))
    return img


def render_network(w: int, h: int, rng: random.Random) -> Image.Image:
    if rng.random() < 0.55:
        # 浏览器报错页
        img = Image.new("RGB", (w, h), (255, 255, 255))
        d = ImageDraw.Draw(img)
        d.rectangle([0, 0, w, 76], fill=(240, 240, 242))
        for i, color in enumerate([(200, 70, 60), (240, 190, 70), (110, 190, 110)]):
            d.ellipse([18 + i * 24, 18, 34 + i * 24, 34], fill=color)
        d.rounded_rectangle([90, 12, w - 130, 56], radius=18, fill=(255, 255, 255), outline=(205, 205, 210))
        d.text((110, 22), "https://oa.example.com/ticket", font=font(18, mono=True), fill=(70, 70, 70))
        # 悲伤的文件夹图标
        cx, cy = w // 2, int(h * 0.30)
        d.ellipse([cx - 70, cy - 70, cx + 70, cy + 70], fill=(228, 232, 238))
        d.text((cx - 26, cy - 40), ":(", font=font(52), fill=(120, 128, 140))
        d.text((cx - 120, int(h * 0.45)), "无法访问此网站", font=font(34, bold=True), fill=(60, 64, 70))
        d.text((cx - 250, int(h * 0.53)), "oa.example.com 意外终止了连接。", font=font(20), fill=(100, 104, 110))
        d.text((cx - 250, int(h * 0.58)), "ERR_INTERNET_DISCONNECTED", font=font(19, mono=True), fill=(120, 124, 130))
        d.rectangle([cx - 250, int(h * 0.66), cx + 250, int(h * 0.72)], fill=(247, 248, 250), outline=(210, 212, 216))
        d.text((cx - 236, int(h * 0.675)), "请检查网络连接、代理设置或联系信息中心。", font=font(17), fill=(90, 94, 100))
        draw_taskbar(d, w, h, rng, dark=False)
        return img

    # 全屏“无 Internet 访问”面板
    img = gradient(w, h, (18, 26, 40), (32, 48, 72))
    d = ImageDraw.Draw(img)
    cx, cy = w // 2, int(h * 0.34)
    d.ellipse([cx - 86, cy - 86, cx + 86, cy + 86], outline=(230, 235, 245), width=6)
    d.arc([cx - 60, cy - 60, cx + 60, cy + 60], 200, 340, fill=(230, 235, 245), width=4)
    d.line([cx - 70, cy + 70, cx + 70, cy - 70], fill=(225, 70, 60), width=9)
    d.text((cx - 110, int(h * 0.52)), "无 Internet 访问", font=font(36, bold=True), fill=(240, 244, 250))
    d.text((cx - 210, int(h * 0.61)), "网络电缆被拔出，或 DHCP 未分配地址。", font=font(20), fill=(180, 192, 210))
    d.text((cx - 120, int(h * 0.67)), "错误 651 / DNS_PROBE_FINISHED", font=font(18, mono=True), fill=(150, 165, 185))
    d.text((cx - 90, int(h * 0.80)), "联系信息中心：内线 8000", font=font(18), fill=(120, 200, 160))
    return img


def render_printer(w: int, h: int, rng: random.Random) -> Image.Image:
    img = gradient(w, h, (236, 238, 242), (226, 229, 234))
    d = ImageDraw.Draw(img)
    draw_taskbar(d, w, h, rng, dark=False)
    win_w, win_h = int(w * 0.62), int(h * 0.60)
    x, y = int((w - win_w) / 2), int(h * 0.18)
    d.rectangle([x + 10, y + 12, x + win_w + 10, y + win_h + 12], fill=(190, 192, 196))
    d.rectangle([x, y, x + win_w, y + win_h], fill=(252, 252, 253), outline=(150, 152, 158))
    d.rectangle([x, y, x + win_w, y + 44], fill=(32, 36, 44))
    d.text((x + 16, y + 10), rng.choice(["打印机队列", "正在打印 - 3 个文档"]), font=font(20, bold=True),
           fill=(250, 250, 250))
    # 工具条
    d.rectangle([x, y + 44, x + win_w, y + 92], fill=(243, 244, 246))
    for i, label in enumerate(["暂停", "取消", "重试"]):
        bx = x + 16 + i * 90
        d.rectangle([bx, y + 52, bx + 76, y + 84], fill=(232, 233, 236), outline=(170, 172, 178))
        d.text((bx + 20, y + 58), label, font=font(16), fill=(40, 40, 44))
    # 打印机图标
    px, py = x + 22, y + 108
    d.rectangle([px, py + 26, px + 64, py + 66], fill=(210, 212, 218), outline=(150, 152, 158))
    d.rectangle([px + 8, py, px + 56, py + 28], fill=(245, 245, 248), outline=(170, 172, 178))
    d.rectangle([px + 18, py + 66, px + 46, py + 96], fill=(255, 255, 255), outline=(170, 172, 178))
    # 文档行
    rows = ["报修单_302.pdf", "维修记录.docx", "设备清单.xlsx", "采购申请.pdf"][: rng.randint(3, 4)]
    ry = y + 112
    for i, name in enumerate(rows):
        d.rectangle([x + 100, ry, x + win_w - 18, ry + 40], fill=(255, 255, 255) if i % 2 else (248, 249, 251))
        d.text((x + 110, ry + 10), name, font=font(17), fill=(40, 40, 44))
        status = rng.choice(["正在打印", "错误 - 正在打印", "已排队"])
        color = (185, 40, 32) if "错误" in status else (60, 70, 85)
        d.text((x + 300, ry + 10), status, font=font(17), fill=color)
        ry += 42
    # 明确的红色错误条
    d.rectangle([x + 100, y + win_h - 66, x + win_w - 18, y + win_h - 22], fill=(253, 240, 238))
    d.text((x + 112, y + win_h - 58), rng.choice(["打印机脱机，无法打印", "错误 0x00000709 无法连接打印机"]),
           font=font(18, bold=True), fill=(180, 40, 30))
    return img


def render_disk(w: int, h: int, rng: random.Random) -> Image.Image:
    img = gradient(w, h, (30, 40, 58), (52, 66, 88))
    d = ImageDraw.Draw(img)
    draw_desktop_icons(d, w, h, rng)
    draw_taskbar(d, w, h, rng)
    title = rng.choice(["磁盘空间不足", "此电脑 - 存储空间警告", "C: 盘空间不足"])
    _dialog(img, rng, w, h, title,
            ["C: 盘仅剩 120 MB 可用空间。", "请清理磁盘或卸载不需要的程序。"],
            icon="warn", buttons=("清理磁盘", "稍后提醒"))
    # 红色容量条，类别特征强
    bw = int(w * 0.30)
    bx, by = int(w * 0.35), int(h * 0.73)
    d.rectangle([bx, by, bx + bw, by + 22], fill=(60, 66, 78), outline=(150, 155, 165))
    d.rectangle([bx, by, bx + int(bw * 0.93), by + 22], fill=(200, 50, 40))
    d.text((bx, by + 30), "已用 93%  ·  剩余 120 MB / 256 GB", font=font(17), fill=(250, 210, 205))
    return img


def render_account(w: int, h: int, rng: random.Random) -> Image.Image:
    if rng.random() < 0.6:
        # 锁屏 / 登录失败
        img = gradient(w, h, (22, 30, 48), (48, 66, 96))
        d = ImageDraw.Draw(img)
        # 模糊背景块，模拟锁屏壁纸
        for _ in range(6):
            x, y = rng.randint(0, w), rng.randint(0, h)
            r = rng.randint(80, 260)
            c = jitter((70, 110, 160), rng, 40)
            d.ellipse([x - r, y - r, x + r, y + r], fill=c)
        img = img.filter(ImageFilter.GaussianBlur(18))
        d = ImageDraw.Draw(img)
        cx = w // 2
        d.ellipse([cx - 60, int(h * 0.20), cx + 60, int(h * 0.20) + 120], fill=(220, 226, 236))
        d.text((cx - 26, int(h * 0.22)), "ww", font=font(34), fill=(70, 80, 100))
        d.text((cx - 120, int(h * 0.42)), "输入密码以解锁", font=font(30, bold=True), fill=(240, 244, 250))
        d.rounded_rectangle([cx - 150, int(h * 0.52), cx + 150, int(h * 0.60)], radius=6,
                            fill=(255, 255, 255), outline=(180, 190, 205))
        d.text((cx - 132, int(h * 0.535)), "••••••••", font=font(22), fill=(90, 95, 105))
        d.text((cx - 150, int(h * 0.64)), "密码错误，请重试", font=font(20, bold=True), fill=(240, 110, 100))
        d.text((cx - 150, int(h * 0.845)), "账号已被锁定，请联系管理员解锁", font=font(17), fill=(200, 210, 225))
        return img

    # UAC 提权弹窗
    img = gradient(w, h, (36, 40, 52), (52, 58, 74))
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, w, h], fill=(20, 24, 34))
    img2 = Image.new("RGB", (w, h), (20, 24, 34))
    d = ImageDraw.Draw(img2)
    d.rectangle([int(w * 0.18), int(h * 0.28), int(w * 0.82), int(h * 0.72)], fill=(243, 243, 245))
    d.rectangle([int(w * 0.18), int(h * 0.28), int(w * 0.82), int(h * 0.36)], fill=(0, 90, 158))
    d.text((int(w * 0.20), int(h * 0.29)), "用户账户控制", font=font(22, bold=True), fill=(255, 255, 255))
    d.polygon([(int(w * 0.24), int(h * 0.44)), (int(w * 0.27), int(h * 0.40)),
               (int(w * 0.30), int(h * 0.44)), (int(w * 0.27), int(h * 0.52))], fill=(240, 190, 40))
    d.text((int(w * 0.33), int(h * 0.42)), "你要允许此应用对你的设备进行更改吗？",
           font=font(24, bold=True), fill=(25, 25, 28))
    d.text((int(w * 0.33), int(h * 0.50)), "程序名称：TicketClient.exe", font=font(19), fill=(60, 60, 65))
    d.text((int(w * 0.33), int(h * 0.55)), "发布者：未知发布者", font=font(19), fill=(60, 60, 65))
    d.rectangle([int(w * 0.66), int(h * 0.63), int(w * 0.72), int(h * 0.68)], fill=(230, 230, 234))
    d.text((int(w * 0.672), int(h * 0.638)), "是", font=font(18), fill=(30, 30, 34))
    d.rectangle([int(w * 0.74), int(h * 0.63), int(w * 0.80), int(h * 0.68)], fill=(230, 230, 234))
    d.text((int(w * 0.763), int(h * 0.638)), "否", font=font(18), fill=(30, 30, 34))
    return img2


def render_hardware(w: int, h: int, rng: random.Random) -> Image.Image:
    if rng.random() < 0.5:
        # 显示器无信号
        img = Image.new("RGB", (w, h), (6, 6, 8))
        d = ImageDraw.Draw(img)
        bw, bh = int(w * 0.30), int(h * 0.20)
        x, y = int((w - bw) / 2), int((h - bh) / 2)
        d.rectangle([x, y, x + bw, y + bh], fill=(16, 16, 18), outline=(70, 70, 75), width=3)
        d.text((x + bw / 2 - 44, y + 28), "无信号", font=font(34, bold=True), fill=(225, 225, 228))
        d.text((x + bw / 2 - 44, y + 78), "No Signal", font=font(20), fill=(150, 150, 155))
        d.text((x + bw / 2 - 82, y + bh - 32), "请检查视频线缆", font=font(16), fill=(110, 110, 115))
        d.rectangle([w - 46, h - 20, w - 10, h - 8], fill=(200, 40, 35))   # 电源指示灯
        return img

    # 设备管理器：黄色感叹号
    img = gradient(w, h, (240, 241, 244), (230, 232, 236))
    d = ImageDraw.Draw(img)
    draw_taskbar(d, w, h, rng, dark=False)
    x, y, ww, hh = int(w * 0.08), int(h * 0.10), int(w * 0.84), int(h * 0.72)
    d.rectangle([x, y, x + ww, y + hh], fill=(252, 252, 253), outline=(160, 162, 168))
    d.rectangle([x, y, x + ww, y + 46], fill=(250, 250, 251))
    d.text((x + 14, y + 12), "设备管理器", font=font(22, bold=True), fill=(30, 30, 34))
    d.text((x + ww - 200, y + 14), "显示隐藏的设备", font=font(15), fill=(80, 84, 90))
    rows = ["显示适配器", "磁盘驱动器", "网络适配器", "通用串行总线控制器",
            "其他设备  ›  未知设备", "键盘", "鼠标和其他指针设备", "监视器"]
    ry = y + 60
    for i, row in enumerate(rows):
        indent = 0 if i in (0, 4, 7) else 26
        d.text((x + 18 + indent, ry), row, font=font(17), fill=(35, 35, 40))
        if rng.random() < 0.45:
            tx, ty = x + 300, ry - 2
            d.polygon([(tx + 10, ty), (tx + 20, ty + 18), (tx, ty + 18)], fill=(245, 195, 45))
            d.text((tx + 8, ty + 3), "!", font=font(14, bold=True), fill=(30, 30, 30))
        ry += 40
    # 状态栏写明硬件异常
    d.rectangle([x, y + hh - 36, x + ww, y + hh], fill=(243, 244, 246))
    d.text((x + 14, y + hh - 30), "此设备无法启动。(代码 10)  0x0000000A",
           font=font(16, mono=True), fill=(170, 40, 30))
    return img


def _win(d: ImageDraw.ImageDraw, x: int, y: int, ww: int, hh: int, title: str,
         bg=(250, 250, 252), tb=(45, 48, 54), fg=(255, 255, 255)):
    """通用窗口外框：阴影 + 白色窗体 + 标题栏，避免每种“正常界面”各写一套。"""
    d.rectangle([x + 8, y + 10, x + ww + 8, y + hh + 10], fill=(198, 200, 205))
    d.rectangle([x, y, x + ww, y + hh], fill=bg, outline=(148, 150, 156))
    d.rectangle([x, y, x + ww, y + 38], fill=tb)
    d.text((x + 14, y + 9), title, font=font(18, bold=True), fill=fg)
    for i in range(3):
        d.rectangle([x + ww - 96 + i * 30, y + 14, x + ww - 78 + i * 30, y + 24], fill=(214, 216, 220))


def render_other(w: int, h: int, rng: random.Random) -> Image.Image:
    """非故障类：正常桌面、正常应用窗口、正常文档。

    这一类刻意放入“难负样本”——长得像报错但不是报错的界面（蓝色壁纸、暗色播放器、
    深色编辑器、文件列表、信息提示框），否则模型会把所有深色或列表界面都判成故障。
    """
    style = rng.choice([
        "desktop", "wallpaper_blue", "document", "photo", "explorer",
        "browser_article", "ide_dark", "chat", "spreadsheet",
        "video_dark", "settings", "info_dialog", "toast",
    ])

    if style == "desktop":
        c1 = (rng.randint(20, 80), rng.randint(60, 130), rng.randint(110, 190))
        c2 = (rng.randint(100, 220), rng.randint(130, 210), rng.randint(160, 230))
        img = gradient(w, h, c1, c2)
        d = ImageDraw.Draw(img)
        draw_desktop_icons(d, w, h, rng)
        draw_taskbar(d, w, h, rng)
        d.text((40, h - 90), "此电脑  ·  回收站  ·  项目文档", font=font(18), fill=(245, 248, 252))
        return img

    if style == "wallpaper_blue":
        # 纯蓝壁纸 + 少量图标：与蓝屏最像的“正常”界面
        img = gradient(w, h, (16, 60, 118), (8, 34, 78))
        d = ImageDraw.Draw(img)
        draw_desktop_icons(d, w, h, rng)
        draw_taskbar(d, w, h, rng)
        for i in range(rng.randint(2, 4)):
            d.rectangle([60 + i * 96, h - 96, 104 + i * 96, h - 56], fill=(210, 214, 222))
        return img

    if style == "document":
        img = Image.new("RGB", (w, h), (238, 240, 244))
        d = ImageDraw.Draw(img)
        d.rectangle([int(w * 0.18), 0, int(w * 0.82), h], fill=(255, 255, 255),
                    outline=(215, 217, 222))
        d.text((int(w * 0.22), 50), "IT 运维工单处理规范", font=font(34, bold=True), fill=(30, 30, 34))
        y = 120
        for i in range(14):
            width = int(w * 0.50) - (0 if i % 5 else 90)
            d.rectangle([int(w * 0.22), y, int(w * 0.22) + width, y + 10], fill=(90, 92, 98))
            y += 34
        return img

    if style == "photo":
        c1 = (rng.randint(90, 180), rng.randint(120, 200), rng.randint(80, 160))
        c2 = (rng.randint(40, 110), rng.randint(70, 140), rng.randint(90, 170))
        img = gradient(w, h, c1, c2)
        d = ImageDraw.Draw(img)
        for _ in range(8):
            x, y = rng.randint(0, w), rng.randint(0, h)
            r = rng.randint(40, 180)
            color = jitter((rng.randint(60, 220), rng.randint(60, 220), rng.randint(60, 220)), rng, 20)
            d.ellipse([x - r, y - r, x + r, y + r], fill=color)
        img = img.filter(ImageFilter.GaussianBlur(rng.uniform(2, 8)))
        d = ImageDraw.Draw(img)
        d.text((30, h - 60), "IMG_20261118_143210.jpg", font=font(18), fill=(250, 250, 250))
        return img

    if style == "explorer":
        # 文件列表：行结构与打印队列相似，是最容易被误判成 PRINTER 的难负样本
        img = Image.new("RGB", (w, h), (248, 248, 250))
        d = ImageDraw.Draw(img)
        d.rectangle([0, 0, w, 84], fill=(246, 247, 249))
        d.text((24, 22), "此电脑  ›  文档  ›  运维资料", font=font(20), fill=(60, 62, 68))
        d.rounded_rectangle([24, 54, w - 24, 80], radius=6, fill=(255, 255, 255), outline=(210, 212, 217))
        names = ["工单模板.docx", "值班表.xlsx", "巡检记录.pdf", "拓扑图.png", "备份.zip",
                 "字段说明.md", "月度报表.xlsx", "交接班记录.docx", "设备台账.xlsx", "验收单.pdf"]
        rows = rng.randint(6, 10)
        y = 104
        for i in range(rows):
            d.rectangle([24, y, w - 24, y + 50], fill=(255, 255, 255) if i % 2 == 0 else (247, 248, 250))
            d.rectangle([40, y + 11, 72, y + 39], fill=(216, 222, 232), outline=(184, 190, 200))
            d.text((86, y + 14), names[i % len(names)], font=font(17), fill=(45, 45, 50))
            d.text((w - 250, y + 16), rng.choice(["2026-11-18  1.2 MB", "2026-11-17  86 KB"]),
                   font=font(15), fill=(120, 124, 130))
            y += 52
        return img

    if style == "browser_article":
        img = Image.new("RGB", (w, h), (255, 255, 255))
        d = ImageDraw.Draw(img)
        d.rectangle([0, 0, w, 76], fill=(240, 240, 242))
        for i, color in enumerate([(200, 70, 60), (240, 190, 70), (110, 190, 110)]):
            d.ellipse([18 + i * 24, 18, 34 + i * 24, 34], fill=color)
        d.rounded_rectangle([90, 12, w - 130, 56], radius=18, fill=(255, 255, 255), outline=(205, 205, 210))
        d.text((110, 22), rng.choice(["https://oa.example.com/doc/1024", "https://wiki.example.com/it-ops"]),
               font=font(17, mono=True), fill=(70, 70, 70))
        d.text((int(w * 0.12), 120), rng.choice(["工单处理流程说明", "IT 运维值班规范", "报修分类口径"]),
               font=font(32, bold=True), fill=(24, 28, 36))
        d.rectangle([int(w * 0.12), 176, int(w * 0.12) + 120, 182], fill=(0, 120, 215))
        y = 210
        for i in range(9):
            d.rectangle([int(w * 0.12), y, int(w * 0.12) + int(w * 0.56) - (0 if i % 4 else 120), y + 9],
                        fill=(112, 116, 124))
            y += 30
        d.rectangle([int(w * 0.12), y + 16, int(w * 0.44), y + 176], fill=(226, 232, 240))
        d.rectangle([int(w * 0.47), y + 16, int(w * 0.80), y + 176], fill=(232, 226, 240))
        return img

    if style == "ide_dark":
        img = Image.new("RGB", (w, h), (30, 34, 42))
        d = ImageDraw.Draw(img)
        d.rectangle([0, 0, w, 40], fill=(38, 42, 52))
        d.text((16, 10), "TicketService.java  -  IntelliJ IDEA", font=font(16), fill=(200, 205, 215))
        d.rectangle([0, 40, int(w * 0.2), h], fill=(26, 30, 38))
        for i, name in enumerate(["src/main/java", "  TicketService.java", "  AiClient.java",
                                  "  TicketController.java", "pom.xml"]):
            d.text((18, 64 + i * 32), name, font=font(15), fill=(150, 158, 172))
        code_colors = [(200, 140, 90), (120, 170, 220), (150, 200, 140), (200, 200, 205)]
        for i in range(18):
            y = 70 + i * 34
            d.text((int(w * 0.23), y), f"{i + 1:>3}", font=font(14, mono=True), fill=(90, 96, 108))
            x = int(w * 0.26)
            for _ in range(rng.randint(1, 4)):
                seg = rng.randint(40, 160)
                d.rectangle([x, y + 6, x + seg, y + 18], fill=code_colors[rng.randrange(len(code_colors))])
                x += seg + 14
        d.rectangle([0, h - 26, w, h], fill=(32, 100, 180))
        return img

    if style == "chat":
        img = Image.new("RGB", (w, h), (238, 240, 245))
        d = ImageDraw.Draw(img)
        _win(d, int(w * 0.12), int(h * 0.10), int(w * 0.76), int(h * 0.78), "工作群 · 运维值班")
        y = int(h * 0.18)
        for i in range(rng.randint(5, 8)):
            side = i % 2
            bw = rng.randint(180, 360)
            bx = int(w * 0.16) if side == 0 else int(w * 0.88) - bw
            d.rounded_rectangle([bx, y, bx + bw, y + 46], radius=10,
                                fill=(255, 255, 255) if side == 0 else (0, 120, 215))
            d.rectangle([bx + 14, y + 16, bx + bw - 24, y + 20],
                        fill=(150, 154, 162) if side == 0 else (230, 238, 250))
            d.rectangle([bx + 14, y + 26, bx + bw - 50, y + 30],
                        fill=(180, 184, 192) if side == 0 else (215, 228, 246))
            y += 62
        d.rounded_rectangle([int(w * 0.16), h - int(h * 0.16), int(w * 0.84), h - int(h * 0.08)],
                            radius=8, fill=(255, 255, 255), outline=(205, 208, 214))
        d.text((int(w * 0.18), h - int(h * 0.13)), "输入消息…", font=font(16), fill=(150, 154, 162))
        return img

    if style == "spreadsheet":
        img = Image.new("RGB", (w, h), (250, 250, 251))
        d = ImageDraw.Draw(img)
        d.rectangle([0, 0, w, 56], fill=(34, 120, 76))
        d.text((16, 14), "工单统计.xlsx", font=font(20, bold=True), fill=(255, 255, 255))
        x0, y0 = 20, 70
        cw, rh = int((w - 40) / 8), 40
        d.rectangle([x0, y0, x0 + cw, y0 + rh], fill=(232, 234, 238))
        for c in range(8):
            for r in range(rng.randint(8, 14)):
                xx, yy = x0 + c * cw, y0 + r * rh
                d.rectangle([xx, yy, xx + cw, yy + rh],
                            fill=(242, 244, 248) if r == 0 else (255, 255, 255),
                            outline=(216, 219, 224))
                if r > 0 and c > 0 and rng.random() < 0.7:
                    d.rectangle([xx + 10, yy + 14, xx + cw - rng.randint(12, 40), yy + 26],
                                fill=(120, 126, 136))
        return img

    if style == "video_dark":
        # 暗色播放器：整屏偏黑，容易被误判成“无信号/硬件故障”
        img = Image.new("RGB", (w, h), (10, 10, 12))
        d = ImageDraw.Draw(img)
        vw, vh = int(w * 0.7), int(h * 0.62)
        vx, vy = int((w - vw) / 2), int(h * 0.12)
        c1 = (rng.randint(70, 160), rng.randint(90, 170), rng.randint(140, 220))
        c2 = (rng.randint(20, 80), rng.randint(40, 110), rng.randint(80, 160))
        d.rectangle([vx, vy, vx + vw, vy + vh], fill=c2)
        for _ in range(5):
            x, y = rng.randint(vx, vx + vw), rng.randint(vy, vy + vh)
            r = rng.randint(40, 160)
            d.ellipse([x - r, y - r, x + r, y + r], fill=c1)
        d.ellipse([w // 2 - 40, h // 2 - 40, w // 2 + 40, h // 2 + 40], fill=(240, 240, 244))
        d.polygon([(w // 2 - 8, h // 2 - 20), (w // 2 + 24, h // 2), (w // 2 - 8, h // 2 + 20)], fill=(20, 20, 24))
        d.rectangle([vx, h - int(h * 0.16), vx + vw, h - int(h * 0.13)], fill=(46, 46, 52))
        d.rectangle([vx, h - int(h * 0.16), vx + int(vw * 0.4), h - int(h * 0.13)], fill=(230, 60, 70))
        d.text((vx, h - int(h * 0.11)), "00:42 / 12:30", font=font(16, mono=True), fill=(200, 204, 212))
        return img

    if style == "settings":
        img = Image.new("RGB", (w, h), (243, 244, 247))
        d = ImageDraw.Draw(img)
        _win(d, int(w * 0.18), int(h * 0.12), int(w * 0.64), int(h * 0.72), "设置 · 应用与系统")
        y = int(h * 0.20)
        for i in range(rng.randint(5, 7)):
            d.rectangle([int(w * 0.21), y, int(w * 0.78), y + 56], fill=(255, 255, 255), outline=(228, 230, 235))
            d.text((int(w * 0.23), y + 14), rng.choice(["通知与提醒", "电源与睡眠", "存储感知",
                                                       "网络与共享", "隐私选项", "更新设置"]),
                   font=font(17), fill=(45, 48, 54))
            on = rng.random() < 0.5
            tx = int(w * 0.72)
            d.rounded_rectangle([tx, y + 16, tx + 52, y + 40], radius=12,
                                fill=(0, 120, 215) if on else (200, 204, 210))
            d.ellipse([tx + (28 if on else 2), y + 18, tx + (48 if on else 22), y + 38], fill=(255, 255, 255))
            y += 62
        return img

    if style == "info_dialog":
        bg = rng.choice([(58, 110, 165), (245, 246, 248), (40, 44, 52)])
        img = gradient(w, h, bg, jitter(tuple(min(255, c + 20) for c in bg), rng, 8))
        d = ImageDraw.Draw(img)
        draw_taskbar(d, w, h, rng, dark=bg[0] < 160)
        _dialog(img, rng, w, h, rng.choice(["提示", "操作完成", "保存成功"]),
                [rng.choice(["工单已提交，等待受理。", "设置已保存，将在下次启动生效。",
                             "附件上传完成，共 1 个文件。"])],
                icon="info", buttons=("确定",), accent=(0, 120, 215))
        return img

    # 右上角轻提示条：带颜色但不是报错
    img = Image.new("RGB", (w, h), rng.choice([(246, 247, 250), (250, 250, 251)]))
    d = ImageDraw.Draw(img)
    draw_taskbar(d, w, h, rng, dark=False)
    tw, th = int(w * 0.26), 76
    x, y = w - tw - 40, 40
    d.rectangle([x + 6, y + 8, x + tw + 6, y + th + 8], fill=(210, 212, 216))
    d.rectangle([x, y, x + tw, y + th], fill=(255, 255, 255), outline=(216, 218, 224))
    d.rectangle([x, y, x + 6, y + th], fill=(0, 160, 110))
    d.text((x + 20, y + 14), rng.choice(["已保存 3 条记录", "同步完成", "工单已归档"]),
           font=font(17, bold=True), fill=(40, 44, 50))
    d.text((x + 20, y + 42), rng.choice(["刚刚", "10:24", "2026-11-18"]), font=font(14), fill=(140, 144, 150))
    return img


RENDERERS = {
    "SYSTEM_CRASH": render_system_crash,
    "APP_ERROR": render_app_error,
    "NETWORK": render_network,
    "PRINTER": render_printer,
    "DISK": render_disk,
    "ACCOUNT": render_account,
    "HARDWARE": render_hardware,
    "OTHER": render_other,
}


# ------------------------------------------------------------------ 后处理
def to_photo(screen: Image.Image, rng: random.Random, w: int, h: int) -> Image.Image:
    """把截图放到显示器屏体上，模拟“用手机拍屏幕”的真实拍摄条件。"""
    scale = rng.uniform(0.55, 0.78)
    sw = int(w * scale)
    sh = int(sw * screen.height / screen.width)
    scr = screen.resize((sw, sh), Image.LANCZOS)
    scr = scr.rotate(rng.uniform(-4.5, 4.5), expand=True, resample=Image.BICUBIC, fillcolor=(12, 12, 14))
    bezel = rng.randint(8, 24)
    framed = Image.new("RGB", (scr.width + bezel * 2, scr.height + bezel * 2 + int(bezel * 1.6)),
                       jitter((18, 18, 21), rng, 8))
    framed.paste(scr, (bezel, bezel))
    # 底座
    d = ImageDraw.Draw(framed)
    d.rectangle([framed.width // 2 - 40, framed.height - int(bezel * 1.6),
                 framed.width // 2 + 40, framed.height - 4], fill=(30, 30, 34))
    # 桌面背景
    desk = gradient(w, h, jitter((44, 40, 36), rng, 10), jitter((20, 18, 16), rng, 8))
    desk = desk.filter(ImageFilter.GaussianBlur(6))
    dx = (w - framed.width) // 2 + rng.randint(-30, 30)
    dy = (h - framed.height) // 2 + rng.randint(-24, 24)
    shadow = Image.new("RGBA", (framed.width + 60, framed.height + 60), (0, 0, 0, 0))
    sd = ImageDraw.Draw(shadow)
    sd.rectangle([30, 30, framed.width + 30, framed.height + 30], fill=(0, 0, 0, 130))
    shadow = shadow.filter(ImageFilter.GaussianBlur(18))
    desk.paste(shadow, (dx - 30, dy - 24), shadow)
    desk.paste(framed, (dx, dy))
    # 反光
    glare = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glare)
    gd.polygon([(0, 0), (int(w * 0.45), 0), (0, int(h * 0.55))], fill=(255, 255, 255, 34))
    desk = Image.alpha_composite(desk.convert("RGBA"), glare).convert("RGB")
    return desk


def augment(img: Image.Image, rng: random.Random) -> Image.Image:
    if rng.random() < 0.45:
        img = img.rotate(rng.uniform(-2.5, 2.5), resample=Image.BICUBIC, fillcolor=(0, 0, 0))
    if rng.random() < 0.35:
        img = img.filter(ImageFilter.GaussianBlur(rng.uniform(0.3, 1.1)))
    img = ImageEnhance.Brightness(img).enhance(rng.uniform(0.75, 1.2))
    img = ImageEnhance.Contrast(img).enhance(rng.uniform(0.85, 1.2))
    if rng.random() < 0.5:
        img = add_noise(img, rng, rng.uniform(2, 7))
    return img


def make_one(cls: str, rng: random.Random, w: int, h: int, photo_prob: float) -> Image.Image:
    screen = RENDERERS[cls](w, h, rng)
    if rng.random() < photo_prob:
        screen = to_photo(screen, rng, w, h)
    elif rng.random() < 0.18:
        # 屏幕局部截图（只截到半个窗口）
        cw, ch = int(w * rng.uniform(0.55, 0.9)), int(h * rng.uniform(0.55, 0.9))
        x = rng.randint(0, max(0, w - cw))
        y = rng.randint(0, max(0, h - ch))
        screen = screen.crop((x, y, x + cw, y + ch)).resize((w, h), Image.BILINEAR)
    return augment(screen, rng)


def main() -> None:
    parser = argparse.ArgumentParser(description="生成 8 类屏幕故障合成演示数据集")
    parser.add_argument("--out", default="dataset/raw", help="输出目录")
    parser.add_argument("--per-class", type=int, default=70, help="每类图片数量")
    parser.add_argument("--extra-other", type=int, default=0,
                        help="非故障类额外生成 N 张难负样本，压低真实截图上的误报")
    parser.add_argument("--width", type=int, default=1280)
    parser.add_argument("--height", type=int, default=800)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--photo-prob", type=float, default=0.30, help="模拟拍摄屏幕的比例")
    parser.add_argument("--quality", type=int, default=88, help="JPEG 质量")
    args = parser.parse_args()

    out = Path(args.out)
    total = 0
    for idx, cls in enumerate(CLASSES):
        cls_dir = out / cls
        cls_dir.mkdir(parents=True, exist_ok=True)
        count = args.per_class + (args.extra_other if cls == "OTHER" else 0)
        for i in range(count):
            # 每个样本独立随机源，保证可复现且不依赖循环顺序
            rng = random.Random(args.seed * 100003 + idx * 10007 + i)
            img = make_one(cls, rng, args.width, args.height, args.photo_prob)
            name = f"{cls.lower()}_{i + 1:04d}.jpg"
            img.save(cls_dir / name, "JPEG", quality=args.quality, optimize=True)
            total += 1
        print(f"{cls:<14} {count:>3} 张 -> {cls_dir}")

    (out / "classes.txt").write_text("\n".join(CLASSES) + "\n", encoding="utf-8")
    meta = {
        "source": "synthetic_demo",
        "generator": "tools/make_demo_dataset.py",
        "seed": args.seed,
        "per_class": args.per_class,
        "extra_other": args.extra_other,
        "classes": CLASSES,
        "note": "合成数据仅用于跑通训练与接口链路，真实数据请替换 dataset/raw 下同名目录",
    }
    (out.parent / "dataset_meta.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"合计 {total} 张，已写入 {out} 与 classes.txt")


if __name__ == "__main__":
    main()
