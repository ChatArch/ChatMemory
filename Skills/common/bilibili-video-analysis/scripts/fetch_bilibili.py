#!/usr/bin/env python3
"""Fetch Bilibili video, metadata, danmaku, and optional audio/frames/segments.

Standard-library-only helper designed for cross-machine shared ChatMemory usage.
Never hardcodes machine paths or prints credentials/cookies.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Iterable


BVID_RE = re.compile(r"(BV[0-9A-Za-z]{10})")
AVID_RE = re.compile(r"\b(av\d+)\b", re.IGNORECASE)


def normalize_target(raw: str) -> tuple[str, str | None]:
    """Normalize a Bilibili short link, URL, BV ID, or av ID into a canonical URL."""
    text = raw.strip()
    m = BVID_RE.search(text)
    if m:
        bvid = m.group(1)
        return f"https://www.bilibili.com/video/{bvid}/", bvid

    m_av = AVID_RE.search(text)
    if m_av and not text.startswith(("http://", "https://")):
        avid = m_av.group(1).lower()
        return f"https://www.bilibili.com/video/{avid}/", avid

    if "b23.tv/" in text:
        url = text if text.startswith(("http://", "https://")) else f"https://{text}"
        req = urllib.request.Request(
            url,
            headers={"User-Agent": "Mozilla/5.0"},
            method="HEAD",
        )
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                resolved = resp.geturl()
        except Exception:
            req_get = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req_get, timeout=15) as resp:
                resolved = resp.geturl()
        m_res = BVID_RE.search(resolved)
        if m_res:
            bvid = m_res.group(1)
            return f"https://www.bilibili.com/video/{bvid}/", bvid
        return resolved, None

    if text.startswith(("http://", "https://")):
        return text, None

    raise ValueError(f"Unrecognized Bilibili target: {raw}")


def find_yt_dlp() -> list[str]:
    """Locate yt-dlp command without mutating global environments."""
    direct = shutil.which("yt-dlp")
    if direct:
        return [direct]
    uvx = shutil.which("uvx")
    if uvx:
        return [uvx, "yt-dlp"]
    if importlib.util.find_spec("yt_dlp") is not None:
        return [sys.executable, "-m", "yt_dlp"]
    raise RuntimeError(
        "Neither `yt-dlp`, `uvx`, nor Python module `yt_dlp` was found. "
        "Install `uv` (for `uvx yt-dlp`) or `yt-dlp` first."
    )


def find_ffmpeg(explicit: str | None = None) -> str | None:
    """Locate ffmpeg via explicit flag, env var, PATH, or installed imageio_ffmpeg."""
    candidates: list[str | None] = [
        explicit,
        os.environ.get("FFMPEG_BIN"),
        shutil.which("ffmpeg"),
    ]
    for cand in candidates:
        if cand and Path(cand).is_file():
            return str(Path(cand))

    try:
        import imageio_ffmpeg  # type: ignore

        exe = imageio_ffmpeg.get_ffmpeg_exe()
        if exe and Path(exe).is_file():
            return exe
    except Exception:
        pass
    return None


def build_yt_dlp_command(
    yt_dlp_cmd: list[str],
    url: str,
    out_dir: Path,
    ffmpeg_bin: str | None,
    max_height: int,
    audio_only: bool,
    metadata_only: bool,
    cookies_from_browser: str | None,
) -> list[str]:
    cmd = list(yt_dlp_cmd)
    cmd += [
        "--write-info-json",
        "--write-description",
        "--write-subs",
        "--write-auto-subs",
        "--sub-langs",
        "all",
        "-o",
        str(out_dir / "%(id)s.%(ext)s"),
    ]
    if cookies_from_browser:
        cmd += ["--cookies-from-browser", cookies_from_browser]

    if metadata_only:
        cmd += ["--skip-download"]
    elif audio_only:
        cmd += ["-f", "bestaudio/best"]
    elif ffmpeg_bin:
        cmd += [
            "--ffmpeg-location",
            ffmpeg_bin,
            "-f",
            f"bestvideo[height<={max_height}][ext=mp4]+bestaudio[ext=m4a]"
            f"/best[height<={max_height}]/best",
            "--merge-output-format",
            "mp4",
        ]
    else:
        cmd += [
            "-f",
            f"best[height<={max_height}][ext=mp4]/best[ext=mp4]/best",
        ]

    cmd.append(url)
    return cmd


def summarize_info_json(info_path: Path) -> Path:
    data = json.loads(info_path.read_text(encoding="utf-8"))
    keys = [
        "id",
        "title",
        "uploader",
        "uploader_id",
        "upload_date",
        "timestamp",
        "duration",
        "view_count",
        "like_count",
        "comment_count",
        "tags",
        "description",
        "webpage_url",
    ]
    summary = {k: data.get(k) for k in keys}
    out_path = info_path.with_name(info_path.name.replace(".info.json", ".summary.json"))
    out_path.write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return out_path


def parse_danmaku(xml_path: Path) -> tuple[Path, int]:
    root = ET.fromstring(xml_path.read_text(encoding="utf-8", errors="ignore"))
    rows: list[tuple[float, str]] = []
    for node in root.findall("d"):
        p_attr = node.attrib.get("p", "0")
        try:
            ts = float(p_attr.split(",")[0])
        except ValueError:
            ts = 0.0
        text = (node.text or "").strip()
        if text:
            rows.append((ts, text))
    rows.sort(key=lambda item: item[0])
    out_path = xml_path.with_name(xml_path.name.replace(".danmaku.xml", ".danmaku.txt"))
    lines = []
    for ts, text in rows:
        mins, secs = divmod(int(ts), 60)
        lines.append(f"[{mins:02d}:{secs:02d}] {text}")
    out_path.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
    return out_path, len(rows)


def extract_audio(ffmpeg_bin: str, video_path: Path) -> Path:
    audio_path = video_path.with_suffix(".mp3")
    subprocess.run(
        [
            ffmpeg_bin,
            "-y",
            "-i",
            str(video_path),
            "-vn",
            "-acodec",
            "libmp3lame",
            "-b:a",
            "64k",
            str(audio_path),
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    return audio_path


def extract_frames_at(
    ffmpeg_bin: str, video_path: Path, frames_dir: Path, timestamps: Iterable[str]
) -> list[Path]:
    frames_dir.mkdir(parents=True, exist_ok=True)
    outputs: list[Path] = []
    for idx, ts in enumerate(timestamps, start=1):
        safe_ts = ts.strip().replace(":", "-")
        out_path = frames_dir / f"frame_{idx:02d}_{safe_ts}.png"
        subprocess.run(
            [
                ffmpeg_bin,
                "-y",
                "-ss",
                ts.strip(),
                "-i",
                str(video_path),
                "-frames:v",
                "1",
                str(out_path),
            ],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        outputs.append(out_path)
    return outputs


def sample_frames(
    ffmpeg_bin: str, video_path: Path, frames_dir: Path, interval_sec: float
) -> list[Path]:
    frames_dir.mkdir(parents=True, exist_ok=True)
    pattern = frames_dir / "sample_%03d.png"
    subprocess.run(
        [
            ffmpeg_bin,
            "-y",
            "-i",
            str(video_path),
            "-vf",
            f"fps=1/{interval_sec}",
            str(pattern),
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    return sorted(frames_dir.glob("sample_*.png"))


def split_video(
    ffmpeg_bin: str, video_path: Path, segments_dir: Path, minutes: int
) -> list[Path]:
    segments_dir.mkdir(parents=True, exist_ok=True)
    seg_seconds = minutes * 60
    pattern = segments_dir / f"{video_path.stem}_part_%02d.mp4"
    subprocess.run(
        [
            ffmpeg_bin,
            "-y",
            "-i",
            str(video_path),
            "-c",
            "copy",
            "-map",
            "0",
            "-f",
            "segment",
            "-segment_time",
            str(seg_seconds),
            "-reset_timestamps",
            "1",
            str(pattern),
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    return sorted(segments_dir.glob(f"{video_path.stem}_part_*.mp4"))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Fetch and unpack a Bilibili video for structured analysis."
    )
    parser.add_argument("target", help="b23.tv link, bilibili.com URL, BV ID, or av ID")
    parser.add_argument(
        "--out-dir",
        required=True,
        help="Destination directory (e.g. <project-root>/playground)",
    )
    parser.add_argument("--ffmpeg", default=None, help="Optional explicit ffmpeg binary path")
    parser.add_argument("--max-height", type=int, default=720, help="Max video height (default: 720)")
    parser.add_argument("--audio-only", action="store_true", help="Download audio stream only")
    parser.add_argument("--metadata-only", action="store_true", help="Download metadata/subs/danmaku only")
    parser.add_argument("--skip-download", action="store_true", help="Skip yt-dlp and post-process existing files")
    parser.add_argument("--cookies-from-browser", default=None, help="Optional browser name for yt-dlp cookies")
    parser.add_argument("--extract-audio", action="store_true", help="Extract 64kbps mp3 from local mp4")
    parser.add_argument("--frames-dir", default=None, help="Directory for extracted PNG frames")
    parser.add_argument("--frames-at", default=None, help="Comma-separated timestamps (e.g. 00:00:02,00:01:00)")
    parser.add_argument("--sample-interval", type=float, default=None, help="Extract 1 frame every N seconds")
    parser.add_argument("--split-minutes", type=int, default=None, help="Split long video into N-minute mp4 parts")
    parser.add_argument("--dry-run", action="store_true", help="Print resolved URL, tools, and command without running")
    args = parser.parse_args(argv)

    url, video_id = normalize_target(args.target)
    out_dir = Path(args.out_dir).expanduser().resolve()
    ffmpeg_bin = find_ffmpeg(args.ffmpeg)
    yt_dlp_cmd = None if args.skip_download else find_yt_dlp()

    dl_cmd = (
        build_yt_dlp_command(
            yt_dlp_cmd=yt_dlp_cmd,
            url=url,
            out_dir=out_dir,
            ffmpeg_bin=ffmpeg_bin,
            max_height=args.max_height,
            audio_only=args.audio_only,
            metadata_only=args.metadata_only,
            cookies_from_browser=args.cookies_from_browser,
        )
        if yt_dlp_cmd is not None
        else None
    )

    if args.dry_run:
        redacted_cmd = []
        skip_next = False
        for token in dl_cmd or []:
            if skip_next:
                redacted_cmd.append("<browser>")
                skip_next = False
                continue
            redacted_cmd.append(token)
            if token == "--cookies-from-browser":
                skip_next = True
        print(
            json.dumps(
                {
                    "resolved_url": url,
                    "video_id": video_id,
                    "out_dir": str(out_dir),
                    "yt_dlp": yt_dlp_cmd,
                    "ffmpeg_found": ffmpeg_bin is not None,
                    "command": redacted_cmd,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0

    out_dir.mkdir(parents=True, exist_ok=True)
    if dl_cmd is not None:
        subprocess.run(dl_cmd, check=True)

    # Locate artifacts for post-processing
    stem = video_id
    if stem is None:
        candidates = sorted(out_dir.glob("*.info.json"), key=lambda p: p.stat().st_mtime, reverse=True)
        if candidates:
            stem = candidates[0].name.removesuffix(".info.json")

    result: dict[str, object] = {
        "resolved_url": url,
        "video_id": stem,
        "out_dir": str(out_dir),
        "ffmpeg_found": ffmpeg_bin is not None,
    }

    if stem:
        info_path = out_dir / f"{stem}.info.json"
        if info_path.is_file():
            summary_path = summarize_info_json(info_path)
            result["summary_json"] = str(summary_path)

        danmaku_path = out_dir / f"{stem}.danmaku.xml"
        if danmaku_path.is_file():
            danmaku_txt, count = parse_danmaku(danmaku_path)
            result["danmaku_txt"] = str(danmaku_txt)
            result["danmaku_count"] = count

        video_path = out_dir / f"{stem}.mp4"
        if video_path.is_file():
            result["video_mp4"] = str(video_path)
            result["video_size_bytes"] = video_path.stat().st_size

            needs_ffmpeg = any(
                [args.extract_audio, args.frames_at, args.sample_interval, args.split_minutes]
            )
            if needs_ffmpeg and not ffmpeg_bin:
                raise RuntimeError("Requested audio/frame/split post-processing requires ffmpeg.")

            if ffmpeg_bin:
                if args.extract_audio:
                    result["audio_mp3"] = str(extract_audio(ffmpeg_bin, video_path))
                frames_dir = Path(args.frames_dir).expanduser().resolve() if args.frames_dir else out_dir / f"{stem}_frames"
                if args.frames_at:
                    ts_list = [t for t in args.frames_at.split(",") if t.strip()]
                    frames = extract_frames_at(ffmpeg_bin, video_path, frames_dir, ts_list)
                    result["frames_at_count"] = len(frames)
                    result["frames_dir"] = str(frames_dir)
                if args.sample_interval:
                    frames = sample_frames(ffmpeg_bin, video_path, frames_dir, args.sample_interval)
                    result["sampled_frames_count"] = len(frames)
                    result["frames_dir"] = str(frames_dir)
                if args.split_minutes:
                    seg_dir = out_dir / f"{stem}_segments"
                    segs = split_video(ffmpeg_bin, video_path, seg_dir, args.split_minutes)
                    result["segments_count"] = len(segs)
                    result["segments_dir"] = str(seg_dir)

    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
