"""One ASS layout shared by final rendering and pixel-based QC."""
import os
import re
import subprocess


def filter_path(path):
    # FFmpeg's filter parser consumes backslash escapes inside quoted paths.
    return str(path).replace("\\", "/").replace(":", "\\:").replace("'", "'\\''")


def ass_time(seconds):
    total = max(0, round(float(seconds) * 100))
    hours, rest = divmod(total, 360000)
    minutes, rest = divmod(rest, 6000)
    whole, centis = divmod(rest, 100)
    return f"{hours}:{minutes:02d}:{whole:02d}.{centis:02d}"


def ass_text(text):
    return str(text).replace("\\", "\\\\").replace("{", "\\{").replace("}", "\\}").replace("\r", "").replace("\n", r"\N")


def write_ass(path, subtitles, overlay, width, height, fonts_dir, safe=False, duration=None):
    overlay = overlay or {}
    size = max(8, min(160, int(overlay.get("font_size", 36))))
    if safe:
        size = max(24, min(size, round(height * .065)))
    family = "Noto Sans CJK KR"
    issues = []
    font_name = overlay.get("font_name")
    if font_name:
        if os.path.basename(font_name) != font_name:
            raise ValueError("Font name must be a basename")
        font_path = os.path.join(fonts_dir, font_name)
        if not os.path.isfile(font_path):
            issues.append("requested_font_missing")
        else:
            scanned = subprocess.run(["fc-scan", "--format", "%{family}", font_path], capture_output=True, text=True, timeout=5)
            if scanned.returncode or not scanned.stdout.strip():
                issues.append("requested_font_invalid")
            else:
                family = scanned.stdout.split(",")[0].strip()
    family = family.replace("\n", " ").replace("\r", " ").replace(",", " ")
    color = str(overlay.get("color", "#FFFFFF"))
    if not re.fullmatch(r"#[0-9A-Fa-f]{6}", color):
        color = "#FFFFFF"
    if safe:
        color = "#FFFFFF"
    ass_color = "&H00" + color[5:7] + color[3:5] + color[1:3]
    margin_x, margin_y = max(16, round(width * .05)), max(16, round(height * .05))
    style = f"{family},{size},{ass_color},&H000000FF,&H00000000,&H80000000,0,0,0,0,100,100,0,0,1,2,1"
    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {width}
PlayResY: {height}
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Caption,{style},2,{margin_x},{margin_x},{margin_y},1
Style: Title,{style},8,{margin_x},{margin_x},{margin_y},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    events = []
    samples = []
    for sub in subtitles:
        start, end = float(sub.get("start", 0)), float(sub.get("end", 0))
        if duration is not None:
            end = min(end, duration)
        if start < 0 or end <= start:
            issues.append("invalid_subtitle_interval")
            continue
        if str(sub.get("text", "")).strip():
            events.append(f"Dialogue: 0,{ass_time(start)},{ass_time(end)},Caption,,0,0,0,,{ass_text(sub['text'])}")
            samples.append((start + end) / 2)
    start, end = float(overlay.get("start_time", 0)), float(overlay.get("end_time", 5))
    if duration is not None:
        end = min(end, duration)
    if end > start >= 0:
        for key, name in (("title_text", "Title"), ("caption_text", "Caption")):
            if overlay.get(key):
                events.append(f"Dialogue: 1,{ass_time(start)},{ass_time(end)},{name},,0,0,0,,{ass_text(overlay[key])}")
                samples.append((start + end) / 2)
    with open(path, "w", encoding="utf-8") as output:
        output.write(header + "\n".join(events) + "\n")
    return {"ass_path": path, "fonts_dir": fonts_dir, "font_size": size,
            "font_family": family, "layout_issues": sorted(set(issues)),
            "sample_times": sorted(set(samples)), "event_count": len(events)}
