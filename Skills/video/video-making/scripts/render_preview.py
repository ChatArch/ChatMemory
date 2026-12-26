#!/usr/bin/env python3
"""Render a local storyboard's first frames as timed holds. Requires ffmpeg and ffprobe."""

import argparse
from decimal import Decimal, ROUND_HALF_UP
import json
import os
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory


FFMPEG = ["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-threads", "1", "-filter_threads", "1"]


def image_path(root, name):
    if not isinstance(name, str) or not name or re.match(r"^[a-zA-Z][\w+.-]*:", name):
        raise ValueError(f"需要本地相对图片路径：{name!r}")
    path = Path(name)
    if path.is_absolute() or ".." in path.parts:
        raise ValueError(f"图片必须在清单目录内：{name}")
    path = (root / path).resolve(strict=True)
    if (root not in path.parents or not path.is_file()
            or path.suffix.lower() not in {".png", ".jpg", ".jpeg", ".webp"}):
        raise ValueError(f"无效的首帧或尾帧：{name}")
    return path


def schedule(source, fps):
    rows = json.loads(source.read_text(encoding="utf-8-sig"), parse_float=Decimal)
    if not isinstance(rows, list) or not rows:
        raise ValueError("清单应为非空数组")
    shots, ids = [], set()
    cursor = frame = 0
    for i, row in enumerate(rows, 1):
        if not isinstance(row, dict):
            raise ValueError(f"第 {i} 条需要一个对象")
        key = row.get("id")
        if not isinstance(key, str) or not key.strip() or key.strip() in ids:
            raise ValueError(f"第 {i} 条的 id 为空、重复或不是字符串")
        ids.add(key.strip())
        start, end = row.get("start"), row.get("end")
        if (any(type(t) not in (int, Decimal) for t in (start, end))
                or start != cursor or end <= start):
            raise ValueError(f"{key} 时段无效，预计从 {cursor} 秒开始")
        # Round shared boundaries once. Independently rounded lengths can drift.
        stop = int((Decimal(end) * fps).to_integral_value(rounding=ROUND_HALF_UP))
        if stop <= frame:
            raise ValueError(f"{key} 不足一帧，请调整时长或帧率")
        if row.get("last") not in (None, ""):
            image_path(source.parent, row["last"])  # Validate only. Never insert it.
        shots.append((key, frame, stop, image_path(source.parent, row.get("frame"))))
        cursor, frame = end, stop
    return shots


def render(shots, output, width, height, fps, audio):
    size = f"{width}x{height}"
    count = shots[-1][2]
    scale = (f"scale={width}:{height}:force_original_aspect_ratio=decrease,"
             f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2:black,setsar=1")
    cmd = FFMPEG + ["-f", "rawvideo", "-pix_fmt", "yuv420p", "-s", size, "-r", str(fps), "-i", "pipe:0"]
    if audio:
        samples = round(count * 48000 / fps)
        cmd += ["-protocol_whitelist", "file", "-i", str(audio), "-map", "0:v:0", "-map", "1:a:0",
                "-af", f"aresample=48000,apad,atrim=end_sample={samples},asetpts=N/SR/TB", "-c:a", "aac"]
    cmd += ["-c:v", "libx264", "-threads", "2", "-preset", "veryfast", "-crf", "16",
            "-movflags", "+faststart", str(output)]
    with subprocess.Popen(cmd, stdin=subprocess.PIPE) as encoder:
        for key, first, stop, image in shots:
            pixels = subprocess.check_output(FFMPEG + [
                "-protocol_whitelist", "file", "-f", "image2", "-pattern_type", "none",
                "-i", str(image), "-frames:v", "1", "-vf", scale, "-pix_fmt", "yuv420p",
                "-f", "rawvideo", "-threads", "1", "pipe:1"])
            if len(pixels) != width * height * 3 // 2:
                raise ValueError(f"{key} 首帧解码失败")
            for _ in range(stop - first):
                encoder.stdin.write(pixels)
            print(f"{key}  [{first}, {stop})  {stop-first} 帧  {(stop-first)/fps:.3f} 秒", flush=True)
    if encoder.returncode:
        raise ValueError("视频编码失败")
    frames = subprocess.check_output([
        "ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=nb_frames",
        "-of", "csv=p=0", str(output)], text=True)
    if int(frames) != count:
        raise ValueError(f"输出帧数应为 {count}，实际为 {frames.strip()}")


def main():
    parser = argparse.ArgumentParser(description="从分镜清单渲染首帧时长预演，所有输入均为本地文件。")
    parser.add_argument("manifest", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--fps", type=int, default=24)
    parser.add_argument("--size", default="1920x1080")
    parser.add_argument("--audio", type=Path, help="可选本地音轨，过长截尾，过短补静音")
    args = parser.parse_args()
    if args.fps <= 0 or not re.fullmatch(r"[1-9]\d*x[1-9]\d*", args.size):
        parser.error("帧率须为正整数，画幅格式示例为 1920x1080")
    width, height = map(int, args.size.split("x"))
    if width % 2 or height % 2:
        parser.error("宽和高须为偶数")
    out = args.output.absolute()
    if out.suffix.lower() != ".mp4" or out.exists() or out.is_symlink():
        parser.error("输出须为尚未使用的 .mp4 文件名")
    try:
        audio = args.audio.resolve(strict=True) if args.audio else None
        if audio and not audio.is_file():
            raise ValueError("音轨须为本地文件")
        shots = schedule(args.manifest.resolve(strict=True), args.fps)
        with TemporaryDirectory(dir=out.parent) as tmp:
            temp = Path(tmp) / "preview.mp4"
            render(shots, temp, width, height, args.fps, audio)
            temp.chmod(0o600)
            os.link(temp, out)  # Publish only after verification, without overwriting an existing name.
    except (OSError, ValueError, ArithmeticError, subprocess.CalledProcessError) as exc:
        parser.error(str(exc))
    count = shots[-1][2]
    print(f"合计 {count} 帧，{count/args.fps:.3f} 秒。{out}")


if __name__ == "__main__":
    main()
