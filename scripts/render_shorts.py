#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
0원 쇼츠 자동 제작기 — 렌더러 v2 (퀄리티 업그레이드)
=====================================================

- 한국어 TTS(edge-tts): 나레이션을 **문장 단위**로 읽히고(문장 사이 0.16초 쉼),
  WordBoundary 낱말 시각으로 각 subtitle 덩어리의 시작·끝을 맞춤 (빠진 구간은 글자 비율 보간)
- 무료 이미지(Pexels / Pollinations flux·turbo / Wikimedia / LoremFlickr / Picsum) → 그라데이션
- 1080x1920 (9:16) 30fps, 컷마다 다른 Ken Burns 무빙
- 하단 자막: 문장부호 우선·12~14자 호흡 단위(어절 안 쪼갬), 음성은 narration · 화면 글자는 subtitle
- 컷 사이 암전 없음 (첫 컷 인트로 페이드 인 + 마지막 컷 1.4초 여운)
- BGM(-20dB 루프) + 컷 전환/컷별 SFX 자동 믹싱 (payload "bgm": false 로 끔)
- 컷별 효과(zoom_in·flash·shake)는 비주얼 레이어에만 적용, 자막은 항상 선명한 하드컷

GitHub Actions(ubuntu-latest)와 로컬 모두에서 동작합니다.

사용 예:
    python scripts/render_shorts.py --input payload.json --output output/shorts_final.mp4

payload.json 예:
{
  "title": "월급 300으로 시작한 부업 썰",
  "voice": "ko-KR-InJoonNeural",
  "rate": "+12%",
  "speed": 1.15,
  "tone": "유머 썰",
  "bgm": true,
  "character_sheet": "30s korean woman, bob hair, navy suit",
  "cuts": [
    {"narration": "말할 문장", "subtitle": "화면 자막", "visual_query": "english visual prompt",
     "effect": "zoom_in", "sfx": "whoosh"}
  ]
}
"""

from __future__ import annotations

import argparse
import asyncio
import array
import hashlib
import json
import math
import os
import random
import re
import shutil
import subprocess
import sys
import time
import wave
from pathlib import Path

# ----------------------------------------------------------------------------
# 기본 상수
# ----------------------------------------------------------------------------
W, H = 1080, 1920
FPS = 30
SAFE_TOP = 150          # 상단 안전 여백
HOOK_Y = 150            # 훅 타이틀 시작 y
SUB_BOTTOM = 1450       # 자막 블록 하단(릴스·쇼츠 UI 침범 방지)
STRIP_H = 430           # 자막 스트립 높이
STRIP_Y = SUB_BOTTOM - STRIP_H
SUB_MAX_W = 900
AMBER = (255, 205, 0)
AMBER_SOFT = (255, 214, 60)
SUB_WHITE = (255, 255, 255)
SUB_YELLOW = (255, 212, 0)     # @shortspick100 스타일 강조 노랑
SUB_SIZES = (104, 96, 90, 84, 78, 72, 66)   # 기존(88~52) 대비 +18% 크게

# 상품 GIF/영상이 올라가는 카드 (가운데, 하단 1200px 이하)
CARD_MAX_W, CARD_MAX_H, CARD_BOTTOM = 972, 780, 1150   # 자막 블록과 겹치지 않는 선

TAIL_LAST = 1.4         # 마지막 컷: 대사가 끝난 뒤 화면에 남기는 여운(초)

ROOT = Path(__file__).resolve().parent.parent
FONT_DIR = ROOT / "assets" / "fonts"
AUDIO_DIR = ROOT / "assets" / "audio"
BGM_PATH = AUDIO_DIR / "bgm_lofi.wav"
SFX_WHOOSH = AUDIO_DIR / "sfx_whoosh.wav"
SFX_POP = AUDIO_DIR / "sfx_pop.wav"
SFX_PUNCH = AUDIO_DIR / "sfx_punch.wav"      # 반전 컷 진입용 (직접 합성한 소리)

# 기본값 — 예전(+12% · 1.0x)이 너무 빠르고 기계적이라 조금 느리게 잡았습니다.
DEFAULT_VOICE = "ko-KR-InJoonNeural"
DEFAULT_RATE = "+5%"
DEFAULT_SPEED = 1.1
PAUSE_REVEAL_MS = 500        # 반전 컷 앞 짧은 무음(기본)
CUT_LONG_SECONDS = 5.0       # 이보다 긴 컷은 렌더 로그에 경고를 남깁니다(쇼츠 호흡)

# 기본 목소리 맵 — 아빠는 남성(인준), 엄마·아이는 여성(선히).
# payload "voices" 로 화자별 목소리를 덮어쓸 수 있고, "voice_styles" 는 화자별 말투(피치·볼륨·속도)까지 정합니다.
DEFAULT_VOICE_MAP = {"dad": "ko-KR-InJoonNeural", "mom": "ko-KR-SunHiNeural"}
DEFAULT_VOICE_STYLES = {
    "kid": {"pitch": "+40Hz", "volume": "+0%"},
    "whisper": {"pitch": "+40Hz", "volume": "-40%", "rate": "-10%"},
}

# ── 채널 고정 시리즈(트윈스파파 썰) ─────────────────────────────────────────
# 그림체와 가족 캐릭터는 편마다 바뀌면 시트콤 콘셉트가 깨지므로 렌더러 기본값으로 고정합니다.
# 커뮤니티 썰(template=community)이면 자동으로 켜지고, 다른 채널은 "preset": "twinspapa" 로 켭니다.
# 끌 때만 "preset": false (편집 화면에서는 이 값을 바꾸지 않습니다).
SERIES_PRESET = "twinspapa"
SERIES_STYLE = "korean webtoon style, soft warm lighting, clean lines"
SERIES_DAD = "40s korean man, round glasses, short black hair, navy t-shirt"
SERIES_TWINS = "korean twin boys about 9, identical faces, gray hoodies"
SERIES_GRANDMA = "korean grandmother in her 70s, short gray permed hair, beige cardigan"
SERIES_CAST = (SERIES_DAD, SERIES_TWINS)          # 기본 등장인물(할머니는 나오는 컷에만)
SERIES_GRANDMA_HINT = re.compile(r"grandmother|grandma|granny|할머니|할매|외할머니|친할머니", re.I)
SERIES_OFF = ("", "off", "none", "false", "0", "no")

# 화자별 자막 색 — 한 컷에 화자가 둘 이상이면 지금 말하는 화자 색으로 자막을 그립니다.
# dark: 어두운 영상 위(흰 글씨 자리), ink: 커뮤니티 썰의 흰 카드 위(검정 글씨 자리)
SPEAKER_SUB_COLORS = {
    "mom": {"dark": (255, 150, 184), "ink": (203, 40, 96)},      # 엄마 — 분홍 계열
    "kid": {"dark": (146, 216, 255), "ink": (24, 116, 176)},     # 아이 — 하늘색 계열
    "whisper": {"dark": (146, 216, 255), "ink": (24, 116, 176)},
}

UA = "shorts-maker/2.0 (https://github.com/twinspapa84/shorts-maker)"

FONT_CANDIDATES = [
    FONT_DIR / "NanumGothic-Bold.ttf",
    Path("/usr/share/fonts/truetype/nanum/NanumGothicBold.ttf"),
    Path("/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc"),
    Path("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"),
    Path("/usr/share/fonts/truetype/nanum/NanumGothic.ttf"),
    Path("/usr/share/fonts/opentype/pickle-hwp/NotoSansCJKkr-Regular.otf"),
    Path("/System/Library/Fonts/AppleSDGothicNeo.ttc"),
    Path("C:/Windows/Fonts/malgunbd.ttf"),
]


def log(msg: str) -> None:
    print(f"[render] {msg}", flush=True)


# ----------------------------------------------------------------------------
# 외부 도구
# ----------------------------------------------------------------------------
def find_ffmpeg() -> str:
    env = os.environ.get("FFMPEG_PATH")
    if env and Path(env).exists():
        return env
    p = shutil.which("ffmpeg")
    if p:
        return p
    try:  # pip install imageio-ffmpeg 로 들어오는 정적 바이너리
        import imageio_ffmpeg

        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        pass
    raise RuntimeError(
        "ffmpeg를 찾을 수 없습니다. `apt-get install -y ffmpeg` 또는 `pip install imageio-ffmpeg` 로 설치해 주세요."
    )


FFMPEG = find_ffmpeg()


def _has_filter(name: str) -> bool:
    """이 ffmpeg에 필터가 있는지 확인합니다(drawtext는 배포판에 따라 빠져 있을 수 있음)."""
    try:
        out = subprocess.run([FFMPEG, "-hide_banner", "-filters"],
                             stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=40)
        return re.search(rf"\b{name}\b", out.stdout.decode("utf-8", "replace")) is not None
    except Exception:  # noqa: BLE001
        return False


HAS_DRAWTEXT = _has_filter("drawtext")     # 조회·추천 카운트업에만 쓴다(없으면 숫자 고정)
HAS_ZOOMEXPAND = _has_filter("zoompan")


def run(cmd: list[str], *, quiet: bool = True, timeout: int = 900) -> subprocess.CompletedProcess:
    proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=timeout)
    if proc.returncode != 0:
        tail = proc.stdout.decode("utf-8", "replace")[-1800:]
        raise RuntimeError(f"명령 실패({proc.returncode}): {' '.join(cmd[:6])} ...\n{tail}")
    if not quiet:
        print(proc.stdout.decode("utf-8", "replace")[-1500:])
    return proc


def find_font_path() -> Path:
    env = os.environ.get("FONT_PATH")
    if env and Path(env).exists():
        return Path(env)
    for p in FONT_CANDIDATES:
        if p.exists():
            return p
    raise RuntimeError(
        "한국어 폰트를 찾을 수 없습니다. assets/fonts/NanumGothic-Bold.ttf 를 두거나 FONT_PATH 를 지정해 주세요."
    )


FONT_PATH = find_font_path()


def _drawtext_works() -> bool:
    """drawtext 가 실제로 동작하는지(fontfile·한글·%{eif} 확장) 1프레임으로 확인합니다.
    배포판에 따라 drawtext가 빠져 있을 수 있어, 안 되면 카운트업만 조용히 끕니다."""
    if not HAS_DRAWTEXT:
        return False
    try:
        import tempfile

        tmp = Path(tempfile.mkdtemp(prefix="dt_")) / "probe.mp4"
        font = str(FONT_PATH).replace("\\", "/")
        flt = (f"drawtext=fontfile='{font}':text='조회 %{{eif\\:trunc(12+1*t)\\:d}}'"
               f":fontsize=14:fontcolor=0x686E78:x=2:y=2")
        proc = subprocess.run(
            [FFMPEG, "-hide_banner", "-v", "error", "-y", "-f", "lavfi",
             "-i", "color=c=white:s=64x64:d=0.2:r=10", "-vf", flt,
             "-frames:v", "1", str(tmp)],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=60,
        )
        return proc.returncode == 0 and tmp.exists() and tmp.stat().st_size > 0
    except Exception:  # noqa: BLE001
        return False


HAS_DRAWTEXT = HAS_DRAWTEXT and _drawtext_works()


def load_font(size: int):
    from PIL import ImageFont

    if FONT_PATH.suffix.lower() == ".ttc":
        for idx in range(4):
            try:
                f = ImageFont.truetype(str(FONT_PATH), size, index=idx)
                if f.getbbox("가")[2] > 0:
                    return f
            except Exception:
                continue
        return ImageFont.truetype(str(FONT_PATH), size, index=0)
    return ImageFont.truetype(str(FONT_PATH), size)


# ----------------------------------------------------------------------------
# 오디오 길이 / TTS
# ----------------------------------------------------------------------------
def audio_duration(path: Path) -> float:
    """ffprobe가 있으면 ffprobe, 없으면 ffmpeg로 디코딩해 정확히 잽니다."""
    ffprobe = shutil.which("ffprobe")
    if ffprobe:
        try:
            out = subprocess.run(
                [ffprobe, "-v", "error", "-show_entries", "format=duration",
                 "-of", "default=nw=1:nk=1", str(path)],
                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=60,
            )
            val = out.stdout.decode().strip()
            if val:
                return float(val)
        except Exception:
            pass
    wav = path.with_suffix(".probe.wav")
    run([FFMPEG, "-y", "-i", str(path), "-ac", "1", "-ar", "16000", "-f", "wav", str(wav)])
    with wave.open(str(wav), "rb") as w:
        dur = w.getnframes() / float(w.getframerate())
    wav.unlink(missing_ok=True)
    return dur


FALLBACK_VOICES = {
    "ko-KR-InJoonNeural": ["ko-KR-InJoonNeural", "ko-KR-HyunsuMultilingualNeural", "ko-KR-SunHiNeural"],
    "ko-KR-HyunsuMultilingualNeural": ["ko-KR-HyunsuMultilingualNeural", "ko-KR-InJoonNeural"],
    "ko-KR-SunHiNeural": ["ko-KR-SunHiNeural", "ko-KR-InJoonNeural"],
}

# 화자 이름 → 목소리. 지정이 없으면 예전처럼 payload의 기본 voice 하나만 씁니다(하위 호환).
SPEAKER_VOICES = {
    "dad": "ko-KR-InJoonNeural",
    "mom": "ko-KR-SunHiNeural",
    "kid": "ko-KR-SunHiNeural",
    "whisper": "ko-KR-SunHiNeural",
    "narrator": "ko-KR-InJoonNeural",
}

# 같은 화자를 가리키는 다른 이름들 → 위 키로 모아 줍니다(voices 로 한 번에 바꾸려면 필요).
SPEAKER_ALIASES = {
    "father": "dad", "husband": "dad", "male": "dad", "아빠": "dad", "아버지": "dad", "남편": "dad",
    "mother": "mom", "wife": "mom", "female": "mom", "엄마": "mom", "어머니": "mom", "아내": "mom",
    "narration": "narrator", "해설": "narrator", "나레이션": "narrator",
    # 아이 — 첫째·둘째 모두 같은 아이 목소리로 (속삭임은 따로 whisper)
    "아이": "kid", "첫째": "kid", "둘째": "kid", "아들": "kid", "딸": "kid",
    "son": "kid", "child": "kid", "children": "kid", "boy": "kid",
    # 속삭임 — 같은 목소리지만 볼륨을 낮추고 살짝 느리게 읽습니다(voice_styles 로 조정)
    "속삭임": "whisper", "속삭": "whisper", "귓속말": "whisper", "whispering": "whisper",
}


def _voice_spec(value: str) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()


def canonical_speaker(name: str) -> str:
    key = _voice_spec(name).lower()
    return SPEAKER_ALIASES.get(key, key)


def truthy(value) -> bool:
    """JSON에서 true/"true"/1/"1" 은 켜짐, false/"false"/0/"" 은 꺼짐으로 봅니다."""
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() not in ("", "0", "false", "no", "off")


def build_voice_styles(payload: dict) -> dict:
    """payload["voice_styles"] — 화자별 목소리·피치·볼륨·속도.

    예) {"kid": {"voice": "ko-KR-SunHiNeural", "pitch": "+40Hz", "volume": "+0%"},
         "whisper": {"voice": "ko-KR-SunHiNeural", "pitch": "+40Hz", "volume": "-40%", "rate": "-10%"}}
    · 없으면 아이·속삭임만 기본 스타일(피치·볼륨)이 붙고, 나머지는 예전과 똑같이 읽힙니다(하위 호환).
    """
    out: dict[str, dict] = {k: dict(v) for k, v in DEFAULT_VOICE_STYLES.items()}
    raw = payload.get("voice_styles")
    if isinstance(raw, dict):
        for k, v in raw.items():
            key = canonical_speaker(k)
            if not key or not isinstance(v, dict):
                continue
            style = out.setdefault(key, {})
            for field in ("voice", "pitch", "volume", "rate"):
                val = v.get(field)
                if isinstance(val, str) and val.strip():
                    style[field] = val.strip()
    return out


def build_voice_map(payload: dict, default_voice: str = "") -> dict:
    """payload["voices"] 로 화자별 목소리를 바꿀 수 있습니다. 예: {"mom": "ko-KR-SunHiNeural"}

    따로 정하지 않은 아빠·해설은 payload의 기본 voice를 그대로 씁니다(기존 설정 유지).
    """
    out = dict(SPEAKER_VOICES)
    out.update(DEFAULT_VOICE_MAP)
    if default_voice:
        out["dad"] = default_voice
        out["narrator"] = default_voice
    raw = payload.get("voices")
    if isinstance(raw, dict):
        for k, v in raw.items():
            key = canonical_speaker(k)
            val = _voice_spec(v)
            if key and val:
                out[key] = val
    return out


def resolve_voice(voice_map: dict, default_voice: str, *, speaker: str = "", voice: str = "") -> tuple[str, str]:
    """(목소리 id, 화자 이름) — 화자·목소리 지정이 없으면 기존 기본 보이스 그대로(하위 호환)."""
    vid = _voice_spec(voice)
    spk = _voice_spec(speaker)
    if vid and ("-Neural" in vid or vid.lower().startswith("ko-") or vid.lower().startswith("en-")):
        return vid, spk.lower()
    if spk:
        key = canonical_speaker(spk)
        return voice_map.get(key) or voice_map.get(spk.lower()) or default_voice, spk
    if vid:
        key = canonical_speaker(vid)
        return voice_map.get(key) or default_voice, vid
    return default_voice, ""


async def _tts_async(text: str, voice: str, rate: str, out_path: Path, pitch: str = "+0Hz", volume: str = "+0%") -> list[dict]:
    import edge_tts

    # 낱말별 시각(WordBoundary)을 받아야 자막을 말에 정확히 붙일 수 있습니다.
    # edge-tts 7.x 기본값은 SentenceBoundary라서 명시하지 않으면 낱말 시각이 오지 않습니다.
    try:
        comm = edge_tts.Communicate(text, voice, rate=rate, pitch=pitch, volume=volume,
                                   boundary="WordBoundary")
    except TypeError:                      # boundary 인자가 없는 구버전
        comm = edge_tts.Communicate(text, voice, rate=rate, pitch=pitch, volume=volume)
    words: list[dict] = []
    sentences: list[dict] = []
    with out_path.open("wb") as f:
        async for chunk in comm.stream():
            ctype = chunk.get("type")
            if ctype == "audio":
                f.write(chunk["data"])
            elif ctype in ("WordBoundary", "SentenceBoundary"):
                item = {
                    "offset": float(chunk.get("offset", 0)) / 10_000_000.0,
                    "duration": float(chunk.get("duration", 0)) / 10_000_000.0,
                    "text": str(chunk.get("text") or ""),
                }
                (words if ctype == "WordBoundary" else sentences).append(item)
    return words or sentences


def synthesize(text: str, voice: str, rate: str, out_path: Path, pitch: str = "+0Hz",
               volume: str = "+0%") -> list[dict]:
    voices = FALLBACK_VOICES.get(voice, [voice, "ko-KR-SunHiNeural"])
    last_err: Exception | None = None
    for v in voices:
        for attempt in range(3):
            try:
                bounds = asyncio.run(_tts_async(text, v, rate, out_path, pitch=pitch, volume=volume))
                if out_path.exists() and out_path.stat().st_size > 1200:
                    return bounds
                raise RuntimeError("빈 오디오 파일")
            except Exception as e:  # noqa: BLE001
                last_err = e
                log(f"  TTS 재시도 {attempt + 1}/3 ({v}): {e}")
                time.sleep(1.2 * (attempt + 1))
    raise RuntimeError(f"TTS 생성 실패: {last_err}")


TTS_SR = 24000          # edge-tts 한국어 기본 샘플레이트
SENT_GAP = 0.16         # 문장 사이 빈틈(초) — edge-tts의 긴 정적 대신 고정
SENT_SPLIT = re.compile(r"(?<=[.!?…])\s+")


def split_sentences(text: str) -> list[str]:
    """TTS용 문장 나누기 — 마침표·물음표·느낌표·말줄임표 뒤 공백에서만 끊습니다.
    (숫자 사이 3.5 같은 소수점은 공백이 뒤따르지 않아 안전합니다.)"""
    text = re.sub(r"\s+", " ", (text or "")).strip()
    if not text:
        return []
    parts = [s.strip() for s in SENT_SPLIT.split(text) if s.strip()]
    return parts or [text]


def _read_wav_mono(path: Path) -> tuple[array.array, int]:
    with wave.open(str(path), "rb") as w:
        if w.getnchannels() != 1 or w.getsampwidth() != 2:
            raise RuntimeError(f"모노 16bit WAV가 아닙니다: {path.name}")
        sr = w.getframerate()
        data = w.readframes(w.getnframes())
    samples = array.array("h")
    samples.frombytes(data)
    return samples, sr


def _write_wav_mono(path: Path, samples: "array.array", sr: int) -> None:
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(samples.tobytes())


def trim_silence(src: Path, dst: Path, head: float = 0.05, tail: float = 0.14,
                 thr_db: float = -45.0) -> tuple[float, float]:
    """TTS 앞뒤 무음/숨소리 여백만 잘라 냅니다(말소리는 건드리지 않음).
    edge-tts는 앞뒤에 0.3~1초씩 여백을 붙이므로 컷마다 그대로 쓰면 빈 공간이 남습니다.
    돌려주는 값: (잘라낸 뒤 길이, 앞에서 잘라낸 시간) — WordBoundary 시각 보정에 씁니다."""
    tmp = dst.with_suffix(".raw.wav")
    run([FFMPEG, "-y", "-i", str(src), "-ac", "1", "-ar", str(TTS_SR),
         "-c:a", "pcm_s16le", str(tmp)])
    samples, sr = _read_wav_mono(tmp)
    tmp.unlink(missing_ok=True)
    if not samples:
        raise RuntimeError("빈 오디오")
    thr = int(32768 * (10 ** (thr_db / 20.0)))
    first = next((i for i, v in enumerate(samples) if abs(v) > thr), None)
    last = next((i for i, v in enumerate(reversed(samples)) if abs(v) > thr), None)
    if first is None or last is None:
        raise RuntimeError("무음만 있는 오디오")
    start = max(0, first - int(head * sr))
    end = min(len(samples), len(samples) - last + int(tail * sr))
    if end - start < int(0.08 * sr):
        start, end = 0, len(samples)
    out = samples[start:end]
    _write_wav_mono(dst, out, sr)
    return len(out) / float(sr), start / float(sr)


def cut_segments(cut: dict, narration: str, voice_map: dict, default_voice: str,
                 voice_styles: dict | None = None,
                 explicit_voices: dict | None = None) -> tuple[list[dict], str]:
    """컷에서 읽을 대사 목록을 뽑습니다. → (segments, 읽을 전체 문장)

    · cuts[].dialog = [{"speaker": "dad", "text": "..."}, ...] 이면 대사 블록마다 화자를 따로 씁니다(대화형).
    · dialog 문자열은 "아빠: 대사" / "엄마: 대사" 형식도 됩니다.
    · dialog가 없으면 narration 한 덩어리를 cuts[].speaker / cuts[].voice 목소리로 읽습니다.
    · voice_styles(화자별 피치·볼륨·속도)가 있으면 조각마다 rate/pitch/volume 을 달고 갑니다.
    """
    styles = voice_styles or {}
    explicit_voices = {canonical_speaker(k): v for k, v in (explicit_voices or {}).items()}

    def seg_style(key: str, item_style: dict | None = None) -> tuple[str, str, str, str]:
        """(목소리, 피치, 볼륨, 속도) — 우선순위 대사별 지정 > payload voices > voice_styles > 기본."""
        st = dict(styles.get(key) or {})
        if item_style:
            st.update({k: v for k, v in item_style.items() if isinstance(v, str) and v.strip()})
        return (str(st.get("voice") or "").strip(), str(st.get("pitch") or "").strip(),
                str(st.get("volume") or "").strip(), str(st.get("rate") or "").strip())

    segs: list[dict] = []
    raw = cut.get("dialog")
    if raw is None:
        raw = cut.get("lines")
    if isinstance(raw, dict):
        raw = [raw]
    if isinstance(raw, list) and raw:
        for item in raw:
            speaker, voice, text = "", "", ""
            disp = ""
            item_style: dict = {}
            if isinstance(item, dict):
                text = str(item.get("text") or item.get("narration") or item.get("subtitle") or "").strip()
                disp = str(item.get("subtitle") or "").strip()   # 화면에는 이 문장(대사별 자막)
                speaker = item.get("speaker", "") or ""
                voice = item.get("voice", "") or ""
                for field in ("pitch", "volume", "rate"):
                    val = item.get(field)
                    if isinstance(val, str) and val.strip():
                        item_style[field] = val.strip()
            elif isinstance(item, str):
                text = item.strip()
                m = re.match(r"^([^:：]{1,12})[:：]\s*(.+)$", text)
                if m:
                    speaker, text = m.group(1), m.group(2).strip()
            if not text:
                continue
            key = canonical_speaker(str(speaker))
            st_voice, st_pitch, st_volume, st_rate = seg_style(key, item_style)
            v, spk = resolve_voice(voice_map, default_voice, speaker=str(speaker), voice=str(voice))
            # payload voices 로 콕 집어 정한 화자는 voice_styles 의 목소리보다 우선합니다
            if st_voice and not _voice_spec(voice) and key not in explicit_voices:
                v = st_voice
            segs.append({"text": text, "voice": v, "speaker": spk, "speaker_key": key,
                         "pitch": st_pitch, "volume": st_volume, "rate": st_rate,
                         "display": disp or text})

    if not segs:
        text = (narration or "").strip()
        if text:
            speaker = str(cut.get("speaker") or "")
            key = canonical_speaker(speaker)
            st_voice, st_pitch, st_volume, st_rate = seg_style(key)
            v, spk = resolve_voice(voice_map, default_voice, speaker=speaker,
                                   voice=str(cut.get("voice") or ""))
            if st_voice and not _voice_spec(str(cut.get("voice") or "")) and key not in explicit_voices:
                v = st_voice
            segs = [{"text": text, "voice": v, "speaker": spk, "speaker_key": key,
                     "pitch": st_pitch, "volume": st_volume, "rate": st_rate, "display": text}]

    spoken = " ".join(re.sub(r"\s+", " ", s["text"]).strip() for s in segs if s.get("text"))
    return segs, spoken


def synthesize_segments(segments: list[dict], rate: str, out_mp3: Path,
                        pitch: str = "+0Hz", lead_pause: float = 0.0,
                        volume: str = "+0%") -> tuple[list[dict], float, Path]:
    """여러 화자의 대사를 이어 붙여 한 컷의 음성을 만듭니다.

    · 문장 단위로 읽고 사이 쉼을 0.16초로 고정합니다(문장 중간 끊김 없음).
    · 화자가 바뀌는 자리는 쉼을 조금 더(1.7배) 둬서 대화처럼 들리게 합니다.
    · 조각(segment)마다 voice·rate·pitch·volume 을 따로 넘기면 그 값으로 읽습니다
      (없으면 인자로 받은 컷 공통값 — 예전과 똑같은 결과 · 하위 호환).
    · lead_pause > 0 이면 앞에 그만큼 무음을 깝니다(반전 컷 직전 0.5초 정적).
    반환: (WordBoundary 목록, 무음 정리 후 길이, 합친 WAV 경로) — 시각은 lead_pause 만큼 밀려 있습니다.
    """
    jobs: list[tuple[str, dict]] = []
    for si, seg in enumerate(segments):
        text = re.sub(r"\s+", " ", str(seg.get("text") or "")).strip()
        if not text:
            continue
        job = {
            "seg": si,
            "voice": str(seg.get("voice") or DEFAULT_VOICE),
            "speaker": str(seg.get("speaker") or ""),
            "speaker_key": str(seg.get("speaker_key") or ""),
            "rate": str(seg.get("rate") or "").strip() or rate,
            "pitch": str(seg.get("pitch") or "").strip() or pitch,
            "volume": str(seg.get("volume") or "").strip() or volume,
        }
        for sent in split_sentences(text) or [text]:
            jobs.append((sent, job))
    if not jobs:
        raise RuntimeError("읽을 대사가 없습니다")

    merged = array.array("h")
    sr = TTS_SR
    bounds: list[dict] = []
    offset = 0.0
    logged: set[tuple[str, str, str, str]] = set()
    lead = max(0.0, float(lead_pause or 0.0))
    if lead > 0:
        merged.extend(array.array("h", [0] * int(lead * sr)))
        offset += lead
    try:
        for k, (sent, job) in enumerate(jobs):
            voice = job["voice"]
            spk = job["speaker"]
            raw = out_mp3.with_name(f"{out_mp3.stem}_s{k}.mp3")
            clean = raw.with_suffix(".wav")
            if k:
                time.sleep(0.12)          # 문장 수만큼만 호출 — edge-tts 한도를 건드리지 않게
            tag = (job["voice"], job["rate"], job["pitch"], job["volume"])
            if tag not in logged and (job["pitch"] != pitch or job["volume"] != volume or job["rate"] != rate):
                logged.add(tag)
                log(f"  TTS 화자 스타일: {spk or job['speaker_key'] or voice} · {voice}"
                    f" · pitch {job['pitch']} · vol {job['volume']} · rate {job['rate']}")
            sb = synthesize(sent, voice, job["rate"], raw, pitch=job["pitch"], volume=job["volume"])
            dur, head_off = trim_silence(raw, clean)
            if dur <= 0.08:
                raise RuntimeError(f"문장 오디오 길이 이상({dur:.2f}s)")
            for b in sb:
                bounds.append({
                    "offset": offset + max(0.0, float(b.get("offset", 0.0)) - head_off),
                    "duration": float(b.get("duration", 0.0) or 0.0),
                    "text": str(b.get("text") or ""),
                    "voice": voice,
                    "speaker": spk,
                    "speaker_key": job["speaker_key"],
                    "seg": int(job.get("seg", 0)),
                })
            samples, sr = _read_wav_mono(clean)
            merged.extend(samples)
            offset += len(samples) / float(sr)
            if k < len(jobs) - 1:
                nxt = jobs[k + 1][1]
                changed = (nxt["voice"] != voice) or (nxt["speaker_key"] and nxt["speaker_key"] != job["speaker_key"])
                gap = SENT_GAP * (1.7 if changed else 1.0)
                merged.extend(array.array("h", [0] * int(gap * sr)))
                offset += gap
    except Exception as e:  # noqa: BLE001
        log(f"  문장 단위 TTS 실패 → 컷 전체로 다시 시도합니다: {e}")
        text = " ".join(t for t, _v in jobs)
        voice = jobs[0][1]["voice"]
        sb = synthesize(text, voice, jobs[0][1]["rate"], out_mp3,
                        pitch=jobs[0][1]["pitch"], volume=jobs[0][1]["volume"])
        clean = out_mp3.with_suffix(".clean.wav")
        dur, head_off = trim_silence(out_mp3, clean)
        shifted = [{"offset": max(0.0, float(b.get("offset", 0.0)) - head_off),
                    "duration": float(b.get("duration", 0.0) or 0.0),
                    "text": str(b.get("text") or ""),
                    "voice": voice, "speaker": jobs[0][1]["speaker"],
                    "speaker_key": jobs[0][1]["speaker_key"], "seg": 0} for b in sb]
        return shifted, dur, clean

    audio_path = out_mp3.with_name(f"{out_mp3.stem}.wav")
    _write_wav_mono(audio_path, merged, sr)
    return bounds, len(merged) / float(sr), audio_path


def synthesize_cut(text: str, voice: str, rate: str, out_mp3: Path,
                   pitch: str = "+0Hz") -> tuple[list[dict], float, Path]:
    """한 목소리로 읽는 예전 방식(하위 호환) — 내부는 synthesize_segments와 같습니다."""
    return synthesize_segments([{"text": text, "voice": voice, "speaker": ""}],
                               rate, out_mp3, pitch=pitch)


# ----------------------------------------------------------------------------
# 비주얼 소스
# ----------------------------------------------------------------------------
def _http_get(url: str, *, timeout: int = 60, headers: dict | None = None) -> bytes:
    import requests

    h = {"User-Agent": UA}
    if headers:
        h.update(headers)
    r = requests.get(url, timeout=timeout, headers=h, allow_redirects=True)
    r.raise_for_status()
    return r.content


def _is_image(data: bytes) -> bool:
    """HTML 오류 페이지를 이미지로 착각하지 않도록 PIL로 실제 디코딩해 봅니다."""
    if len(data) < 10_000:
        return False
    try:
        import io

        from PIL import Image

        with Image.open(io.BytesIO(data)) as im:
            im.verify()
        with Image.open(io.BytesIO(data)) as im:
            return min(im.size) >= 400
    except Exception:
        return False


def pexels_visual(query: str, api_key: str, dest: Path, seed: int) -> tuple[str, str] | None:
    """Pexels에서 세로 영상/사진을 받아옵니다. 실패하면 None."""
    if not api_key:
        return None
    headers = {"Authorization": api_key}
    try:
        import requests

        r = requests.get(
            "https://api.pexels.com/videos/search",
            params={"query": query, "orientation": "portrait", "per_page": 8, "size": "medium"},
            headers=headers, timeout=30,
        )
        if r.ok:
            videos = r.json().get("videos", [])
            random.Random(seed).shuffle(videos)
            for v in videos[:4]:
                files = [f for f in v.get("video_files", []) if f.get("file_type") == "video/mp4"]
                files = [f for f in files if (f.get("height") or 0) >= 720 and (f.get("width") or 0) < (f.get("height") or 0)]
                files.sort(key=lambda f: abs((f.get("height") or 1080) - 1920))
                for f in files[:1]:
                    try:
                        data = _http_get(f["link"], timeout=90)
                        if len(data) > 200_000:
                            p = dest.with_suffix(".pexels.mp4")
                            p.write_bytes(data)
                            return str(p), "pexels"
                    except Exception:
                        continue

        r = requests.get(
            "https://api.pexels.com/v1/search",
            params={"query": query, "orientation": "portrait", "per_page": 8},
            headers=headers, timeout=30,
        )
        if r.ok:
            photos = r.json().get("photos", [])
            random.Random(seed).shuffle(photos)
            for p in photos[:3]:
                try:
                    data = _http_get(p["src"]["large2x"], timeout=60)
                    if _is_image(data):
                        d = dest.with_suffix(".pexels.jpg")
                        d.write_bytes(data)
                        return str(d), "pexels"
                except Exception:
                    continue
    except Exception as e:  # noqa: BLE001
        log(f"  Pexels 실패: {e}")
    return None


POLLINATIONS_STYLE = (
    "vertical 9:16 composition, cinematic lighting, shallow depth of field, "
    "photorealistic, high detail, no text, no watermark, korean everyday life"
)


def pollinations_visual(query: str, dest: Path, seed: int, model: str = "flux",
                        wait_budget: float = 18.0) -> tuple[str, str] | None:
    """Pollinations.ai 무료 이미지. 402(한도)는 짧게 기다렸다 한 번만 재시도합니다."""
    import requests
    from urllib.parse import quote

    if os.environ.get("NO_POLLINATIONS"):
        return None
    prompt = f"{query}, {POLLINATIONS_STYLE}"
    url = (
        "https://image.pollinations.ai/prompt/"
        + quote(prompt, safe="")
        + f"?width=1080&height=1920&nologo=true&seed={seed}&model={model}"
    )
    waited = 0.0
    for attempt in range(2):
        try:
            r = requests.get(url, timeout=100, headers={"User-Agent": UA}, allow_redirects=True)
            if r.status_code == 402:
                wait = 15.0
                try:
                    info = r.json().get("error", {})
                    m = re.search(r"Retry after (\d+)", str(info.get("message", "")))
                    if m:
                        wait = float(m.group(1)) + 2.0
                except Exception:  # noqa: BLE001
                    pass
                if waited + wait > wait_budget:
                    log(f"  Pollinations({model}) 무료 한도 — 다음 소스로 넘어갑니다.")
                    return None
                log(f"  Pollinations({model}) 한도: {wait:.0f}초 대기 후 재시도…")
                time.sleep(wait)
                waited += wait
                continue
            if r.status_code in (429, 500, 502, 503, 504):
                log(f"  Pollinations({model}) {r.status_code} — 재시도 {attempt + 1}/2")
                time.sleep(1.5 + attempt * 2)
                continue
            r.raise_for_status()
            data = r.content
            if not _is_image(data):
                raise RuntimeError(f"이미지 아님({len(data)}B)")
            p = dest.with_suffix(f".{model}.jpg")
            p.write_bytes(data)
            return str(p), f"pollinations-{model}"
        except Exception as e:  # noqa: BLE001
            log(f"  Pollinations({model}) 재시도 {attempt + 1}/2: {e}")
            time.sleep(1.5 + attempt * 2)
    return None


COMMONS_STOP = {
    "cinematic", "lighting", "photo", "photograph", "photorealistic", "high", "detail",
    "moody", "shallow", "depth", "field", "vertical", "composition", "korean", "bokeh",
    "soft", "warm", "scene", "view", "close", "background", "blurred", "film", "style",
    "still", "shot", "lifestyle", "everyday", "life", "no", "text", "watermark", "9", "16",
    "and", "with", "the", "for", "from", "into", "very", "ultra", "realistic", "portrait",
}

# 사진이 아니라 자료·도해·로고인 제목은 배경으로 쓰지 않습니다(지도·도표·로고 등)
BAD_TITLE = re.compile(
    r"(\bmap\b|\bplan\b|diagram|graph\b|chart|logo|poster|book cover|document|screenshot|"
    r"\bstamp\b|banknote|\bcoin\b|drawing|painting|sketch|illustration|infographic|sheet music|"
    r"\bpage\b|manuscript|\bbank\b|seal\b|coat of arms|\bflag\b|workboard|interface|\bui\b|"
    r"\bapps?\b|billboard|whiteboard|signage|text|screens?hot)", re.I)


def _keywords(query: str) -> list[str]:
    return [w for w in re.findall(r"[a-zA-Z]+", (query or "").lower())
            if len(w) > 2 and w not in COMMONS_STOP]


def _relevance(title: str, words: list[str]) -> int:
    """제목에 검색어가 '단어 단위로' 들어 있는지 세어 봅니다(manager ≠ man)."""
    t = (title or "").lower()
    return sum(1 for w in words if re.search(rf"\b{re.escape(w)}\b", t))


def openverse_visual(query: str, dest: Path, seed: int, *, sources: str = "",
                    timeout: int = 20) -> tuple[str, str] | None:
    """Openverse(StockSnap·Flickr·위키미디어 통합)에서 키 없이 실제 사진을 찾습니다.
    sources 를 주면 그 제공처만 봅니다(사진 품질이 좋은 곳부터)."""
    import requests

    words = _keywords(query)
    if not words:
        return None
    need = 2 if len(words) > 2 else 1
    params = {"q": " ".join(words[:3]), "page_size": 10, "license_type": "all",
              "aspect_ratio": "tall", "size": "large"}
    if sources:
        params["source"] = sources
    try:
        r = requests.get("https://api.openverse.org/v1/images/", params=params,
                         headers={"User-Agent": UA}, timeout=timeout)
        if not r.ok:
            log(f"  Openverse {r.status_code}")
            return None
        results = r.json().get("results", [])
    except Exception as e:  # noqa: BLE001
        log(f"  Openverse 실패: {e}")
        return None

    rnd = random.Random(seed)
    scored = []
    for it in results:
        title = it.get("title") or ""
        if BAD_TITLE.search(title):
            continue
        score = _relevance(title, words)
        if score < need:
            continue
        portrait = 1 if (it.get("height") or 0) > (it.get("width") or 0) else 0
        scored.append((score, portrait, rnd.random(), it))
    scored.sort(key=lambda x: (-x[0], -x[1], x[2]))

    for _s, _p, _r, it in scored[:3]:
        url = it.get("url")
        if not url:
            continue
        try:
            data = _http_get(url, timeout=40)
            if not _is_image(data):
                continue
            p = dest.with_suffix(".openverse.jpg")
            p.write_bytes(data)
            log(f"  Openverse: {(it.get('title') or '')[:44]}")
            return str(p), "openverse"
        except Exception:
            continue
    return None


def commons_visual(query: str, dest: Path, seed: int) -> tuple[str, str] | None:
    """Wikimedia Commons에서 키 없이 실제 사진을 찾습니다."""
    import requests

    words = _keywords(query)
    if not words:
        return None
    candidates = []
    for n in (4, 3, 2, 1):
        q = " ".join(words[:n])
        if q and q not in candidates:
            candidates.append(q)

    for q in candidates[:3]:
        try:
            r = requests.get(
                "https://commons.wikimedia.org/w/api.php",
                params={
                    "action": "query", "format": "json", "generator": "search",
                    "gsrnamespace": 6, "gsrsearch": f"{q} filetype:bitmap", "gsrlimit": 8,
                    "prop": "imageinfo", "iiprop": "url|mime|size", "iiurlwidth": 1200,
                },
                headers={"User-Agent": UA}, timeout=20,
            )
            if not r.ok:
                continue
            pages = r.json().get("query", {}).get("pages", {})
            ordered = [v for _, v in sorted(pages.items(), key=lambda kv: kv[1].get("index", 999))]
            for page in ordered:
                info = (page.get("imageinfo") or [{}])[0]
                if info.get("mime") not in ("image/jpeg", "image/png"):
                    continue
                if (info.get("width") or 0) < 700:
                    continue
                title = page.get("title") or ""
                # 검색어와 무관한 사진(지도·도해·로고 등)은 배경으로 쓰지 않습니다
                if BAD_TITLE.search(title) or _relevance(title, words) < min(2, len(words)):
                    continue
                url = info.get("thumburl") or info.get("url")
                if not url:
                    continue
                try:
                    data = _http_get(url, timeout=40)
                    if not _is_image(data):
                        continue
                    p = dest.with_suffix(".commons.jpg")
                    p.write_bytes(data)
                    log(f"  Wikimedia: {page.get('title', '')[:48]} ({q})")
                    return str(p), "wikimedia"
                except Exception:
                    continue
        except Exception as e:  # noqa: BLE001
            log(f"  Wikimedia 실패: {e}")
    return None


def loremflickr_visual(query: str, dest: Path, seed: int) -> tuple[str, str] | None:
    """LoremFlickr — 키 없이 태그 기반 사진. 서비스가 불안정하면 조용히 건너뜁니다."""
    import requests

    words = [w for w in re.findall(r"[a-zA-Z]+", (query or "").lower())
             if len(w) > 2 and w not in COMMONS_STOP]
    if not words:
        return None
    kw = ",".join(words[:2])
    try:
        r = requests.get(
            f"https://loremflickr.com/1080/1920/{kw}",
            params={"lock": seed % 997}, headers={"User-Agent": UA}, timeout=12,
        )
        if r.ok and _is_image(r.content):
            p = dest.with_suffix(".loremflickr.jpg")
            p.write_bytes(r.content)
            return str(p), "loremflickr"
    except Exception:
        pass
    return None


def download_image(url: str, timeout: int = 45) -> bytes | None:
    """사용자가 붙여넣은 상품 사진 URL에서 실제 이미지를 받아옵니다."""
    url = (url or "").strip()
    if not re.match(r"^https?://", url, re.I):
        return None
    try:
        data = _http_get(url, timeout=timeout)
        return data if _is_image(data) else None
    except Exception as e:  # noqa: BLE001
        log(f"  상품 이미지 다운로드 실패: {e}")
        return None


def download_media(url: str, timeout: int = 90) -> tuple[bytes, str] | None:
    """URL에서 바이트 + Content-Type 을 그대로 받아옵니다(사진·GIF·영상 판별은 뒤에서)."""
    url = (url or "").strip()
    if not re.match(r"^https?://", url, re.I):
        return None
    try:
        import requests

        r = requests.get(url, timeout=timeout, headers={"User-Agent": UA}, allow_redirects=True)
        r.raise_for_status()
        return r.content, r.headers.get("Content-Type", "")
    except Exception as e:  # noqa: BLE001
        log(f"  상품 미디어 다운로드 실패: {e}")
        return None


CLIP_EXTS = (".mp4", ".mov", ".webm", ".m4v", ".avi", ".mkv", ".gif", ".webp")


def sniff_media(data: bytes, content_type: str = "") -> str:
    """바이트 시그니처(+Content-Type)로 'image' / 'gif' / 'video' 를 판별합니다.
    판별이 어려우면 빈 문자열."""
    if not data or len(data) < 64:
        return ""
    ct = (content_type or "").lower().split(";")[0].strip()
    head = data[:32]
    if head[:4] == b"GIF8" or ct == "image/gif":
        return "gif"
    if head[4:8] == b"ftyp" or head[:4] == b"\x1aE\xdf\xa3" or ct.startswith("video/"):
        return "video"
    if head[:4] == b"RIFF" and head[8:12] == b"AVI ":
        return "video"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        # 애니메이션 WebP 는 ANIM 청크(또는 VP8X 애니메이션 플래그)를 가집니다 → 영상처럼 취급
        if b"ANIM" in data[:64] or (data[12:16] == b"VP8X" and len(data) > 20 and data[20] & 0x02):
            return "gif"
        return "image"
    if head[:4] == b"\x89PNG" or head[:2] == b"\xff\xd8" or head[:4] == b"RIFF" or head[:2] == b"BM":
        return "image"
    if ct.startswith("image/"):
        return "image"
    return ""


def probe_clip(path: Path) -> tuple[int, int] | None:
    """클립의 원본 가로·세로를 잽니다(ffprobe 없으면 첫 프레임 디코딩). 실패하면 None."""
    ffprobe = shutil.which("ffprobe")
    if ffprobe:
        try:
            out = subprocess.run(
                [ffprobe, "-v", "error", "-select_streams", "v:0",
                 "-show_entries", "stream=width,height", "-of", "csv=p=0:s=x", str(path)],
                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=60,
            )
            txt = out.stdout.decode("utf-8", "replace").strip().splitlines()
            if txt and "x" in txt[0]:
                w, h = [int(float(v)) for v in txt[0].split("x")[:2]]
                if w > 1 and h > 1:
                    return w, h
        except Exception:  # noqa: BLE001
            pass
    png = path.with_suffix(".probe.png")
    for extra in ([], ["-ss", "0.2"]):
        try:
            run([FFMPEG, "-y", *extra, "-i", str(path), "-frames:v", "1", str(png)])
            from PIL import Image

            with Image.open(png) as im:
                w, h = im.size
            png.unlink(missing_ok=True)
            if w > 1 and h > 1:
                return w, h
        except Exception:  # noqa: BLE001
            png.unlink(missing_ok=True)
    return None


def save_clip(data: bytes, dest: Path, url: str = "") -> str | None:
    """내려받은 GIF/영상 바이트를 파일로 저장하고 크기를 확인합니다."""
    m = re.search(r"\.([a-zA-Z0-9]{2,5})(?:$|[?#])", url or "")
    ext = f".{m.group(1).lower()}" if m and f".{m.group(1).lower()}" in CLIP_EXTS else ""
    if not ext:
        if data[:4] == b"GIF8":
            ext = ".gif"
        elif data[:4] == b"RIFF" and data[8:12] == b"WEBP":
            ext = ".webp"      # 움직이는 WebP(ANIM) 도 ffmpeg 로 반복 재생
        else:
            ext = ".mp4"
    p = dest.with_suffix(f".clip{ext}")
    try:
        p.write_bytes(data)
    except Exception as e:  # noqa: BLE001
        log(f"  클립 저장 실패: {e}")
        return None
    if p.suffix.lower() == ".webp":
        # 움직이는 WebP 는 ffmpeg 로 한 번 mp4 로 바꿔 두면 반복 재생이 빠르고 안정적입니다
        mp4 = p.with_suffix(".clip.mp4")
        try:
            run([FFMPEG, "-y", "-i", str(p), "-an", "-c:v", "libx264", "-preset", "veryfast",
                 "-pix_fmt", "yuv420p", "-crf", "20", str(mp4)], timeout=300)
            p.unlink(missing_ok=True)
            p = mp4
        except Exception as e:  # noqa: BLE001
            log(f"  WebP → MP4 변환 실패: {e}")
            mp4.unlink(missing_ok=True)
    if not probe_clip(p):
        log("  클립을 읽지 못했습니다(GIF/영상 아님) — 사진으로 다시 시도합니다.")
        p.unlink(missing_ok=True)
        return None
    return str(p)


def product_frame(data: bytes, dest: Path, fit: str = "blur") -> str | None:
    """상품 사진을 9:16 한 장으로 합성합니다.
    기본(fit=blur): 같은 사진을 어둡게 블러한 배경 + 가운데 선명한 상품(정방형도 안 잘림).
    fit=fill: 화면을 꽉 채우고 Ken Burns 로 움직입니다."""
    import io

    from PIL import Image, ImageDraw, ImageEnhance, ImageFilter

    try:
        im = Image.open(io.BytesIO(data)).convert("RGB")
    except Exception:
        return None
    w, h = im.size
    if min(w, h) < 200:
        return None

    def cover(src, tw, th):
        sc = max(tw / src.size[0], th / src.size[1])
        r = src.resize((int(src.size[0] * sc) + 1, int(src.size[1] * sc) + 1), Image.LANCZOS)
        x0 = (r.size[0] - tw) // 2
        y0 = (r.size[1] - th) // 2
        return r.crop((x0, y0, x0 + tw, y0 + th))

    out = None
    if fit == "fill":
        out = cover(im, W, H)
    else:
        bg = cover(im, W, H).filter(ImageFilter.GaussianBlur(44))
        bg = ImageEnhance.Brightness(bg).enhance(0.42)
        bg = ImageEnhance.Color(bg).enhance(0.85)
        canvas = bg.convert("RGBA")

        max_w, max_h = CARD_MAX_W, CARD_MAX_H
        sc = min(max_w / w, max_h / h)
        fw, fh = max(1, int(w * sc)), max(1, int(h * sc))
        top = CARD_BOTTOM - fh
        x = (W - fw) // 2

        # 부드러운 그림자
        radius = max(10, int(min(fw, fh) * 0.05))
        shadow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        ImageDraw.Draw(shadow).rounded_rectangle(
            [x - 16, top + 22, x + fw + 16, top + fh + 30], radius=radius + 18, fill=(0, 0, 0, 165)
        )
        canvas = Image.alpha_composite(canvas, shadow.filter(ImageFilter.GaussianBlur(30)))

        fg = im.resize((fw, fh), Image.LANCZOS).convert("RGBA")
        mask = Image.new("L", (fw, fh), 0)
        ImageDraw.Draw(mask).rounded_rectangle([0, 0, fw - 1, fh - 1], radius=radius, fill=255)
        fg.putalpha(mask)
        canvas.alpha_composite(fg, (x, top))
        out = canvas.convert("RGB")

    p = dest.with_suffix(".product.jpg")
    out.save(p, quality=94, subsampling=1)
    return str(p)


def product_card_layers(data: bytes, dest: Path) -> str | None:
    """정지 사진을 '카드 모션'용 레이어로 나눠 저장합니다(blur 카드 모드).

    - bg: 9:16 블러 배경 한 장 (카드 뒤에서 아주 천천히 움직임)
    - fg: 카드 크기의 2배 사본 → 카드 안에서 1.0~1.13배 줌/팬 (정지 사진도 살아 있게)
    - meta: 카드 위치·크기 JSON (render_cut 이 마스크·그림자와 함께 합성)
    """
    import io

    from PIL import Image, ImageEnhance, ImageFilter

    try:
        im = Image.open(io.BytesIO(data)).convert("RGB")
    except Exception:
        return None
    w, h = im.size
    if min(w, h) < 200:
        return None

    def cover(src, tw, th):
        sc = max(tw / src.size[0], th / src.size[1])
        r = src.resize((int(src.size[0] * sc) + 1, int(src.size[1] * sc) + 1), Image.LANCZOS)
        x0 = (r.size[0] - tw) // 2
        y0 = (r.size[1] - th) // 2
        return r.crop((x0, y0, x0 + tw, y0 + th))

    bg = cover(im, W, H).filter(ImageFilter.GaussianBlur(44))
    bg = ImageEnhance.Brightness(bg).enhance(0.42)
    bg = ImageEnhance.Color(bg).enhance(0.85)
    bg_path = dest.with_suffix(".cardbg.jpg")
    bg.save(bg_path, quality=90, subsampling=1)

    cw, ch, cx, cy = card_geometry(w, h)
    # 카드 안에서 1.13배까지 줌해도 화질이 남도록 2배 크기로 미리 맞춰 둡니다
    fg_path = dest.with_suffix(".cardfg.jpg")
    cover(im, cw * 2, ch * 2).save(fg_path, quality=95, subsampling=1)

    Path(str(bg_path) + ".card.json").write_text(
        json.dumps({"bg": str(bg_path), "fg": str(fg_path),
                    "w": cw, "h": ch, "x": cx, "y": cy}, ensure_ascii=False),
        encoding="utf-8",
    )
    return str(bg_path)


def load_card_layers(visual: str) -> dict | None:
    """product_card_layers 가 남긴 레이어 정보를 읽습니다."""
    try:
        meta = json.loads(Path(str(visual) + ".card.json").read_text(encoding="utf-8"))
        if Path(meta["bg"]).exists() and Path(meta["fg"]).exists():
            return meta
    except Exception:  # noqa: BLE001
        pass
    return None


def still_visual(data: bytes, dest: Path, image_fit: str) -> tuple[str, str] | None:
    """정지 사진 한 장 → (파일, 종류). blur 는 카드 레이어, fill 은 꽉 찬 배경."""
    if image_fit == "fill":
        path = product_frame(data, dest, "fill")
        return (path, "product-fill") if path else None
    path = product_card_layers(data, dest)
    return (path, "product-card") if path else None


def picsum_visual(dest: Path, seed: int) -> tuple[str, str] | None:
    """Picsum — 검색과 무관하지만 '진짜 사진'은 보장되는 마지막 사진 폴백."""
    try:
        data = _http_get(f"https://picsum.photos/seed/{seed}/1080/1920", timeout=25)
        if _is_image(data):
            p = dest.with_suffix(".picsum.jpg")
            p.write_bytes(data)
            return str(p), "picsum"
    except Exception:
        pass
    return None


def gradient_visual(query: str, dest: Path, seed: int, word: str = "") -> str:
    """마지막 안전장치: 고급스러운 다크 그라데이션 카드 (자막형 쇼츠 스타일)."""
    from PIL import Image, ImageDraw, ImageFilter

    rnd = random.Random(seed)
    palettes = [
        ((10, 14, 26), (28, 38, 72), (86, 120, 255)),
        ((16, 12, 24), (56, 24, 64), (255, 96, 148)),
        ((8, 18, 22), (18, 54, 58), (0, 210, 170)),
        ((22, 14, 10), (62, 36, 18), (255, 160, 64)),
    ]
    top, bottom, accent = palettes[seed % len(palettes)]
    img = Image.new("RGB", (W, H), top)
    d = ImageDraw.Draw(img)
    for y in range(H):
        t = y / H
        c = tuple(int(top[i] + (bottom[i] - top[i]) * t) for i in range(3))
        d.line([(0, y), (W, y)], fill=c)

    glow = Image.new("RGB", (W, H), (0, 0, 0))
    gd = ImageDraw.Draw(glow)
    cx, cy = rnd.randint(160, W - 160), rnd.randint(400, H - 700)
    rad = rnd.randint(320, 520)
    for i in range(16, 0, -1):
        rr = int(rad * i / 16)
        a = int(255 * (1 - i / 16) ** 1.6)
        gd.ellipse([cx - rr, cy - rr, cx + rr, cy + rr], fill=tuple(int(accent[j] * a / 255) for j in range(3)))
    glow = glow.filter(ImageFilter.GaussianBlur(90))
    img = Image.blend(img, Image.composite(glow, img, glow.convert("L")), 0.85)

    d = ImageDraw.Draw(img, "RGBA")
    for _ in range(3):
        x = rnd.randint(-200, W)
        y = rnd.randint(-100, H)
        s = rnd.randint(260, 620)
        d.ellipse([x, y, x + s, y + int(s * 0.9)], outline=(255, 255, 255, 26), width=2)

    # 대각선 빛줄기
    streak = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    sd = ImageDraw.Draw(streak)
    sd.polygon([(-200, H * 0.75), (W * 0.55, -100), (W * 0.78, -100), (-200, H * 0.95)],
               fill=(255, 255, 255, 12))
    img = Image.alpha_composite(img.convert("RGBA"), streak.filter(ImageFilter.GaussianBlur(40)))

    # 배경 워터마크 텍스처 (자막 첫 낱말을 크게, 아주 옅게)
    if word:
        wm_size = 300
        while wm_size > 90 and text_width(ImageDraw.Draw(img), word, load_font(wm_size)) > 940:
            wm_size -= 10
        wf = load_font(wm_size)
        layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        ImageDraw.Draw(layer).text(
            (W / 2, 780), word, font=wf, fill=(255, 255, 255, 20), anchor="mm"
        )
        img = Image.alpha_composite(img, layer)

    # 필름 그레인 (고급스러운 질감)
    try:
        import numpy as np

        arr = np.asarray(img.convert("RGB")).astype(np.int16)
        noise = np.random.default_rng(seed).normal(0, 5.0, (H, W, 1))
        arr = np.clip(arr + noise, 0, 255).astype(np.uint8)
        img = Image.fromarray(arr, "RGB").convert("RGBA")
    except Exception:  # noqa: BLE001
        pass

    p = dest.with_suffix(".png")
    img.convert("RGB").save(p)
    return str(p)


def fetch_visual(query: str, index: int, work: Path, pexels_key: str = "",
                 word: str = "", image_url: str = "",
                 image_fit: str = "blur") -> tuple[str, str]:
    """컷별 배경. (경로, 소스이름) — 503이 나도 사진이 들어가고, 절대 실패하지 않습니다."""
    query = (query or "").strip() or "calm cinematic korean city night"
    seed = int(hashlib.sha256(f"{query}-{index}".encode()).hexdigest()[:8], 16) % 2147483647
    dest = work / f"visual_{index:02d}"
    meta = work / f"visual_{index:02d}.src"

    # 같은 workdir로 다시 돌릴 때 재사용 (재시도·디버깅 빠르게)
    if meta.exists():
        try:
            line = meta.read_text(encoding="utf-8").strip().split("\t")
            p = Path(line[0])
            if p.exists() and p.stat().st_size > 20_000:
                return str(p), (line[1] if len(line) > 1 else "cache") + " (cache)"
        except Exception:
            pass

    def done(path: str, name: str) -> tuple[str, str]:
        log(f"  배경: {name}")
        try:
            meta.write_text(f"{path}\t{name}", encoding="utf-8")
        except Exception:
            pass
        return path, name

    # 사용자가 붙여넣은 실제 상품 사진/GIF/영상이 있으면 무조건 최우선
    if image_url:
        src_file = Path(image_url)
        if src_file.is_file():          # 로컬 파일 경로도 그대로 씁니다(서버 없이 렌더)
            try:
                data = src_file.read_bytes()
            except Exception:  # noqa: BLE001
                data = b""
            if data:
                mkind = sniff_media(data, "")
                if mkind in ("gif", "video"):
                    path = save_clip(data, dest, image_url)
                    if path:
                        return done(path, "clip-fill" if image_fit == "fill" else "clip-blur")
                got = still_visual(data, dest, image_fit)
                if got:
                    return done(*got)
        got_media = download_media(image_url)
        if got_media:
            data, ctype = got_media
            mkind = sniff_media(data, ctype)
            if mkind in ("gif", "video"):
                path = save_clip(data, dest, image_url)
                if path:
                    kind = "clip-fill" if image_fit == "fill" else "clip-blur"
                    return done(path, kind)
                got = still_visual(data, dest, image_fit)
                if got:
                    return done(*got)
            else:
                got = still_visual(data, dest, image_fit)
                if got:
                    return done(*got)
        else:
            # 예전처럼 사진만 시도하는 경로(작은 이미지·특이한 서버 대응)
            data = download_image(image_url)
            if data:
                got = still_visual(data, dest, image_fit)
                if got:
                    return done(*got)

    if pexels_key:
        got = pexels_visual(query, pexels_key, dest, seed)
        if got:
            return done(*got)

    for model in ("flux", "turbo"):
        got = pollinations_visual(query, dest, seed, model=model)
        if got:
            return done(*got)

    # 사진 품질이 검증된 스톡 제공처(StockSnap 등)부터 — 제목이 짧아 엉뚱한 사진이 적습니다
    got = openverse_visual(query, dest, seed, sources="stocksnap,nappy,rawpixel")
    if got:
        return done(*got)

    # 주제와 무관해도 '진짜 사진'은 보장되는 안전망
    got = picsum_visual(dest, seed)
    if got:
        return done(*got)

    # 주제에 맞는 실제 사진 (검색 정확도가 낮아 뒤쪽에 둡니다)
    got = commons_visual(query, dest, seed)
    if got:
        return done(*got)

    got = loremflickr_visual(query, dest, seed)
    if got:
        return done(*got)

    return done(gradient_visual(query, dest, seed, word), "gradient")


# ----------------------------------------------------------------------------
# 타이포그래피
# ----------------------------------------------------------------------------
def text_width(draw, text: str, font) -> float:
    return draw.textlength(text, font=font)


def wrap_text(draw, text: str, font, max_w: float) -> list[str]:
    lines: list[str] = []
    for para in str(text).split("\n"):
        words = para.split(" ")
        cur = ""
        for w in words:
            cand = f"{cur} {w}".strip()
            if not cur or text_width(draw, cand, font) <= max_w:
                cur = cand
            else:
                lines.append(cur)
                cur = w
        if cur:
            lines.append(cur)
    out: list[str] = []
    for ln in lines:
        while text_width(draw, ln, font) > max_w and len(ln) > 1:
            k = len(ln)
            while k > 1 and text_width(draw, ln[:k], font) > max_w:
                k -= 1
            out.append(ln[:k])
            ln = ln[k:]
        if ln:
            out.append(ln)
    return out


def balance_lines(draw, lines: list[str], font) -> list[str]:
    """마지막 줄에 단어 하나만 남는 어색한 줄바꿈을 고릅니다."""
    lines = list(lines)
    for _ in range(6):
        if len(lines) < 2:
            break
        a, b = lines[-2], lines[-1]
        wa, wb = text_width(draw, a, font), text_width(draw, b, font)
        if wb >= wa * 0.72 or " " not in a:
            break
        head, tail = a.rsplit(" ", 1)
        if not head:
            break
        new_b = f"{tail} {b}"
        if text_width(draw, new_b, font) > text_width(draw, a, font) * 1.05:
            break
        lines[-2], lines[-1] = head, new_b
    return lines


def fit_text(draw, text: str, max_w: float, max_lines: int, sizes: list[int]):
    for size in sizes:
        font = load_font(size)
        lines = balance_lines(draw, wrap_text(draw, text, font, max_w), font)
        if len(lines) <= max_lines:
            return font, lines
    font = load_font(sizes[-1])
    lines = balance_lines(draw, wrap_text(draw, text, font, max_w), font)[:max_lines]
    return font, lines


def rounded(draw, box, radius, fill=None, outline=None, width=1):
    draw.rounded_rectangle(box, radius=radius, fill=fill, outline=outline, width=width)


# ----------------------------------------------------------------------------
# 자막 강조 마크업 (**단어** → 노랑)
# ----------------------------------------------------------------------------
MARK_RE = re.compile(r"\*\*(.+?)\*\*", re.S)

# 숫자+단위 (18,700원 · 45종 · 5초 · 20만원대 · 3배 …)
NUM_UNIT = re.compile(
    r"\d[\d,]*(?:\.\d+)?\s*(?:만\s*)?(?:원대?|종|개|초|분|시간|년|개월|일|주|회|배|프로|%|"
    r"명|가지|대|권|병|봉|팩|잔|판|세트|살|층|kg|mg|g|ml|mL|L|cm|mm|km|m|도|번)"
    r"|(?<![\d.,])\d{1,3}(?:,\d{3})+(?:\.\d+)?"
)
IMPACT_WORDS = {
    "무료", "공짜", "반값", "최저", "최고", "특가", "세일", "할인", "인생", "실화",
    "대박", "반전", "비밀", "유일", "처음", "후회", "실패", "성공", "단점", "장점",
    "만원", "평생", "무한", "당일", "완벽", "충격", "진심", "꿀팁", "꿀템", "역대급",
}


def strip_marks(text: str) -> str:
    """TTS·길이 계산용: ** 마크업만 벗긴 순수 문장."""
    return re.sub(r"\*\*", "", (text or "")).strip()


def parse_tokens(text: str) -> list[tuple[str, list[bool]]]:
    """'**강조**' 마크업을 낱말 토큰(단어, 글자별 노랑여부)으로 바꿉니다.
    낱말 안에서 강조가 끝나도(예: **만팔천원대**인데) 띄어쓰기가 생기지 않습니다."""
    raw = re.sub(r"\s+", " ", (text or "")).strip()
    if raw.count("**") % 2:                        # 짝이 안 맞으면 마지막 별표만 지움
        raw = raw[::-1].replace("**", "", 1)[::-1]
    plain = ""
    styles: list[bool] = []
    pos = 0
    for m in MARK_RE.finditer(raw):
        seg = raw[pos:m.start()]
        plain += seg
        styles += [False] * len(seg)
        hi = m.group(1)
        plain += hi
        styles += [True] * len(hi)
        pos = m.end()
    tail = raw[pos:]
    plain += tail
    styles += [False] * len(tail)

    tokens: list[tuple[str, list[bool]]] = []
    i = 0
    while i < len(plain):
        if plain[i] == " ":
            i += 1
            continue
        j = i
        while j < len(plain) and plain[j] != " ":
            j += 1
        tokens.append((plain[i:j], styles[i:j]))
        i = j
    return tokens


def styled_plain(tokens: list[tuple[str, list[bool]]]) -> tuple[str, list[bool]]:
    """토큰들을 한 문장으로 다시 잇습니다(글자별 노랑 여부도 함께)."""
    plain = ""
    styles: list[bool] = []
    for k, (w, st) in enumerate(tokens):
        if k:
            plain += " "
            styles.append(False)
        plain += w
        styles += list(st)
    return plain, styles


def tokens_plain(tokens: list[tuple[str, list[bool]]]) -> str:
    return styled_plain(tokens)[0]


def auto_mark_spans(plain: str) -> list[tuple[int, int]]:
    """마크업이 없을 때 자동으로 노랗게 칠할 곳: 숫자+단위, 그리고 강한 후킹 단어."""
    spans: list[tuple[int, int, bool]] = [
        (m.start(), m.end(), True) for m in NUM_UNIT.finditer(plain)
    ]
    if not spans:
        for m in re.finditer(r"[가-힣A-Za-z0-9]{2,}", plain):
            base = m.group(0).rstrip("은는이가을를도에로써과와의")
            if base in IMPACT_WORDS or m.group(0) in IMPACT_WORDS:
                spans.append((m.start(), m.end(), False))
    out: list[tuple[int, int]] = []
    for s, e, is_num in spans[:2]:
        if not is_num:                      # 후킹 단어는 낱말 통째로
            while s > 0 and not plain[s - 1].isspace():
                s -= 1
            while e < len(plain) and not plain[e].isspace():
                e += 1
        while e > s and plain[e - 1] in ",.·、!?:;\"'":
            e -= 1
        if out and s < out[-1][1]:
            continue
        out.append((s, e))
    return out


def chunk_styled_text(chunk: list[tuple[str, list[bool]]]) -> tuple[str, list[bool]]:
    """자막 한 조각 → (화면에 그릴 문장, 글자별 노랑여부)."""
    plain, styles = styled_plain(chunk)
    if plain and not any(styles):
        spans = auto_mark_spans(plain)
        marked = sum(e - s for s, e in spans)
        if spans and marked <= max(2, int(len(plain) * 0.55)):
            for s, e in spans:
                for i in range(s, min(e, len(styles))):
                    styles[i] = True
    return plain, styles


def split_two_lines(draw, text: str, font, max_w: float) -> list[str] | None:
    """두 줄로 나눌 때 앞·뒤 줄 폭이 가장 비슷해지는 낱말 경계를 골라 줍니다."""
    words = text.split()
    if len(words) < 2:
        return None
    best: tuple[float, str, str] | None = None
    for k in range(1, len(words)):
        a, b = " ".join(words[:k]), " ".join(words[k:])
        wa, wb = text_width(draw, a, font), text_width(draw, b, font)
        if wa <= max_w and wb <= max_w:
            if best is None or abs(wa - wb) < best[0]:
                best = (abs(wa - wb), a, b)
    return [best[1], best[2]] if best else None


def title_paragraphs(title: str) -> tuple[list[str], bool]:
    """제목을 줄 단위로 나눕니다. payload 의 `\\n` 은 **의도한 줄바꿈**으로 그대로 살립니다.

    반환: (문단 목록, 명시적 줄바꿈이 있었는지)
    · "A\\nB"  → (["A", "B"], True)  — 따옴표 뒤에서 정확히 끊깁니다
    · "A B C" → (["A B C"], False) — 폭에 맞춰 자동 줄바꿈
    """
    raw = str(title or "").replace("\\r\\n", "\n").replace("\\N", "\n").replace("\\n", "\n")
    parts = [" ".join(p.split()) for p in raw.split("\n")]
    parts = [p for p in parts if p]
    if not parts:
        return [], False
    return parts, len(parts) > 1


def title_lines(probe, title: str, font, max_w: float, *, balance: bool = False) -> tuple[list[str], bool]:
    """제목을 폰트·폭에 맞춰 줄 목록으로. 명시적 `\\n` 이 있으면 그 자리에서 반드시 끊습니다."""
    paras, explicit = title_paragraphs(title)
    lines: list[str] = []
    for p in paras:
        wrapped = wrap_text(probe, p, font, max_w)
        lines += (balance_lines(probe, wrapped, font) if balance else wrapped)
    return lines, explicit


def draw_hook(img, title: str) -> None:
    """상단 훅 타이틀 — 하나의 노란 둥근 배지 안에 1~2줄 중앙 정렬 + 부드러운 그림자."""
    from PIL import Image, ImageDraw, ImageFilter

    paras, explicit = title_paragraphs(title)
    title = " ".join(paras)
    if not title:
        return

    probe = ImageDraw.Draw(Image.new("RGB", (8, 8)))
    inner_w = 860
    short = len(title) <= 14 and not explicit
    hook_bottom = CARD_BOTTOM - CARD_MAX_H - 16        # 카드와 붙지 않게
    font = None
    lines: list[str] = []
    for size in (66, 62, 58, 54, 50, 46, 42, 38):
        f = load_font(size)
        if explicit:
            # 제목에 직접 넣은 줄바꿈(`\\n`)은 그 자리에서 그대로 — 각 문단만 폭에 맞춰 감쌉니다
            cand = title_lines(probe, title, f, inner_w)[0]
            if len(cand) > 3:
                continue
        elif short:
            # 짧은 제목은 무조건 한 줄 — 글씨를 줄여서라도 통짜로
            if text_width(probe, title, f) > inner_w:
                continue
            cand = [title]
        else:
            # 긴 제목은 두 줄 — 좌우 폭이 비슷한 낱말 경계에서 끊습니다
            cand = split_two_lines(probe, title, f, inner_w) or wrap_text(probe, title, f, inner_w)
            if len(cand) > 2:
                continue
        if HOOK_Y + int(round(f.size * 1.30)) * len(cand) + max(20, int(f.size * 0.32)) * 2 + 6 <= hook_bottom:
            font, lines = f, cand
            break
    if font is None:                                     # 아주 긴 제목의 마지막 안전망
        font = load_font(36)
        lines = (title_lines(probe, title, font, inner_w)[0] or [title])[:3]

    line_h = int(round(font.size * 1.30))
    pad_x = max(38, int(font.size * 0.68))
    pad_y = max(20, int(font.size * 0.32))
    tw = max(text_width(probe, ln, font) for ln in lines)
    box_w = int(min(W - 56, tw + pad_x * 2))
    box_h = int(line_h * len(lines) + pad_y * 2)
    x0 = (W - box_w) / 2
    y0 = HOOK_Y
    radius = max(22, int(font.size * 0.46))

    # 배지 그림자 — 한 번만 부드럽게 깔아서 배지가 떠 보이게
    shadow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(shadow).rounded_rectangle(
        [x0 - 4, y0 + 12, x0 + box_w + 4, y0 + box_h + 18], radius=radius + 4, fill=(0, 0, 0, 130)
    )
    img.alpha_composite(shadow.filter(ImageFilter.GaussianBlur(16)))

    d = ImageDraw.Draw(img, "RGBA")
    rounded(d, [x0, y0, x0 + box_w, y0 + box_h], radius=radius, fill=(*AMBER, 250))
    # 형광펜 느낌의 위쪽 하이라이트 · 살짝 밝은 테두리
    rounded(d, [x0 + 12, y0 + 7, x0 + box_w - 12, y0 + 7 + max(8, int(font.size * 0.16))],
            radius=6, fill=(255, 240, 150, 150))
    rounded(d, [x0 + 1, y0 + 1, x0 + box_w - 1, y0 + box_h - 1], radius=radius - 1,
            outline=(255, 232, 120, 120), width=2)

    cy0 = y0 + box_h / 2 - (len(lines) - 1) * line_h / 2
    for i, line in enumerate(lines):
        d.text((W / 2, cy0 + i * line_h), line, font=font, fill=(16, 15, 14, 255), anchor="mm")


def draw_progress(img, index: int, total: int) -> None:
    from PIL import ImageDraw

    d = ImageDraw.Draw(img, "RGBA")
    margin = 34
    gap = 8
    usable = W - margin * 2 - gap * (total - 1)
    seg_w = usable / max(total, 1)
    y = 44
    h = 7
    for i in range(total):
        x0 = margin + i * (seg_w + gap)
        if i < index:
            rounded(d, [x0, y, x0 + seg_w, y + h], radius=4, fill=(*AMBER, 235))
        elif i == index:
            rounded(d, [x0, y, x0 + seg_w, y + h], radius=4, fill=(255, 255, 255, 70))
            rounded(d, [x0, y, x0 + seg_w * 0.45, y + h], radius=4, fill=(*AMBER, 235))
        else:
            rounded(d, [x0, y, x0 + seg_w, y + h], radius=4, fill=(255, 255, 255, 70))


def _grad_layer(fn, color=(4, 6, 12)) -> "Image.Image":
    """행마다 알파가 다른 그라데이션 레이어(이음매 없이 부드럽게)."""
    from PIL import Image, ImageDraw

    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    for y in range(H):
        a = int(fn(y))
        if a > 0:
            d.line([(0, y), (W, y)], fill=(*color, min(a, 255)))
    return layer


def make_ui_overlay(title: str, index: int, total: int, dest: Path) -> Path:
    """컷마다 고정으로 깔리는 UI(스크림·비네트·진행바·훅 타이틀)."""
    from PIL import Image

    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))

    # 전체를 아주 살짝 눌러 주는 베일 — 사진이 하얗게 날아와도 자막이 읽히게
    img = Image.alpha_composite(img, Image.new("RGBA", (W, H), (6, 8, 14, 24)))

    # 상단 스크림 (타이틀 뒤)
    top_h = 660
    img = Image.alpha_composite(img, _grad_layer(
        lambda y: 210 * (1 - y / top_h) ** 1.5 if y < top_h else 0
    ))

    # 하단 스크림 (자막 뒤 · 맨 아래는 완전히 덮어 이미지 워터마크까지 가림)
    bot_start = 980

    def bot_alpha(y: int) -> float:
        if y < bot_start:
            return 0
        t = (y - bot_start) / (H - bot_start)
        a = (45 + 210 * (t ** 1.2)) * min(1.0, (y - bot_start) / 90)
        if y > H - 110:
            a += (255 - a) * ((y - (H - 110)) / 110)
        return min(a, 255)

    img = Image.alpha_composite(img, _grad_layer(bot_alpha, (3, 4, 9)))

    # 비네트 — 가운데는 살리고 가장자리만 부드럽게 어둡게
    from PIL import Image as _I

    vign = _I.radial_gradient("L").resize((W, H), _I.BICUBIC)
    alpha = vign.point(lambda v: int(118 * max(0.0, (v / 255 - 0.35) / 0.65) ** 1.4))
    layer = _I.new("RGBA", (W, H), (4, 6, 12, 0))
    layer.putalpha(alpha)
    img = _I.alpha_composite(img, layer)

    draw_progress(img, index, total)
    draw_hook(img, title)

    img.save(dest)
    return dest


def pick_sub_font(chunks):
    """한 컷 안의 모든 자막 조각이 2줄 안에 들어가는 가장 큰 글씨."""
    from PIL import Image, ImageDraw

    probe = ImageDraw.Draw(Image.new("RGB", (8, 8)))
    plains = [c if isinstance(c, str) else tokens_plain(c) for c in chunks]
    for size in SUB_SIZES:
        font = load_font(size)
        if all(len(wrap_text(probe, strip_marks(c), font, SUB_MAX_W)) <= 2 for c in plains):
            return font
    return load_font(SUB_SIZES[-1])


def wrap_lines_with_offsets(draw, text: str, font, max_w: float) -> list[tuple[str, int]]:
    """줄바꿈 결과와 함께, 그 줄이 원본 문장에서 시작하는 글자 위치를 돌려줍니다."""
    lines = balance_lines(draw, wrap_text(draw, text, font, max_w), font)
    out: list[tuple[str, int]] = []
    pos = 0
    for ln in lines:
        idx = text.find(ln, pos)
        if idx < 0:
            idx = pos
        out.append((ln, idx))
        pos = idx + len(ln)
    return out


def _line_runs(line: str, styles: list[bool], start: int) -> list[tuple[str, bool]]:
    """한 줄을 (글자들, 노랑여부) 덩어리로 나눕니다."""
    runs: list[tuple[str, bool]] = []
    i = 0
    while i < len(line):
        yellow = styles[start + i] if start + i < len(styles) else False
        j = i + 1
        while j < len(line) and (styles[start + j] if start + j < len(styles) else False) == yellow:
            j += 1
        runs.append((line[i:j], yellow))
        i = j
    return runs


def draw_rich_line(d, cx: float, cy: float, line: str, styles: list[bool], start: int,
                   font, stroke: int, base_color: tuple[int, int, int] | None = None) -> None:
    """가운데 정렬 · 단어별 색(기본/노랑) · 두꺼운 검정 외곽선.
    외곽선을 먼저 통째로 그려 색이 바뀌는 자리에서도 테두리가 끊기지 않게 합니다.
    base_color 를 주면 기본 글씨색을 바꿉니다(화자별 자막 색 — 엄마 분홍·아이 하늘색)."""
    runs = _line_runs(line, styles, start)
    widths = [text_width(d, txt, font) for txt, _ in runs]
    x = cx - sum(widths) / 2
    xx = x
    for (txt, _y), wd in zip(runs, widths):
        d.text((xx, cy), txt, font=font, fill=(0, 0, 0, 255), anchor="lm",
               stroke_width=stroke, stroke_fill=(0, 0, 0, 255))
        xx += wd
    base = (*base_color, 255) if base_color else (*SUB_WHITE, 255)
    xx = x
    for (txt, yellow), wd in zip(runs, widths):
        fill = (*SUB_YELLOW, 255) if yellow else base
        d.text((xx, cy), txt, font=font, fill=fill, anchor="lm")
        xx += wd


def make_subtitle_strip(chunk, font, dest: Path, base_color: tuple[int, int, int] | None = None) -> Path:
    """하단 자막 한 조각 — 굵은 흰 글씨 + 노란 강조 + 검정 외곽선 + 다크 필 + 그림자.
    base_color 를 주면 흰 글씨 대신 그 색으로 그립니다(화자별 자막 색)."""
    from PIL import Image, ImageDraw, ImageFilter

    if isinstance(chunk, str):
        chunk = parse_tokens(chunk)
    plain, styles = chunk_styled_text(chunk)
    if not plain:
        return dest

    img = Image.new("RGBA", (W, STRIP_H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img, "RGBA")
    lines = wrap_lines_with_offsets(d, plain, font, SUB_MAX_W)
    if not lines:
        return dest

    line_h = int(font.size * 1.22)
    block_h = line_h * len(lines)
    y_top = STRIP_H - 10 - block_h
    maxw = max(text_width(d, ln, font) for ln, _ in lines)
    pad_x, pad_y = 38, 18
    box = [(W - maxw) / 2 - pad_x, y_top - pad_y, (W + maxw) / 2 + pad_x, y_top + block_h + pad_y]

    # 필 뒤 그림자
    shadow = Image.new("RGBA", (W, STRIP_H), (0, 0, 0, 0))
    rounded(ImageDraw.Draw(shadow), [box[0] + 2, box[1] + 10, box[2] + 2, box[3] + 10],
            radius=34, fill=(0, 0, 0, 165))
    img = Image.alpha_composite(img, shadow.filter(ImageFilter.GaussianBlur(16)))

    d = ImageDraw.Draw(img, "RGBA")
    rounded(d, box, radius=34, fill=(8, 9, 13, 158))

    stroke = max(6, font.size // 9)
    for i, (line, start) in enumerate(lines):
        cy = y_top + line_h * i + line_h / 2
        # 부드러운 그림자 한 겹
        d.text((W / 2 + 2, cy + 7), line, font=font, fill=(0, 0, 0, 140), anchor="mm", align="center")
        draw_rich_line(d, W / 2, cy, line, styles, start, font, stroke, base_color=base_color)

    img.save(dest)
    return dest


# ----------------------------------------------------------------------------
# 자막 호흡 분할 · 타이밍
#   · 쉼표·마침표·물음표·느낌표·말줄임표 같은 문장부호를 최우선 분할 지점으로 삼고
#   · 한 덩어리는 12~14자 내외, 한국어 어절(단어) 중간은 절대 자르지 않습니다.
#   · 따옴표("…" '…' “…” 등) 안은 자르지 않습니다 — 인용 대사는 한 장면으로 읽혀야 합니다.
#   · 조사(은·는·이·가…)나 어미로 시작하는 자막은 앞 조각에 붙입니다.
# ----------------------------------------------------------------------------
CHUNK_MAX_LEN = 14          # 자막 한 덩어리 목표 길이(글자)
CHUNK_MIN_LEN = 4           # 이보다 짧은 조각은 앞 조각과 합칩니다
CHUNK_MERGE_SLACK = 2       # 합칠 때 허용하는 초과 길이(+2자)
CLAUSE_END = re.compile(r"[,.;?!…~:、。？！\u2026\u00b7]$")   # 절을 끝내는 문장부호

# 짝이 맞는 따옴표 — 안쪽에서는 자막을 자르지 않습니다
QUOTE_PAIRS = {"'": "'", '"': '"', "“": "”", "‘": "’", "「": "」", "『": "』", "《": "》"}

# 자막 첫 낱말이 이것과 똑같으면 조사·어미가 줄머리에 홀로 선 것 — 앞 조각에 붙입니다
PARTICLE_TOKENS = {
    "은", "는", "이", "가", "을", "를", "에", "의", "도", "만", "과", "와", "로", "으로",
    "서", "께", "께서", "부터", "까지", "처럼", "보다", "밖에", "조차", "마저", "나", "랑",
    "이랑", "야", "죠", "요", "고", "며", "면", "니", "냐", "래", "게", "지", "다가",
    "이네", "이야", "이에요", "예요", "입니다", "합니다", "했다", "한다", "해서", "하면",
    "해도", "했는데", "는데", "지만", "니까", "거든", "잖아", "더라", "습니다", "라고",
}


def quote_flags(plain: str) -> list[bool]:
    """글자별 '따옴표 안' 여부. 여는·닫는 따옴표 글자 자체도 안쪽으로 봅니다."""
    flags = [False] * len(plain)
    closer = ""
    for i, ch in enumerate(plain):
        if not closer and ch in QUOTE_PAIRS:
            closer = QUOTE_PAIRS[ch]
            flags[i] = True
            continue
        if closer:
            flags[i] = True
            if ch == closer:
                closer = ""
    return flags


def _token_start_offsets(tokens: list[tuple[str, list[bool]]]) -> list[int]:
    offs: list[int] = []
    acc = 0
    for i, (w, _st) in enumerate(tokens):
        if i:
            acc += 1
        offs.append(acc)
        acc += len(w)
    return offs


def protected_boundaries(tokens: list[tuple[str, list[bool]]]) -> set[int]:
    """이 낱말 앞에서 자르면 안 되는 위치(따옴표 안) 모음."""
    if not tokens:
        return set()
    flags = quote_flags(tokens_plain(tokens))
    offs = _token_start_offsets(tokens)
    return {i for i in range(1, len(tokens)) if offs[i] < len(flags) and flags[offs[i]]}


def split_tokens_into(tokens: list[tuple[str, list[bool]]], n: int) -> list[list[tuple[str, list[bool]]]]:
    """토큰을 낱말 경계를 지키며 최대한 고르게 n덩어리로 나눕니다.
    (낱말 수가 n보다 적으면 있는 만큼만 — 빈 조각은 만들지 않습니다.)"""
    if not tokens:
        return []
    n = max(1, min(int(n), len(tokens)))
    if n == 1:
        return [tokens]
    ends: list[int] = []              # 각 낱말이 끝나는 글자 위치(공백 포함)
    acc = 0
    for i, (w, _st) in enumerate(tokens):
        if i:
            acc += 1
        acc += len(w)
        ends.append(acc)
    total = ends[-1]
    parts: list[list[tuple[str, list[bool]]]] = []
    start = 0
    for j in range(1, n):
        target = total * j / n
        best, best_d = start + 1, None
        for i in range(start, len(tokens) - 1):
            d = abs(ends[i] - target)
            if best_d is None or d < best_d:
                best, best_d = i + 1, d
        parts.append(tokens[start:best])
        start = best
    parts.append(tokens[start:])
    return [p for p in parts if p]


def _split_balanced(tokens: list[tuple[str, list[bool]]], max_len: int) -> list[list[tuple[str, list[bool]]]]:
    """한 절이 max_len보다 길 때, 어절 경계에서 고르게 나눕니다.
    단어는 절대 쪼개지 않고, 따옴표 안은 아예 자르지 않습니다(그만큼 길어도 한 장면)."""
    total = len(tokens_plain(tokens))
    blocked = protected_boundaries(tokens)
    allowed = [i for i in range(1, len(tokens)) if i not in blocked]
    if not allowed:
        return [tokens]
    # 길이 제한을 조금씩 풀어 가며 허용된 지점에서 고르게 나눕니다
    for slack in (0, 2, 4, 6):
        kk = max(2, math.ceil(total / (max_len + slack)))
        while kk <= len(allowed) + 1:
            parts = split_tokens_into_allowed(tokens, kk, allowed)
            if parts and all(len(tokens_plain(p)) <= max_len + slack for p in parts):
                return parts
            kk += 1
    return [tokens]


def split_tokens_into_allowed(tokens, n: int, allowed: list[int]):
    """허용된 경계만 써서 n덩어리로 고르게 나눕니다. 불가능하면 None."""
    if n <= 1:
        return [tokens]
    if len(allowed) < n - 1:
        return None
    ends = _token_end_offsets(tokens)
    total = ends[-1] if ends else 0
    picks: list[int] = []
    lo = 0
    for j in range(1, n):
        cand = [i for i in allowed if i > lo and i not in picks]
        if not cand or len(cand) < n - j:
            return None
        best = min(cand, key=lambda i: abs(ends[i - 1] - total * j / n))
        picks.append(best)
        lo = best
    if len(set(picks)) != n - 1:
        return None
    return _apply_cuts(tokens, sorted(picks))


def _token_end_offsets(tokens) -> list[int]:
    ends: list[int] = []
    acc = 0
    for i, (w, _st) in enumerate(tokens):
        if i:
            acc += 1
        acc += len(w)
        ends.append(acc)
    return ends


def _apply_cuts(tokens, cuts: list[int]) -> list[list[tuple[str, list[bool]]]]:
    parts: list[list[tuple[str, list[bool]]]] = []
    start = 0
    for c in sorted(cuts):
        parts.append(tokens[start:c])
        start = c
    parts.append(tokens[start:])
    return [p for p in parts if p]


def _starts_with_particle(chunk: list[tuple[str, list[bool]]]) -> bool:
    if not chunk:
        return False
    return chunk[0][0].strip() in PARTICLE_TOKENS


def _merge_particle_starts(merged: list[list[tuple[str, list[bool]]]],
                           max_len: int) -> list[list[tuple[str, list[bool]]]]:
    """조사·어미로 시작하는 조각은 앞 조각에 붙입니다(2~6자 초과는 감수)."""
    out: list[list[tuple[str, list[bool]]]] = []
    for part in merged:
        if out and _starts_with_particle(part):
            joined = out[-1] + part
            if len(tokens_plain(joined)) <= max_len + 6:
                out[-1] = joined
                continue
        out.append(part)
    return out


def split_chunks_tokens(tokens: list[tuple[str, list[bool]]],
                        max_len: int = CHUNK_MAX_LEN) -> list[list[tuple[str, list[bool]]]]:
    """토큰 목록을 화면 호흡 단위로 나눕니다.

    ① 쉼표·마침표·물음표·느낌표·말줄임표 등 문장부호에서 먼저 끊습니다.
    ② 문장부호 없이 max_len보다 긴 절만 어절 경계에서 고르게 나눕니다.
    ③ 너무 짧은 조각(4자 미만)은 앞 조각과 합쳐 자막이 깜빡이지 않게 합니다.
    """
    if not tokens:
        return []
    if len(tokens_plain(tokens)) <= max_len:
        return [tokens]

    blocked = protected_boundaries(tokens)

    # ① 문장부호 단위로 절을 나눕니다(부호는 앞 절에 남김 · 따옴표 안 부호는 무시)
    clauses: list[list[tuple[str, list[bool]]]] = []
    cur: list[tuple[str, list[bool]]] = []
    for i, tok in enumerate(tokens):
        cur.append(tok)
        if CLAUSE_END.search(tok[0]) and (i + 1) not in blocked and i + 1 < len(tokens):
            clauses.append(cur)
            cur = []
    if cur:
        clauses.append(cur)

    # ② 긴 절은 어절 경계에서 균등 분할
    pieces: list[list[tuple[str, list[bool]]]] = []
    for cl in clauses:
        if len(tokens_plain(cl)) <= max_len:
            pieces.append(cl)
        else:
            pieces.extend(_split_balanced(cl, max_len))

    # ③ 짧은 조각은 앞 조각과 합칩니다(앞 조각이 문장부호로 끝나지 않았고, 합쳐도 너무 길지 않을 때)
    merged: list[list[tuple[str, list[bool]]]] = []
    for part in pieces:
        if merged:
            prev = merged[-1]
            plen = len(tokens_plain(part))
            prev_len = len(tokens_plain(prev))
            prev_closed = bool(CLAUSE_END.search(prev[-1][0]))
            if (plen < CHUNK_MIN_LEN and not prev_closed
                    and prev_len + plen + 1 <= max_len + CHUNK_MERGE_SLACK):
                merged[-1] = prev + part
                continue
        merged.append(part)

    # 마지막 조각이 너무 짧으면 앞 조각에 붙입니다
    if len(merged) >= 2 and len(tokens_plain(merged[-1])) < CHUNK_MIN_LEN:
        tail_len = len(tokens_plain(merged[-1]))
        head_len = len(tokens_plain(merged[-2]))
        if head_len + tail_len + 1 <= max_len + CHUNK_MERGE_SLACK and not CLAUSE_END.search(merged[-2][-1][0]):
            merged[-2] = merged[-2] + merged[-1]
            merged.pop()

    # 앞이 너무 짧은 조각("와!!" 같은 감탄)은 뒤 조각과 한 번만 합칩니다
    merged2: list[list[tuple[str, list[bool]]]] = []
    skip = False
    for i, part in enumerate(merged):
        if skip:
            skip = False
            continue
        plen = len(tokens_plain(part))
        if plen < CHUNK_MIN_LEN and i + 1 < len(merged):
            nxt = merged[i + 1]
            nlen = len(tokens_plain(nxt))
            if plen + nlen + 1 <= max_len + CHUNK_MERGE_SLACK:
                merged2.append(part + nxt)
                skip = True
                continue
        merged2.append(part)

    # ④ 조사·어미로 시작하는 조각은 앞 조각에 붙입니다
    return [p for p in _merge_particle_starts(merged2, max_len) if p]


def split_chunks(text: str, max_len: int = CHUNK_MAX_LEN) -> list[str]:
    """나레이션을 화면에 띄울 호흡 단위(12~14자)로 나눈 문자열 목록."""
    return [tokens_plain(c) for c in split_chunks_tokens(parse_tokens(text), max_len=max_len)]


def _norm_stream(text: str) -> str:
    """비교용 글자 스트림 — 한글·영숫자만 남기고 소문자로."""
    return re.sub(r"[^가-힣A-Za-z0-9]", "", strip_marks(text or "")).lower()


def narration_char_times(nar_text: str, bounds: list[dict], voice_dur: float) -> list[float]:
    """나레이션 글자마다 '말해지는 시각'을 만듭니다.

    edge-tts WordBoundary(낱말별 실제 시각)를 쭉 이어 붙이고,
    경계가 빠진 구간(숫자·기호 차이, 일부 낱말 누락)은 글자 수 비율로 보간합니다.
    """
    stream = _norm_stream(nar_text)
    n = len(stream)
    if n == 0:
        return []
    times: list[float | None] = [None] * n
    pos = 0
    for b in bounds or []:
        bn = _norm_stream(str(b.get("text") or ""))
        if not bn:
            continue
        j = stream.find(bn, pos)
        if j < 0:
            j = stream.find(bn[:max(1, len(bn) // 2)], pos)
        if j < 0:
            continue
        st = max(0.0, float(b.get("offset") or 0.0))
        dur = float(b.get("duration") or 0.0)
        if dur <= 0:
            dur = max(0.10, 0.070 * len(bn))
        for k in range(min(len(bn), n - j)):
            times[j + k] = st + dur * k / max(len(bn), 1)
        pos = j + len(bn)

    known = [i for i, t in enumerate(times) if t is not None]
    if not known:
        return [voice_dur * i / n for i in range(n)]

    first = known[0]
    for i in range(first):
        times[i] = max(0.0, float(times[first]) - 0.045 * (first - i))
    for a, b in zip(known, known[1:]):
        if b - a <= 1:
            continue
        t0 = float(times[a]) + 0.045
        t1 = float(times[b])
        if t1 <= t0:
            t1 = t0 + 0.05
        for k in range(a + 1, b):
            times[k] = t0 + (t1 - t0) * (k - a) / (b - a)
    last = known[-1]
    step = max(0.045, (voice_dur - float(times[last])) / max(n - last, 1))
    for i in range(last + 1, n):
        times[i] = float(times[last]) + step * (i - last)

    out = [min(max(float(t), 0.0), max(voice_dur - 0.02, 0.0)) for t in times if t is not None]
    for i in range(1, n):
        if out[i] < out[i - 1]:
            out[i] = out[i - 1]
    return out


def subtitle_times(parts: list[str], nar_text: str, bounds: list[dict],
                   voice_dur: float, dur: float, *, min_show: float = 0.42,
                   lead: float = 0.0) -> list[tuple[float, float]]:
    """화면 자막 덩어리별 (시작, 끝) 시각.

    · 자막 글자를 나레이션 글자에 대어(SequenceMatcher) 실제 말해지는 시각을 찾고
    · 못 찾은 조각은 이웃 조각 시각 사이를 비율로 메우고
    · 자막은 다음 자막이 뜰 때까지 유지(빈틈 0초)
    · 마지막 자막은 컷 끝(엔딩 여운)까지 유지 — 끝 시간을 cut_duration으로 연장
    · lead > 0 이면 컷 앞 무음(반전 컷 정적) 동안은 비워 두고 그 뒤에 첫 자막을 띄웁니다
    """
    parts = [p for p in (parts or []) if p and p.strip()]
    if not parts:
        return []
    n = len(parts)
    lead = max(0.0, float(lead or 0.0))
    if n == 1:
        return [(round(min(lead, dur), 3), round(dur, 3))]

    nar = _norm_stream(nar_text)
    char_t = narration_char_times(nar_text, bounds, voice_dur)

    disp = ""
    owner: list[int] = []
    for k, p in enumerate(parts):
        s = _norm_stream(p)
        disp += s
        owner += [k] * len(s)

    raw: list[float | None] = [None] * n
    if disp and nar:
        import difflib

        sm = difflib.SequenceMatcher(None, disp, nar, autojunk=False)
        for a, b, size in sm.get_matching_blocks():
            for k in range(size):
                ni = b + k
                if ni >= len(char_t):
                    continue
                oi = owner[a + k]
                t = char_t[ni]
                if raw[oi] is None or t < raw[oi]:
                    raw[oi] = t

    known = [k for k in range(n) if raw[k] is not None]
    starts: list[float] = [0.0] * n
    if not known:
        starts = [voice_dur * k / n for k in range(n)]
    else:
        for k in range(n):
            if raw[k] is not None:
                starts[k] = float(raw[k])
        first = known[0]
        for k in range(first):
            starts[k] = max(0.0, starts[first] * (k / first))
        for a, b in zip(known, known[1:]):
            if b - a <= 1:
                continue
            t0, t1 = starts[a], starts[b]
            for k in range(a + 1, b):
                starts[k] = t0 + (t1 - t0) * (k - a) / (b - a)
        lastk = known[-1]
        if lastk < n - 1:
            step = max(0.45, (voice_dur - starts[lastk]) / (n - lastk))
            for k in range(lastk + 1, n):
                starts[k] = starts[lastk] + step * (k - lastk)

    cap = max(dur - 0.05 * 1, 0.1)
    starts = [min(max(0.0, s), cap) for s in starts]
    starts[0] = 0.0
    for k in range(1, n):
        if starts[k] < starts[k - 1]:
            starts[k] = starts[k - 1]

    # 너무 빨리 스쳐 가는 자막은 앞 자막에서 시간을 조금 떼어 와 최소 표시 시간을 지킵니다
    for k in range(n - 1, 0, -1):
        if starts[k] - starts[k - 1] < min_show:
            starts[k - 1] = max(0.0, starts[k] - min_show)
    starts[0] = 0.0
    for k in range(1, n):
        if starts[k] < starts[k - 1]:
            starts[k] = starts[k - 1]

    # 반전 컷 정적(lead) — 그 전에는 화면을 비워 두고 첫 자막은 말소리와 함께
    if lead > 0:
        starts = [max(s, min(lead, cap)) for s in starts]
        starts[0] = min(lead, cap)
        for k in range(1, n):
            if starts[k] < starts[k - 1]:
                starts[k] = starts[k - 1]

    out: list[tuple[float, float]] = []
    for k in range(n):
        s = round(starts[k], 3)
        e = round(starts[k + 1], 3) if k + 1 < n else round(dur, 3)
        if e <= s:
            e = round(min(s + 0.05, dur), 3)
        out.append((s, e))
    out[-1] = (out[-1][0], round(dur, 3))       # 마지막 자막은 여운 끝까지
    return out


# ----------------------------------------------------------------------------
# 커뮤니티 썰 스킨 (template="community")
#   하늘색 게시판 헤더 + 굵은 검정 제목 + 메타바 · 흰 배경 · 둥근 이미지 프레임
# ----------------------------------------------------------------------------
CM_HEADER_H = 168
CM_HEADER_BG = (189, 226, 248)
CM_INK = (18, 18, 18)
CM_MUTED = (104, 110, 120)
CM_LINE = (228, 230, 234)
CM_MARK = (255, 232, 92)          # 형광펜 노랑
CM_FRAME_W, CM_FRAME_H = 960, 620
CM_FRAME_X = (W - CM_FRAME_W) // 2
CM_FRAME_Y = 1172
CM_FRAME_RADIUS = 38
CM_BODY_W = 900
CM_BODY_SIZES = (94, 88, 82, 76, 70, 64)
CM_TITLE_SIZES = (88, 82, 76, 70, 64)
CM_TITLE_W = 920
CM_TITLE_TOP = 214
CM_TITLE_BOTTOM = 566
CM_DEFAULT_BOARD = "썰랄라"
CM_CHUNK_LEN = 26
CM_VIEWS_X = 556         # 메타바 오른쪽: 조회
CM_LIKES_X = 850         # 메타바 오른쪽: 추천


def community_info(payload: dict) -> dict:
    """payload에서 게시판명·시간·댓글·조회·추천을 뽑습니다. 없으면 제목 기준으로 자연스럽게 만듭니다."""
    seed = int(hashlib.sha256(str(payload.get("title") or "").encode("utf-8")).hexdigest()[:6], 16)
    board = re.sub(r"\s+", " ", str(payload.get("board_name") or "").strip()) or CM_DEFAULT_BOARD
    t = str(payload.get("time") or "").strip()
    if not re.fullmatch(r"\d{1,2}:\d{2}", t):
        t = f"{(seed % 15) + 8:02d}:{(seed // 7) % 60:02d}"
    try:
        comments = int(payload.get("comments"))
    except Exception:  # noqa: BLE001
        comments = 0
    if comments <= 0:
        comments = 17 + (seed // 13) % 480
    try:
        views = int(str(payload.get("views") or 0).replace(",", ""))
    except Exception:  # noqa: BLE001
        views = 0
    if views <= 0:
        views = 1200 + seed % 7300
    try:
        likes = int(str(payload.get("likes") or 0).replace(",", ""))
    except Exception:  # noqa: BLE001
        likes = 0
    if likes <= 0:
        likes = max(3, int(views / (38 + (seed // 31) % 42)))
    return {
        "board": board[:16],
        "time": t,
        "comments": comments,
        "views": views,
        "likes": likes,
        "kicker": re.sub(r"\s+", " ", str(payload.get("kicker") or "").strip())[:40],
    }


def _cm_icon_search(d, cx: float, cy: float, r: float = 26, color=CM_INK, width: int = 7) -> None:
    d.ellipse([cx - r, cy - r, cx + r, cy + r], outline=color, width=width)
    x0, y0 = cx + r * 0.70, cy + r * 0.70
    d.line([x0, y0, x0 + r * 0.80, y0 + r * 0.80], fill=color, width=width)


def _cm_icon_menu(d, cx: float, cy: float, half: float = 28, color=CM_INK, width: int = 7) -> None:
    for k in (-1, 0, 1):
        y = cy + k * (half * 0.62)
        d.rounded_rectangle([cx - half, y - width / 2, cx + half, y + width / 2],
                            radius=width / 2, fill=color)


def _cm_icon_clock(d, cx: float, cy: float, r: float = 15, color=CM_MUTED, width: int = 4) -> None:
    d.ellipse([cx - r, cy - r, cx + r, cy + r], outline=color, width=width)
    d.line([cx, cy, cx, cy - r * 0.58], fill=color, width=width)
    d.line([cx, cy, cx + r * 0.44, cy + r * 0.16], fill=color, width=width)


def _cm_icon_comment(d, cx: float, cy: float, w: float = 36, h: float = 28,
                     color=CM_MUTED, width: int = 4) -> None:
    d.rounded_rectangle([cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2 - 5],
                        radius=9, outline=color, width=width)
    d.polygon([(cx - w * 0.20, cy + h / 2 - 7), (cx + w * 0.04, cy + h / 2 - 7),
               (cx - w * 0.14, cy + h / 2 + 7)], fill=color)


def community_layout(title: str, info: dict) -> dict:
    """제목 줄 수에 맞춰 제목·메타바·구분선·본문 영역의 위치를 한 번에 정합니다."""
    from PIL import Image, ImageDraw

    probe = ImageDraw.Draw(Image.new("RGB", (8, 8)))
    clean = " ".join(title_paragraphs(title)[0]) or " ".join(str(title or "").split())
    top = CM_TITLE_TOP + (58 if info.get("kicker") else 0)
    title_font, lines = None, []
    for size in CM_TITLE_SIZES:
        f = load_font(size)
        # `\\n` 이 있으면 그 자리에서 끊고, 각 문단만 폭에 맞춰 감쌉니다
        cand = title_lines(probe, title, f, CM_TITLE_W, balance=True)[0]
        if len(cand) <= 3 and top + int(size * 1.26) * len(cand) <= CM_TITLE_BOTTOM:
            title_font, lines = f, cand
            break
    if not lines:
        title_font = load_font(CM_TITLE_SIZES[-1])
        lines = (title_lines(probe, title, title_font, CM_TITLE_W, balance=True)[0]
                 or [clean])[:3]
    line_h = int(title_font.size * 1.26)
    title_h = line_h * len(lines)
    slack = max(0, CM_TITLE_BOTTOM - top - title_h)
    title_top = top + int(slack * 0.35)          # 남는 공간은 위쪽에 조금 더 둡니다
    title_bottom = title_top + title_h
    meta1 = title_bottom + 86
    meta2 = meta1 + 66
    divider = meta2 + 46
    body_y = divider + 34
    body_h = max(CM_FRAME_Y - 40 - body_y, 280)
    return {
        "font": title_font, "lines": lines, "line_h": line_h, "title_top": title_top,
        "meta1": meta1, "meta2": meta2, "divider": divider,
        "body_y": body_y, "body_h": body_h,
    }


def make_community_overlay(info: dict, layout: dict, index: int, total: int, dest: Path,
                           *, static_counts: bool = True) -> Path:
    """커뮤니티 스킨 배경 한 장 — 흰 바탕 + 하늘색 게시판 헤더 + 제목 + 메타바 + 구분선.

    static_counts=False 이면 조회·추천 숫자는 그리지 않습니다(drawtext로 올라가는 숫자를 얹을 때).
    """
    from PIL import Image, ImageDraw

    img = Image.new("RGB", (W, H), (255, 255, 255))
    d = ImageDraw.Draw(img)

    # 1) 상단 하늘색 헤더 바 (게시판명 가운데 · 돋보기·메뉴 아이콘)
    d.rectangle([0, 0, W, CM_HEADER_H], fill=CM_HEADER_BG)
    board_font = load_font(60)
    while text_width(d, info["board"], board_font) > 620 and board_font.size > 32:
        board_font = load_font(board_font.size - 4)
    d.text((W / 2, CM_HEADER_H / 2 + 2), info["board"], font=board_font, fill=CM_INK, anchor="mm")
    _cm_icon_search(d, 930, CM_HEADER_H / 2, r=26)
    _cm_icon_menu(d, 1016, CM_HEADER_H / 2, half=27)
    d.line([(0, CM_HEADER_H), (W, CM_HEADER_H)], fill=(168, 209, 236), width=2)

    # 2) 컷 진행 표시 (헤더 바로 아래 얇은 막대)
    margin, gap, bar_y, bar_h = 60, 8, CM_HEADER_H + 12, 6
    seg = (W - margin * 2 - gap * max(total - 1, 0)) / max(total, 1)
    for i in range(total):
        x0 = margin + i * (seg + gap)
        color = (96, 172, 222) if i <= index else (230, 236, 242)
        rounded(d, [x0, bar_y, x0 + seg, bar_y + bar_h], radius=3, fill=color)

    # 3) 한 줄 부제(선택) — 헤더 아래 작은 회색 글씨
    if info.get("kicker"):
        kf = load_font(34)
        d.text((W / 2, CM_HEADER_H + 62), info["kicker"], font=kf, fill=(84, 88, 96), anchor="mm")

    # 4) 굵은 검정 제목 — 화면 폭에 맞춰 자동 줄바꿈(최대 3줄)
    font, lines, line_h, title_top = layout["font"], layout["lines"], layout["line_h"], layout["title_top"]
    for i, ln in enumerate(lines):
        if not ln:
            continue
        d.text((W / 2, title_top + line_h * i + line_h / 2), ln,
               font=font, fill=CM_INK, anchor="mm")

    # 5) 메타바 — 익명 · 시간 · 댓글수
    d.text((66, layout["meta1"]), "익명", font=load_font(40), fill=(72, 76, 84), anchor="lm")
    small_font = load_font(38)
    _cm_icon_clock(d, 84, layout["meta2"], r=15)
    d.text((112, layout["meta2"]), info["time"], font=small_font, fill=CM_MUTED, anchor="lm")
    _cm_icon_comment(d, 252, layout["meta2"])
    d.text((282, layout["meta2"]), f"{info['comments']}", font=small_font, fill=CM_MUTED, anchor="lm")

    # 6) 얇은 구분선
    d.line([(58, layout["divider"]), (W - 58, layout["divider"])], fill=CM_LINE, width=3)

    # 7) 메타바 오른쪽 — 조회·추천 (카운트업을 켜면 drawtext가 이 자리에 숫자를 그립니다)
    if static_counts:
        cf = load_font(38)
        d.text((CM_VIEWS_X, layout["meta2"]), f"조회 {info.get('views', 0):,}",
               font=cf, fill=CM_MUTED, anchor="lm")
        d.text((CM_LIKES_X, layout["meta2"]), f"추천 {info.get('likes', 0):,}",
               font=cf, fill=CM_MUTED, anchor="lm")

    img.save(dest)
    return dest


def count_up_filter(info: dict, index: int, layout: dict) -> str:
    """상단 조회·추천 숫자가 아주 조금씩 올라가는 연출 — drawtext 하나씩만 쓰는 가벼운 필터.
    (컷마다 시작값을 조금씩 올려서 컷이 바뀔 때 숫자가 자연스럽게 누적됩니다.)"""
    if not HAS_DRAWTEXT:
        return ""
    try:
        v0 = int(info.get("views") or 0) + index * 37
        l0 = int(info.get("likes") or 0) + index * 4
    except Exception:  # noqa: BLE001
        return ""
    y = int(layout["meta2"] - 38 * 0.62)
    font = str(FONT_PATH).replace("\\", "/").replace(":", "\\:")
    both = (
        f"drawtext=fontfile='{font}':text='조회 %{{eif\\:trunc({v0}+1.1*t)\\:d}}'"
        f":fontsize=38:fontcolor=0x686E78:x={CM_VIEWS_X}:y={y},"
        f"drawtext=fontfile='{font}':text='추천 %{{eif\\:trunc({l0}+0.16*t)\\:d}}'"
        f":fontsize=38:fontcolor=0x686E78:x={CM_LIKES_X}:y={y}"
    )
    return both


def pick_community_font(texts: list[str]):
    """모든 컷의 본문이 3줄 안에 들어가는 가장 큰 글씨(영상 전체에서 같은 크기)."""
    from PIL import Image, ImageDraw

    probe = ImageDraw.Draw(Image.new("RGB", (8, 8)))
    for size in CM_BODY_SIZES:
        font = load_font(size)
        ok = True
        for t in texts:
            for chunk in split_chunks_tokens(parse_tokens(t), max_len=CM_CHUNK_LEN) or [[]]:
                plain = tokens_plain(chunk)
                if not plain:
                    continue
                lines = balance_lines(probe, wrap_text(probe, plain, font, CM_BODY_W), font)
                if len(lines) > 3:
                    ok = False
                    break
            if not ok:
                break
        if ok:
            return font
    return load_font(CM_BODY_SIZES[-1])


def make_community_body(chunk, font, body_h: int, dest: Path,
                        ink: tuple[int, int, int] | None = None) -> Path:
    """가운데 영역 본문 한 조각 — 굵은 검정 글씨 + **강조** 형광펜.
    ink 를 주면 검정 대신 그 색으로(화자별 자막 색 — 엄마 분홍·아이 하늘색)."""
    from PIL import Image, ImageDraw

    if isinstance(chunk, str):
        chunk = parse_tokens(chunk)
    plain, styles = chunk_styled_text(chunk)
    img = Image.new("RGBA", (W, body_h), (0, 0, 0, 0))
    if not plain:
        img.save(dest)
        return dest

    d = ImageDraw.Draw(img, "RGBA")
    lines = wrap_lines_with_offsets(d, plain, font, CM_BODY_W)[:3]

    # 문장 중간 띄어쓰기(항상 비강조로 들어감)로 형광펜이 끊기지 않게 이어 줍니다
    for i in range(1, len(plain) - 1):
        if not styles[i] and plain[i] == " " and styles[i - 1] and styles[i + 1]:
            styles[i] = True

    line_h = int(font.size * 1.32)
    block_h = line_h * len(lines)
    y0 = (body_h - block_h) / 2

    for i, (line, start) in enumerate(lines):
        cy = y0 + line_h * i + line_h / 2
        runs = _line_runs(line, styles, start)
        widths = [text_width(d, txt, font) for txt, _ in runs]
        total_w = sum(widths)
        x = (W - total_w) / 2
        # 형광펜을 글자 뒤에 먼저 칠합니다
        xx = x
        for (txt, hi), wd in zip(runs, widths):
            if hi and txt.strip():
                d.rounded_rectangle(
                    [xx - 6, cy - font.size * 0.56, xx + wd + 6, cy + font.size * 0.34],
                    radius=10, fill=(*CM_MARK, 255),
                )
            xx += wd
        xx = x
        for (txt, _hi), wd in zip(runs, widths):
            d.text((xx, cy), txt, font=font, fill=(*(ink or CM_INK), 255), anchor="lm")
            xx += wd

    img.save(dest)
    return dest


def community_line_specs(disp_tokens, font, body_h: int, max_lines: int = 3) -> list[dict]:
    """커뮤니티 본문을 '한 줄 = 한 조각'으로 나누고, 그 줄이 화면 어디(y)에 놀지를 정합니다.

    TTS 시각에 맞춰 줄이 하나씩 나타나려면 조각이 줄 단위여야 합니다.
    줄이 많으면 3줄짜리 페이지로 나누고, 페이지 안에서 세로 가운데에 놓습니다.
    """
    from PIL import Image, ImageDraw

    if isinstance(disp_tokens, str):
        disp_tokens = parse_tokens(disp_tokens)
    plain, styles = chunk_styled_text(disp_tokens)
    if not plain:
        return []
    probe = ImageDraw.Draw(Image.new("RGB", (8, 8)))
    lines = wrap_lines_with_offsets(probe, plain, font, CM_BODY_W)
    if not lines:
        return []
    line_h = int(font.size * 1.32)
    per_page = max(1, min(max_lines, int(body_h // max(line_h, 1)) or 1))
    specs: list[dict] = []
    for k, (line, start) in enumerate(lines):
        page, pos = divmod(k, per_page)
        count = min(per_page, len(lines) - page * per_page)
        block_h = line_h * count
        y0 = (body_h - block_h) / 2
        specs.append({
            "line": line, "styles": styles, "start": start,
            "cy": y0 + line_h * pos + line_h / 2, "page": page,
        })
    return specs


def make_community_line(spec: dict, font, body_h: int, dest: Path,
                        ink: tuple[int, int, int] | None = None) -> Path:
    """커뮤니티 본문 한 줄 — 굵은 검정 글씨 + **강조** 형광펜. 그 줄 위치에만 그립니다.
    ink 를 주면 검정 대신 그 색으로(화자별 자막 색)."""
    from PIL import Image, ImageDraw

    line, styles, start, cy = spec["line"], spec["styles"], spec["start"], spec["cy"]
    img = Image.new("RGBA", (W, body_h), (0, 0, 0, 0))
    if not line.strip():
        img.save(dest)
        return dest
    d = ImageDraw.Draw(img, "RGBA")
    runs = _line_runs(line, styles, start)
    widths = [text_width(d, txt, font) for txt, _ in runs]
    total_w = sum(widths)
    x = (W - total_w) / 2
    xx = x
    for (txt, hi), wd in zip(runs, widths):
        if hi and txt.strip():
            d.rounded_rectangle(
                [xx - 6, cy - font.size * 0.56, xx + wd + 6, cy + font.size * 0.34],
                radius=10, fill=(*CM_MARK, 255),
            )
        xx += wd
    xx = x
    for (txt, _hi), wd in zip(runs, widths):
        d.text((xx, cy), txt, font=font, fill=(*(ink or CM_INK), 255), anchor="lm")
        xx += wd
    img.save(dest)
    return dest


def speaker_sub_color(speaker_key: str, *, community: bool = False) -> tuple[int, int, int] | None:
    """화자별 자막 색 — 아빠·해설은 None(기본색), 엄마는 분홍, 아이·속삭임은 하늘색."""
    spec = SPEAKER_SUB_COLORS.get(str(speaker_key or "").strip().lower())
    if not spec:
        return None
    return spec["ink" if community else "dark"]


def speaker_of_text(text: str, segs: list[dict]) -> str:
    """화면 자막(한 줄)이 누구 대사인지 — 자막과 가장 많이 겹치는 대사 조각의 화자.
    어느 대사와도 안 겹치면 빈 문자열(→ 말하는 시각으로 대신 판단)."""
    def norm(s) -> str:
        return re.sub(r"[^0-9A-Za-z\uac00-\ud7a3]", "", str(s or ""))

    target = norm(text)
    best_key, best_len = "", 0
    for seg in segs or []:
        body = norm(seg.get("text"))
        if not body:
            continue
        if body == target or body in target or target in body:
            score = min(len(body), len(target))
            if score > best_len:
                best_len, best_key = score, str(seg.get("speaker_key") or "")
    return best_key


def speaker_for_part(text: str, start: float, bounds: list[dict], segs: list[dict]) -> str:
    """자막 한 조각의 화자 — 글자가 겹치는 대사로 먼저 찾고, 못 찾으면 그 시각의 화자."""
    return speaker_of_text(text, segs) or speaker_at_time(start, bounds, segs)


def speaker_at_time(t: float, bounds: list[dict], segs: list[dict]) -> str:
    """t초에 말하고 있는 화자 — WordBoundary 의 화자 표시를 씁니다(없으면 첫 화자)."""
    prev = ""
    for b in bounds or []:
        key = str(b.get("speaker_key") or "")
        if not key:
            continue
        if float(b.get("offset", 0.0)) <= t + 0.001:
            prev = key
        else:
            break
    if prev:
        return prev
    for seg in segs or []:
        key = str(seg.get("speaker_key") or "")
        if key:
            return key
    return ""


def dialog_windows(bounds: list[dict], n: int, dur: float) -> list[tuple[float, float]]:
    """대화 컷의 대사별 표시 구간 — 각 대사가 **들리는 순간** 자막이 교체됩니다.

    · 시작 = 그 대사 첫 낱말의 WordBoundary 시각(조금 앞당김) · 끝 = 다음 대사 시작
    · 첫 대사는 컷 시작(0.0s)부터 바로 — 앞 무음(반전 컷 0.5초 등)이 있어도 빈 화면이 없습니다
    · 마지막 대사는 컷이 끝날 때까지 남습니다
    """
    n = max(0, int(n))
    if not n:
        return []
    starts: list[float | None] = [None] * n
    for b in bounds or []:
        try:
            k = int(b.get("seg", 0) or 0)
        except Exception:  # noqa: BLE001
            k = 0
        if not (0 <= k < n):
            continue
        off = float(b.get("offset", 0.0) or 0.0)
        if starts[k] is None or off < starts[k]:
            starts[k] = off
    prev = 0.0
    for k in range(n):
        if starts[k] is None:                 # WordBoundary 가 없는 대사 → 앞 대사 시각에 붙입니다
            starts[k] = prev
        else:
            starts[k] = max(0.0, float(starts[k]) - 0.06)
        prev = float(starts[k])
    starts[0] = 0.0                           # 첫 대사는 컷 시작과 동시에
    out: list[tuple[float, float]] = []
    for k in range(n):
        s = float(starts[k])
        e = float(starts[k + 1]) if k + 1 < n else float(max(dur, s + 0.3))
        out.append((round(s, 3), round(max(e, s), 3)))
    return out


ENDING_H = 260
ENDING_H_COMMUNITY = 150        # 프레임 아래 여백 + 프레임 하단을 조금 덮어 본문 크기(96px) 글씨를 담는 높이
ENDING_MIN_SIZE = 96            # "오늘도 생존." 배지 — 자막 줄과 같거나 조금 크게(가독성)


def make_ending_strip(text: str, font, dest: Path, *, community: bool = False) -> Path:
    """마지막 컷 엔딩 자막 — 노란 형광펜을 칠한 한 줄("오늘도 생존.").
    text 가 비어 있으면 아무것도 그리지 않습니다(투명 이미지)."""
    from PIL import Image, ImageDraw

    plain = strip_marks(str(text or "")).strip()
    height = ENDING_H_COMMUNITY if community else ENDING_H
    img = Image.new("RGBA", (W, height), (0, 0, 0, 0))
    if not plain:
        img.save(dest)
        return dest

    max_w = (CM_BODY_W if community else SUB_MAX_W) - 40
    probe = ImageDraw.Draw(Image.new("RGB", (8, 8)))
    # 배지 글씨는 자막 줄과 같거나 조금 크게 — 스트립 높이에 들어가는 선에서만 줄입니다
    want = max(int(getattr(font, "size", 0) or 0), ENDING_MIN_SIZE)
    fit_size = int((height - 10) / 1.10)
    use_font = load_font(max(48, min(want, fit_size)))
    lines = wrap_text(probe, plain, use_font, max_w)
    if len(lines) > 2 or any(text_width(probe, ln, use_font) > max_w for ln in lines):
        use_font = load_font(max(44, min(76, int(use_font.size * 0.78))))
        lines = wrap_text(probe, plain, use_font, max_w)[:2]
    lines = balance_lines(probe, lines, use_font)

    line_h = int(use_font.size * 1.24)
    block_h = line_h * len(lines)
    # 커뮤니티는 스트립 위쪽이 프레임과 겹치므로 형광펜을 조금 아래로 내려 사진을 가리지 않게 합니다
    y0 = (height - block_h) / 2 + (12 if community else 0)
    for i, line in enumerate(lines):
        cy = y0 + line_h * i + line_h / 2
        wd = text_width(probe, line, use_font)
        x0 = (W - wd) / 2
        d = ImageDraw.Draw(img, "RGBA")
        d.rounded_rectangle(
            [x0 - 24, cy - use_font.size * 0.66, x0 + wd + 24, cy + use_font.size * 0.46],
            radius=16, fill=(*CM_MARK, 255),
        )
        d.text((W / 2, cy), line, font=use_font, fill=(*CM_INK, 255), anchor="mm",
               stroke_width=max(1, use_font.size // 40), stroke_fill=(*CM_INK, 255))
    img.save(dest)
    return dest


def community_mask(work: Path, idx: int) -> Path:
    """프레임의 둥근 모서리 마스크(영상·사진 공용)."""
    from PIL import Image, ImageDraw

    mask = Image.new("L", (CM_FRAME_W, CM_FRAME_H), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, CM_FRAME_W - 1, CM_FRAME_H - 1],
                                           radius=CM_FRAME_RADIUS, fill=255)
    p = work / f"cm_mask_{idx:02d}.png"
    mask.save(p)
    return p


def community_frame_assets(visual: str, work: Path, idx: int) -> tuple[Path, Path]:
    """프레임 안에서 움직일 원본(2배 크기 크롭)과 둥근 모서리 마스크를 만듭니다."""
    from PIL import Image, ImageDraw

    fw, fh = CM_FRAME_W, CM_FRAME_H
    with Image.open(visual) as im:
        im = im.convert("RGB")
        sc = max((fw * 2) / im.size[0], (fh * 2) / im.size[1])
        r = im.resize((int(im.size[0] * sc) + 1, int(im.size[1] * sc) + 1), Image.LANCZOS)
        x0 = (r.size[0] - fw * 2) // 2
        y0 = (r.size[1] - fh * 2) // 2
        fg = r.crop((x0, y0, x0 + fw * 2, y0 + fh * 2))
    fg_path = work / f"cm_fg_{idx:02d}.jpg"
    fg.save(fg_path, quality=95, subsampling=1)
    return fg_path, community_mask(work, idx)


def community_filter(idx: int, dur: float) -> str:
    """프레임 안 원본을 부드럽게 줌/패닝하는 필터(정지 사진)."""
    frames = int(math.ceil(dur * FPS)) + 2
    d = max(frames - 1, 1)
    z, x, y = card_motion_expr(idx, d)
    return (
        f"[0:v]fps={FPS},scale={CM_FRAME_W * 2}:{CM_FRAME_H * 2},crop={CM_FRAME_W * 2}:{CM_FRAME_H * 2},"
        f"setsar=1,zoompan=z='{z}':x='{x}':y='{y}':d=1:s={CM_FRAME_W}x{CM_FRAME_H}:fps={FPS},"
        "format=rgba[fgc]"
    )


# ----------------------------------------------------------------------------
# 영상 합성
# ----------------------------------------------------------------------------
MOTION_MODES = [("in", 1.30), ("pan_r", 1.28), ("out", 1.34), ("pan_l", 1.26),
                ("in", 1.36), ("pan_up", 1.30)]


def ken_burns_filter(mode: str, frames: int, dur: float, base: float = 1.24,
                     delta: float | None = None) -> str:
    """정지 이미지에 컷마다 다른 줌/팬 모션. 짧은 컷은 속도를 살짝 낮춥니다."""
    frames = max(frames, 2)
    d = frames - 1
    if delta is None:
        delta = 0.09 + 0.06 * min(dur, 4.0) / 4.0   # 2.5초 컷 ≈ 13%, 4초 컷 ≈ 15%
    z_in = f"1+{(base - 1 + delta):.4f}*on/{d}"
    z_out = f"{base + delta:.4f}-{delta:.4f}*on/{d}"
    cx = "iw/2-(iw/zoom/2)"
    cy = "ih/2-(ih/zoom/2)"
    if mode == "in":
        z, x, y = z_in, cx, cy
    elif mode == "out":
        z, x, y = z_out, cx, cy
    elif mode == "pan_r":
        z, x, y = f"{base + 0.04:.3f}", f"(iw-iw/zoom)*on/{d}", cy
    elif mode == "pan_l":
        z, x, y = f"{base + 0.04:.3f}", f"(iw-iw/zoom)*(1-on/{d})", cy
    elif mode == "pan_up":
        z, x, y = f"{base + 0.04:.3f}", cx, f"(ih-ih/zoom)*(1-on/{d})"
    else:  # pan_down
        z, x, y = f"{base + 0.04:.3f}", cx, f"(ih-ih/zoom)*on/{d}"
    return (
        "scale=1350:2400:force_original_aspect_ratio=increase,crop=1350:2400,"
        f"zoompan=z='{z}':x='{x}':y='{y}':d=1:s={W}x{H}:fps={FPS},"
        "eq=saturation=1.08:contrast=1.04:brightness=0.012,setsar=1"
    )


def card_motion_expr(idx: int, d: int) -> tuple[str, str, str]:
    """둥근 카드 안 정지 사진용 줌/패닝 식 — 컷마다 줌인·좌우 패닝·줌아웃을 번갈아 씁니다.
    (z, x, y) 식. zoompan 입력이 카드의 2배 크기이므로 화질 손실 없이 1.13배까지 당깁니다."""
    d = max(d, 1)
    cx = "iw/2-(iw/zoom/2)"
    cy = "ih/2-(ih/zoom/2)"
    mode = idx % 4
    if mode == 0:      # 1.0 → 1.13 줌인
        return (f"1+0.13*on/{d}", cx, cy)
    if mode == 1:      # 살짝 당긴 채 오른쪽으로 미세 패닝
        return ("1.11", f"(iw-iw/zoom)*on/{d}", cy)
    if mode == 2:      # 1.13 → 1.0 줌아웃
        return (f"1.13-0.13*on/{d}", cx, cy)
    # 살짝 당긴 채 왼쪽으로 미세 패닝
    return ("1.11", f"(iw-iw/zoom)*(1-on/{d})", cy)


def card_assets(card_w: int, card_h: int, work: Path, idx: int):
    """영상 카드용 마스크(둥근 모서리)와 그림자 PNG."""
    from PIL import Image, ImageDraw, ImageFilter

    radius = max(12, int(min(card_w, card_h) * 0.055))
    mask = Image.new("RGB", (card_w, card_h), (0, 0, 0))
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, card_w - 1, card_h - 1], radius=radius, fill=(255, 255, 255))
    mp = work / f"card_{idx:02d}.mask.png"
    mask.save(mp)

    pad = 44
    shadow = Image.new("RGBA", (card_w + pad * 2, card_h + pad * 2), (0, 0, 0, 0))
    ImageDraw.Draw(shadow).rounded_rectangle(
        [pad, pad + 14, pad + card_w, pad + card_h + 20], radius=radius + 12, fill=(0, 0, 0, 175)
    )
    shadow = shadow.filter(ImageFilter.GaussianBlur(22))
    sp = work / f"card_{idx:02d}.shadow.png"
    shadow.save(sp)
    return mp, sp, pad


def card_geometry(src_w: int, src_h: int) -> tuple[int, int, int, int]:
    """원본 비율을 지키며 972x806 안에 들어가는 카드 크기와 (x, top)."""
    sc = min(CARD_MAX_W / max(src_w, 1), CARD_MAX_H / max(src_h, 1))
    fw = max(2, int(round(src_w * sc / 2)) * 2)
    fh = max(2, int(round(src_h * sc / 2)) * 2)
    fw = min(fw, CARD_MAX_W)
    fh = min(fh, CARD_MAX_H)
    return fw, fh, (W - fw) // 2, CARD_BOTTOM - fh


def effect_filter(effect: str, dur: float, width: int = W, height: int = H) -> str:
    """컷 시작 효과 — 비주얼 레이어에만 적용됩니다(자막은 이 뒤에 선명하게 얹힘).
      zoom_in : 컷 초반(약 45%)까지 강하게 줌인한 뒤 유지
      punch   : 반전 컷용 — 0.3초 만에 빠르게 당겼다가 살짝 풀리는 임팩트 줌
      flash   : 시작 0.18초 흰색 플래시가 살짝 바램
      shake   : 시작 0.25초 미세 흔들림
    커뮤니티 스킨에서는 게시판이 흔들리지 않도록 사진 프레임 안쪽(width×height)에만 겁니다.
    """
    effect = (effect or "").strip().lower()
    if effect in ("punch", "zoom_punch", "impact"):
        d1 = max(int(round(0.30 * FPS)), 1)     # 0.3초 동안 빠르게 당김
        d2 = max(int(round(0.22 * FPS)), 1)     # 살짝 풀리는 구간(오버슈트)
        return (
            f"format=rgb24,scale={width * 3 // 2}:{height * 3 // 2}:flags=lanczos,"
            f"zoompan=z='1+0.15*min(on/{d1},1)-0.025*max(0,min((on-{d1})/{d2},1))':"
            f"x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
            f"d=1:s={width}x{height}:fps={FPS},setsar=1"
        )
    if effect == "flash":
        return "format=rgb24,fade=t=in:st=0:d=0.18:color=white"
    if effect == "shake":
        return (
            f"format=rgb24,crop=iw-20:ih-20:"
            f"x='10+8*sin(70*t)*max(0,1-t/0.25)':y='10+6*cos(53*t)*max(0,1-t/0.25)',"
            f"scale={width}:{height}:flags=bicubic,setsar=1"
        )
    if effect == "zoom_in":
        frames = max(int(math.ceil(dur * FPS)) + 2, 2)
        d = max(int(round(frames * 0.45)), 1)
        return (
            f"format=rgb24,scale={width * 3 // 2}:{height * 3 // 2}:flags=lanczos,"
            f"zoompan=z='1+0.19*min(on/{d},1)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
            f"d=1:s={width}x{height}:fps={FPS},setsar=1"
        )
    return ""


def render_cut(
    *,
    index: int,
    total: int,
    visual: str,
    visual_kind: str,
    narration: str,
    subtitle: str,
    title: str,
    voice: str,
    rate: str,
    work: Path,
    sub_font=None,
    template: str = "default",
    community_meta: dict | None = None,
    cm_layout: dict | None = None,
    pitch: str = "+0Hz",
    effect: str = "",
    sfx: str = "",
    speed: float = 1.0,
    character_state: str = "",
    segments: list[dict] | None = None,
    pause_before_ms: int = 0,
    zoom_punch: bool = False,
    body_reveal: bool = True,
    count_up: bool = True,
    ending: str = "",
    dialog_display: list[str] | None = None,
) -> dict:
    idx = index
    is_last = idx == total - 1
    community = str(template or "default").strip().lower() == "community"
    cm_info = (community_meta or community_info({})) if community else None
    layout = (cm_layout or community_layout(title, cm_info)) if community else None

    # ── 음성은 narration, 화면 자막은 subtitle (비어 있을 때만 narration으로 대체) ──
    nar_src = narration if narration.strip() else subtitle
    nar_tokens = parse_tokens(nar_src)
    if not nar_tokens:
        nar_tokens = [(strip_marks(nar_src) or " ", [False])]
    tts_text = tokens_plain(nar_tokens)             # TTS 에는 ** 없는 순수 문장
    disp_src = subtitle.strip() or narration.strip() or tts_text
    disp_tokens = parse_tokens(disp_src) or nar_tokens

    # ── 반전 연출: 컷 앞 짧은 무음 + 컷 진입 임팩트 줌 + 효과음 ──
    punch = bool(zoom_punch) or str(effect or "").strip().lower() in ("punch", "zoom_punch", "impact")
    if punch:
        if not str(effect or "").strip():
            effect = "punch"
        if not str(sfx or "").strip():
            sfx = "punch"
    try:
        pause = max(0.0, min(2.0, float(pause_before_ms or 0) / 1000.0))
    except Exception:  # noqa: BLE001
        pause = 0.0
    if idx == 0:
        pause = 0.0        # 첫 컷 앞 정적은 인트로를 망칩니다

    chunk_max = CM_CHUNK_LEN if community else CHUNK_MAX_LEN
    nar_chunks = split_chunks_tokens(nar_tokens, max_len=chunk_max) or [nar_tokens]
    chunk_texts = [tokens_plain(c) for c in nar_chunks]

    # ── 음성은 컷 단위로 한 번에 (문장 중간에서 목소리가 끊기지 않도록) ──
    raw_audio = work / f"voice_{idx:02d}.mp3"
    segs = segments if segments else [{"text": tts_text, "voice": voice, "speaker": ""}]
    speakers = [s.get("speaker") or "" for s in segs if (s.get("text") or "").strip()]
    speaker_keys = sorted({s.get("speaker_key") or "" for s in segs
                           if (s.get("text") or "").strip() and s.get("speaker_key")})
    voices_used = sorted({s.get("voice") or voice for s in segs if (s.get("text") or "").strip()})
    log(f"[{idx + 1}/{total}] 음성 생성 중… (대사 {len(segs)}조각"
        + (f" · 화자 {'/'.join(s for s in speakers if s)}" if any(speakers) else "")
        + (f" · 앞 무음 {pause:.1f}s" if pause > 0 else "") + ")")
    bounds, voice_dur, audio_path = synthesize_segments(segs, rate, raw_audio, pitch=pitch, lead_pause=pause)
    if not bounds:
        log("  WordBoundary 없음 — 글자 수 비율로 자막 시간을 배분합니다")

    pad_after = (TAIL_LAST * speed) if is_last else (0.24 if idx == 0 else 0.3)
    dur = round(max(voice_dur + pad_after, 1.6), 3)
    ending_text = strip_marks(str(ending or "")).strip() if is_last else ""
    shown_sec = dur / max(float(speed or 1.0), 0.01)
    if shown_sec > CUT_LONG_SECONDS:
        log(f"  ⚠ 컷 {idx + 1} 길이 {shown_sec:.1f}초 — {CUT_LONG_SECONDS:g}초를 넘었습니다"
            f" (배속 {speed:g}x 적용 후 · 원본 {dur:.1f}초). 대사를 줄이거나 speed를 올려 주세요")

    # ── 화면 자막: 대화 컷이면 대사마다 차례로, 아니면 subtitle을 호흡 단위(최대 14자)로 나누고 WordBoundary로 맞춤 ──
    dialog_texts = [str(t).strip() for t in (dialog_display or [])]
    dialog_mode = bool(dialog_texts) and len(dialog_texts) == len(segs)
    if dialog_mode:
        # 대사 하나가 자막 한 장 — 컷 안에서 앞 대사 자막을 지우고 다음 대사 자막으로 교체합니다
        disp_groups = [parse_tokens(t) or [(strip_marks(t) or " ", [False])] for t in dialog_texts]
    else:
        disp_groups = split_chunks_tokens(disp_tokens, max_len=chunk_max) or [disp_tokens]
    font = sub_font or (pick_community_font([tokens_plain(g) for g in disp_groups]) if community
                        else pick_sub_font([tokens_plain(g) for g in disp_groups]))

    line_specs = None
    times: list[tuple[float, float]] = []
    group_colors: list[tuple[int, int, int] | None] = [None] * len(disp_groups)
    subtitle_speaker = ""
    if dialog_mode:
        # 대사별 표시 구간 = 그 대사의 첫 WordBoundary 시각 ~ 다음 대사 시작 (첫 대사는 0.0s 부터)
        times = dialog_windows(bounds, len(segs), dur)
        group_colors = [speaker_sub_color(str(s.get("speaker_key") or ""), community=community)
                        for s in segs]
        subtitle_speaker = speaker_at_time(0.0, bounds, segs)
    else:
        # ── 커뮤니티 본문은 줄 단위로 하나씩 나타나게 (TTS 시각에 맞춰) ──
        if community and body_reveal:
            line_specs = community_line_specs(disp_tokens, font, layout["body_h"])
        parts_for_times = ([s["line"] for s in line_specs] if line_specs
                           else [tokens_plain(g) for g in disp_groups])
        times = subtitle_times(parts_for_times, tts_text, bounds, voice_dur, dur, lead=pause)
        if line_specs and len(times) != len(line_specs):      # 빈 줄로 어긋나면 안전하게 예전 방식으로
            line_specs = None
            times = subtitle_times([tokens_plain(g) for g in disp_groups],
                                   tts_text, bounds, voice_dur, dur, lead=pause)

        # ── 화자별 자막 색: 한 컷에 화자가 둘 이상이면 지금 말하는 화자 색으로 (아빠 기본 · 엄마 분홍 · 아이 하늘색) ──
        multi_speaker = len([k for k in speaker_keys if k]) >= 2
        group_colors = [None] * len(times)
        if multi_speaker:
            for k in range(len(times)):
                part = parts_for_times[k] if k < len(parts_for_times) else ""
                group_colors[k] = speaker_sub_color(
                    speaker_for_part(part, times[k][0], bounds, segs), community=community)
            subtitle_speaker = speaker_of_text(subtitle, segs) or speaker_at_time(0.0, bounds, segs)


    is_clip = visual_kind.startswith("clip") and not community
    clip_fill = visual_kind.endswith("fill") and not community
    still_card = visual_kind.startswith("product-card") and not community
    card_layers = load_card_layers(visual) if still_card else None
    if still_card and not card_layers:      # 레이어가 없으면 예전 방식으로 안전하게
        still_card = False
    is_video_file = (visual_kind.startswith("clip")
                     or visual.lower().endswith((".mp4", ".mov", ".webm", ".mkv")))

    inputs: list[str] = []
    cm_mask_path: Path | None = None
    if community:
        # 커뮤니티 스킨: product-card 레이어면 선명한 원본(fg)을 꺼내고, 영상은 그대로 재생
        cm_mask_path = community_mask(work, idx)
        if is_video_file:
            inputs += ["-stream_loop", "-1", "-i", visual]
        else:
            cm_layers = load_card_layers(visual)
            cm_src = cm_layers["fg"] if cm_layers and cm_layers.get("fg") else visual
            cm_fg, _mask = community_frame_assets(cm_src, work, idx)
            inputs += ["-loop", "1", "-framerate", str(FPS), "-i", str(cm_fg)]
    elif is_video_file:
        inputs += ["-stream_loop", "-1", "-i", visual]
    elif still_card:
        # [0] 블러 배경, [1] 카드 안에서 움직일 원본(2배 크기)
        inputs += ["-loop", "1", "-framerate", str(FPS), "-i", card_layers["bg"]]
        inputs += ["-loop", "1", "-framerate", str(FPS), "-i", card_layers["fg"]]
    else:
        inputs += ["-loop", "1", "-framerate", str(FPS), "-i", visual]

    if community:
        ui = make_community_overlay(cm_info, layout, idx, total, work / f"ui_{idx:02d}.png",
                                    static_counts=not (count_up and HAS_DRAWTEXT))
    else:
        ui = make_ui_overlay(title, idx, total, work / f"ui_{idx:02d}.png")
    inputs += ["-loop", "1", "-framerate", str(FPS), "-i", str(ui)]
    ui_idx = 1 if not still_card else 2
    strip_paths: list[Path] = []
    n_strips = len(line_specs) if line_specs else len(disp_groups)
    for k in range(n_strips):
        color = group_colors[k] if k < len(group_colors) else None
        if line_specs:
            sp = make_community_line(line_specs[k], font, layout["body_h"], work / f"sub_{idx:02d}_{k}.png", ink=color)
        elif community:
            sp = make_community_body(disp_groups[k], font, layout["body_h"], work / f"sub_{idx:02d}_{k}.png", ink=color)
        else:
            sp = make_subtitle_strip(disp_groups[k], font, work / f"sub_{idx:02d}_{k}.png", base_color=color)
        strip_paths.append(sp)
        inputs += ["-loop", "1", "-framerate", str(FPS), "-i", str(sp)]
    next_idx = ui_idx + 1 + len(strip_paths)

    # ── 마지막 컷 엔딩 자막 (payload "ending" · 형광펜 강조) — 대사가 끝난 뒤에 올라옵니다 ──
    ending_idx: int | None = None
    ending_start = 0.0
    if ending_text:
        ending_img = make_ending_strip(ending_text, font, work / f"ending_{idx:02d}.png", community=community)
        ending_idx = next_idx
        ending_start = round(max(0.0, voice_dur - 0.12), 3)
        inputs += ["-loop", "1", "-framerate", str(FPS), "-i", str(ending_img)]
        next_idx += 1

    # 커뮤니티 프레임의 둥근 모서리 마스크 입력
    cm_mask_idx = None
    if community and cm_mask_path is not None:
        cm_mask_idx = next_idx
        inputs += ["-loop", "1", "-framerate", str(FPS), "-i", str(cm_mask_path)]
        next_idx += 1

    # 둥근 카드(움직이는 클립 / 움직이는 정지 사진)용 마스크·그림자 입력
    card = None
    if is_clip and not clip_fill:
        size = probe_clip(Path(visual)) or (W, H)
        cw, ch, cx0, cy0 = card_geometry(*size)
        card = {"w": cw, "h": ch, "x": cx0, "y": cy0}
    elif still_card:
        cw, ch, cx0, cy0 = (int(card_layers[k]) for k in ("w", "h", "x", "y"))
        card = {"w": cw, "h": ch, "x": cx0, "y": cy0}
    if card:
        mask_path, shadow_path, pad = card_assets(card["w"], card["h"], work, idx)
        card["mask"] = next_idx
        inputs += ["-loop", "1", "-framerate", str(FPS), "-i", str(mask_path)]
        card["shadow"] = next_idx + 1
        inputs += ["-loop", "1", "-framerate", str(FPS), "-i", str(shadow_path)]
        card["pad"] = pad
        next_idx += 2

    audio_idx = next_idx
    inputs += ["-i", str(audio_path)]

    filt: list[str] = []
    prev, n = "bg", 1
    if community:
        # 흰 바탕(헤더·제목·메타바) 위에 둥근 프레임 이미지를 얹습니다
        if is_video_file:
            filt.append(
                f"[0:v]fps={FPS},scale={CM_FRAME_W * 2}:{CM_FRAME_H * 2}:force_original_aspect_ratio=increase,"
                f"crop={CM_FRAME_W * 2}:{CM_FRAME_H * 2},scale={CM_FRAME_W}:{CM_FRAME_H},"
                "setsar=1,eq=saturation=1.05:contrast=1.03,format=rgba[fgc]"
            )
        else:
            filt.append(community_filter(idx, dur))
        eff_frame = effect_filter(effect, dur, CM_FRAME_W, CM_FRAME_H)
        fg_label = "fgc"
        if eff_frame:                      # 게시판은 그대로 두고 사진 프레임 안에서만 효과
            filt.append(f"[fgc]{eff_frame}[fgx]")
            fg_label = "fgx"
        filt.append(f"[{fg_label}][{cm_mask_idx}:v]alphamerge[framev]")
        filt.append(f"[{ui_idx}:v][framev]overlay={CM_FRAME_X}:{CM_FRAME_Y}:format=auto[v{n}]")
        prev = f"v{n}"
        n += 1
        n += 1
    elif is_clip and not clip_fill and card:
        # 어두운 블러 배경(같은 영상이 흐릿하게 움직임) + 가운데 둥근 카드에서 원본 재생
        filt.append(f"[0:v]fps={FPS},split=2[bgsrc][fgsrc]")
        filt.append(
            f"[bgsrc]scale=270:480:force_original_aspect_ratio=increase,crop=270:480,"
            f"gblur=sigma=14,scale={W}:{H}:flags=bicubic,setsar=1,"
            f"eq=brightness=-0.13:saturation=0.86:contrast=1.02[bgb]"
        )
        filt.append(
            f"[fgsrc]scale={card['w']}:{card['h']}:force_original_aspect_ratio=decrease,"
            f"pad={card['w']}:{card['h']}:(ow-iw)/2:(oh-ih)/2:color=0x0b0d14,setsar=1,format=rgba[fgc]"
        )
        filt.append(f"[fgc][{card['mask']}:v]alphamerge[cardv]")
        filt.append(f"[bgb][{card['shadow']}:v]overlay={card['x'] - card['pad']}:{card['y'] - card['pad']}:format=auto[v0]")
        filt.append(f"[v0][cardv]overlay={card['x']}:{card['y']}:format=auto[v{n}]")
        prev = f"v{n}"
        n += 1
    elif still_card:
        # 어두운 블러 배경은 아주 천천히 다가오고, 가운데 둥근 카드 안에서 사진이 줌/팬
        frames = int(math.ceil(dur * FPS)) + 2
        d = max(frames - 1, 1)
        filt.append(
            f"[0:v]fps={FPS},scale=1350:2400:force_original_aspect_ratio=increase,crop=1350:2400,"
            f"zoompan=z='1.02+0.045*on/{d}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
            f"d=1:s={W}x{H}:fps={FPS},setsar=1,"
            f"eq=brightness=-0.012:saturation=1.04:contrast=1.02[bgb]"
        )
        z, x, y = card_motion_expr(idx, d)
        filt.append(
            f"[1:v]fps={FPS},scale={card['w'] * 2}:{card['h'] * 2}:force_original_aspect_ratio=increase,"
            f"crop={card['w'] * 2}:{card['h'] * 2},setsar=1,"
            f"zoompan=z='{z}':x='{x}':y='{y}':d=1:s={card['w']}x{card['h']}:fps={FPS},"
            f"format=rgba[fgc]"
        )
        filt.append(f"[fgc][{card['mask']}:v]alphamerge[cardv]")
        filt.append(f"[bgb][{card['shadow']}:v]overlay={card['x'] - card['pad']}:{card['y'] - card['pad']}:format=auto[v0]")
        filt.append(f"[v0][cardv]overlay={card['x']}:{card['y']}:format=auto[v{n}]")
        prev = f"v{n}"
        n += 1
    elif is_video_file:
        bg = (f"fps={FPS},scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},"
              f"setsar=1,eq=saturation=1.06:contrast=1.03")
        filt.append(f"[0:v]{bg}[{prev}]")
    else:
        frames = int(math.ceil(dur * FPS)) + 2
        if visual_kind == "product":
            # 상품이 잘리지 않도록 아주 느린 줌만
            bg = ken_burns_filter("in", frames, dur, base=1.0, delta=0.035)
        else:
            mode, _z = MOTION_MODES[idx % len(MOTION_MODES)]
            bg = ken_burns_filter(mode, frames, dur)
        filt.append(f"[0:v]{bg}[{prev}]")

    # 컷 효과(줌인·플래시·흔들림)는 비주얼 레이어에만 — 자막은 이 위에 선명하게 얹습니다
    eff = "" if community else effect_filter(effect, dur)
    if eff:
        filt.append(f"[{prev}]{eff}[v{n}]")
        prev = f"v{n}"
        n += 1

    if not community:      # 커뮤니티 스킨은 위에서 흰 바탕(ui)까지 이미 합쳤습니다
        filt.append(f"[{prev}][{ui_idx}:v]overlay=0:0:format=auto[v{n}]")
        prev = f"v{n}"
        n += 1
    elif count_up:
        dtx = count_up_filter(cm_info, idx, layout)
        if dtx:
            filt.append(f"[{prev}]{dtx}[v{n}]")
            prev = f"v{n}"
            n += 1
    for k, (s, e) in enumerate(times):
        if e <= s + 0.001:
            continue
        src = f"{ui_idx + 1 + k}:v"
        if line_specs:      # 커뮤니티 줄 등장 — 짧게 페이드 인 하고 그대로 남습니다
            filt.append(f"[{src}]format=rgba,fade=t=in:st={s:.3f}:d=0.12:alpha=1[ln{k}]")
            src = f"ln{k}"
        # 커뮤니티 본문 줄 등장은 한 번 뜬 줄을 컷 끝까지 유지, 일반 자막·대사별 자막은 하드컷(교체)
        en = (f"gte(t,{s:.3f})" if (community and body_reveal and not dialog_mode)
              else f"gte(t,{s:.3f})*lt(t,{e:.3f})")
        filt.append(
            f"[{prev}][{src}]overlay=0:{layout['body_y'] if community else STRIP_Y}:"
            f"enable='{en}':format=auto[v{n}]"
        )
        prev = f"v{n}"
        n += 1

    if ending_idx is not None:
        # 커뮤니티: 배지가 커진 만큼 위로 올려 프레임 하단과 살짝만 겹치고 아래 여백(2px)은 그대로
        ey = (H - ENDING_H_COMMUNITY - 2) if community else (STRIP_Y - ENDING_H)
        filt.append(
            f"[{prev}][{ending_idx}:v]overlay=0:{ey}:"
            f"enable='gte(t,{ending_start:.3f})':format=auto[v{n}]"
        )
        prev = f"v{n}"
        n += 1

    post = []
    if idx == 0:
        post.append("fade=t=in:st=0:d=0.15")
    if is_last:
        post.append(f"fade=t=out:st={max(dur - 0.22, 0.1):.3f}:d=0.22")
    post.append("format=yuv420p")
    filt.append(f"[{prev}]{','.join(post)}[v]")

    afilter = [f"apad=whole_dur={dur:.3f}", f"atrim=0:{dur:.3f}", "asetpts=PTS-STARTPTS", "loudnorm=I=-14:TP=-1.5:LRA=9"]
    if idx == 0:
        afilter.append("afade=t=in:st=0:d=0.05")
    if is_last:
        afilter.append(f"afade=t=out:st={max(dur - 0.3, 0.1):.3f}:d=0.3")

    out = work / f"cut_{idx:02d}.mp4"
    log(f"[{idx + 1}/{total}] 컷 렌더링 ({dur:.1f}s · {visual_kind} · "
        f"{('줄 ' + str(len(line_specs))) if line_specs else ('자막 ' + str(len(disp_groups)) + '조각')})"
        + (" · 펀치" if punch else "") + "…")
    cmd = [
        FFMPEG, "-y", *inputs,
        "-filter_complex", ";".join(filt),
        "-map", "[v]", "-map", f"{audio_idx}:a",
        "-af", ",".join(afilter),
        "-t", f"{dur:.3f}", "-r", str(FPS),
        "-c:v", "libx264", "-preset", "medium", "-crf", "19",
        "-profile:v", "high", "-pix_fmt", "yuv420p",
        "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709", "-color_range", "tv",
        "-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-ac", "2",
        "-movflags", "+faststart", str(out),
    ]
    run(cmd, timeout=1200)
    return {
        "index": idx + 1,
        "narration": tts_text,
        "subtitle": subtitle,
        "speaker": "/".join([s for s in speakers if s]),
        "speaker_keys": speaker_keys,
        "voices_used": voices_used,
        "pause_before_ms": int(round(pause * 1000)),
        "zoom_punch": punch,
        "dialog_texts": [re.sub(r"\s+", " ", s["text"]).strip() for s in segs if (s.get("text") or "").strip()],
        "chunks": [tokens_plain(c) for c in nar_chunks],
        "subtitle_chunks": ([s["line"] for s in line_specs] if line_specs
                            else [tokens_plain(g) for g in disp_groups]),
        "effect": (effect or "").strip().lower(),
        "sfx": (sfx or "").strip().lower(),
        "subtitle_times": [[s, e] for s, e in times],
        "subtitle_speaker": subtitle_speaker,
        "dialog_mode": dialog_mode,
        "dialog_timeline": ([{"speaker": str(s.get("speaker_key") or ""),
                              "text": dialog_texts[k],
                              "start": times[k][0], "end": times[k][1]} for k, s in enumerate(segs)]
                            if dialog_mode else []),
        "ending": ending_text,
        "duration": dur,
        "voice_seconds": round(voice_dur, 2),
        "voice_mode": "cut",
        "tail_seconds": round(dur - voice_dur, 2),
        "character_state": character_state,
        "visual_source": visual_kind,
        "file": str(out),
    }


def concat_cuts(cuts: list[dict], out_path: Path, work: Path) -> None:
    list_file = work / "concat.txt"
    with list_file.open("w", encoding="utf-8") as f:
        for c in cuts:
            f.write(f"file '{Path(c['file']).resolve().as_posix()}'\n")
    log("컷 이어붙이는 중…")
    run([
        FFMPEG, "-y", "-f", "concat", "-safe", "0", "-i", str(list_file),
        "-c", "copy", "-movflags", "+faststart", str(out_path),
    ])


def mix_audio(
    video: Path,
    out_path: Path,
    *,
    starts: list[float],
    total: float,
    use_bgm: bool = True,
    use_sfx: bool = True,
    bgm_gain: float = 0.07,
    work: Path,
    sfx_events: list[tuple[float, str]] | None = None,
) -> str:
    """나레이션(0dB) 아래로 BGM(-20dB)과 SFX를 깔아 최종 믹스를 만듭니다.
    SFX는 자동 컷 전환 whoosh + 컷별 지정(payload cuts[].sfx) 두 가지이며,
    같은 지점에 둘이 겹치면 컷별 지정만 넣습니다."""
    cut_sfx = [(round(float(t), 3), str(k or "").strip().lower()) for t, k in (sfx_events or [])]
    cut_sfx = [(t, k) for t, k in cut_sfx if k in ("whoosh", "pop", "punch")]
    bgm_ok = use_bgm and BGM_PATH.exists()

    events: list[tuple[float, str, float, float]] = []      # (시각, 종류, 볼륨, 선행)
    if use_sfx:
        for t, kind in cut_sfx:
            if 0.0 <= t < total - 0.05:
                gain = {"pop": 0.34, "punch": 0.52}.get(kind, 0.32)
                events.append((t, kind, gain, 0.0))
        for b in starts[1:]:
            if not (0.2 < b < total - 0.45):
                continue
            if any(abs(t - b) < 0.6 for t, _k in cut_sfx):   # 컷별 SFX와 중복 방지
                continue
            events.append((b, "whoosh", 0.30, 0.12))
    files = {"whoosh": SFX_WHOOSH, "pop": SFX_POP, "punch": SFX_PUNCH}
    events = [e for e in events if files[e[1]].exists()]

    if not bgm_ok and not events:
        return "none"

    inputs = ["-i", str(video)]
    filt: list[str] = []
    mix_labels = ["[0:a]"]
    idx = 1
    if bgm_ok:
        inputs += ["-stream_loop", "-1", "-i", str(BGM_PATH)]
        filt.append(
            f"[{idx}:a]atrim=0:{total:.3f},asetpts=N/SR/TB,"
            f"aformat=sample_rates=44100:channel_layouts=stereo,volume={bgm_gain},"
            f"afade=t=in:st=0:d=0.8,afade=t=out:st={max(total - 1.2, 0.5):.3f}:d=1.2[bgm]"
        )
        mix_labels.append("[bgm]")
        idx += 1

    for kind, tag in (("whoosh", "w"), ("pop", "p"), ("punch", "x")):
        items = [e for e in events if e[1] == kind]
        if not items:
            continue
        inputs += ["-i", str(files[kind])]
        n = len(items)
        filt.append(f"[{idx}:a]aformat=sample_rates=44100:channel_layouts=stereo,asplit={n}"
                    + "".join(f"[{tag}s{k}]" for k in range(n)))
        for k, (t, _kind, gain, lead) in enumerate(items):
            ms = int(max(t - lead, 0) * 1000)
            filt.append(f"[{tag}s{k}]adelay={ms}|{ms},volume={gain}[{tag}o{k}]")
            mix_labels.append(f"[{tag}o{k}]")
        idx += 1

    filt.append(
        f"{''.join(mix_labels)}amix=inputs={len(mix_labels)}:duration=first:normalize=0,"
        "alimiter=limit=0.95:level=0[a]"
    )

    tmp = work / "mixed.mp4"
    log(f"오디오 믹싱 (BGM {'ON' if bgm_ok else 'OFF'} · SFX {len(events)}개)…")
    try:
        run([
            FFMPEG, "-y", *inputs,
            "-filter_complex", ";".join(filt),
            "-map", "0:v", "-map", "[a]",
            "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-ac", "2",
            "-movflags", "+faststart", str(tmp),
        ], timeout=900)
    except Exception as e:  # noqa: BLE001
        log(f"믹싱 실패 — 나레이션만 유지합니다: {e}")
        return "failed"
    shutil.move(str(tmp), str(out_path))
    has_sfx = bool(events)
    return "bgm+sfx" if (bgm_ok and has_sfx) else ("bgm" if bgm_ok else ("sfx" if has_sfx else "none"))


def make_thumbnail(video: Path, dest: Path) -> None:
    run([FFMPEG, "-y", "-ss", "0.8", "-i", str(video), "-frames:v", "1", "-q:v", "3", str(dest)])


# ----------------------------------------------------------------------------
# 캐릭터 상태 · 숨길 요소 가드 (반전 전 노출 방지)
#   · character_sheet = 인물 기본 생김새(모든 컷 공통)
#   · cuts[].character_state = 그 컷의 옷·소품·머리 상태(영어, 3~8단어)
#   · character_secret/character_reveal = 반전 컷 전까지 프롬프트에서 걷어낼 요소
# ----------------------------------------------------------------------------
def resolve_series_preset(payload: dict, template: str) -> tuple[str, str]:
    """payload 의 시리즈 프리셋 → (고정 그림체, 고정 인물 시트).

    · 기본값: 커뮤니티 썰(template=community, 트윈스파파)은 켜짐.
    · "preset": "twinspapa" 로 다른 채널에서도 켜고, "preset": false 로 끕니다.
    """
    raw = payload.get("preset", payload.get("series", None))
    if isinstance(raw, bool):
        on = raw
    elif raw is None:
        on = str(template or "").strip().lower() == "community"
    else:
        on = str(raw).strip().lower() not in SERIES_OFF
    if not on:
        return "", ""
    return SERIES_STYLE, ", ".join(SERIES_CAST)


def with_series_style(prompt: str, style: str) -> str:
    """모든 컷 이미지 프롬프트 맨 앞에 고정 그림체를 붙입니다(이미 있으면 그대로)."""
    base = re.sub(r"\s+", " ", str(prompt or "")).strip()
    style = re.sub(r"\s+", " ", str(style or "")).strip()
    if not style or style.lower() in base.lower():
        return base
    return f"{style}, {base}" if base else style


def merge_character_state(prompt: str, sheet: str, state: str) -> str:
    """이미지 프롬프트 = 캐릭터 시트 + 컷별 상태 + 장면.
    컷마다 같은 옷·같은 모자를 쓰게 하려면 상태값을 프롬프트에 자동으로 합쳐야 합니다."""
    base = re.sub(r"\s+", " ", str(prompt or "")).strip()
    sheet = re.sub(r"\s+", " ", str(sheet or "")).strip()
    state = re.sub(r"\s+", " ", str(state or "")).strip()
    if not state or re.search(r"[가-힣]", state):
        return base
    state = re.sub(r"[^A-Za-z0-9\s,'.-]", " ", state)
    state = re.sub(r"\s+", " ", state).strip(" ,")
    if not state:
        return base
    if state.lower()[:22] in base.lower():
        return base
    if sheet and base.lower().startswith(sheet.lower()[:24]):
        rest = base[len(sheet):].lstrip(" ,")
        return ", ".join(p for p in (sheet, state, rest) if p)
    return f"{state}, {base}" if base else state


def mask_secret(prompt: str, secret: str, cover: str = "") -> tuple[str, bool]:
    """아직 반전 전인 컷의 프롬프트에서 숨길 요소(예: bald, scar)를 걷어냅니다.
    걷어낸 자리에는 cover(예: wearing dark navy cap)를 넣어 인물이 흔들리지 않게 합니다."""
    secret = str(secret or "").strip()
    if not secret:
        return prompt, False
    words = {w.lower() for w in re.findall(r"[A-Za-z]{3,}", secret)}
    if not words:
        return prompt, False
    frags = [f.strip() for f in re.split(r"[,;]", str(prompt or "")) if f.strip()]
    kept: list[str] = []
    hit = False
    for f in frags:
        fw = {w.lower() for w in re.findall(r"[A-Za-z]{3,}", f)}
        if fw & words:
            hit = True
            continue
        kept.append(f)
    if not hit:
        return prompt, False
    cover = re.sub(r"\s+", " ", str(cover or "")).strip()
    if cover:
        kept.insert(1 if kept else 0, cover)
    return ", ".join(kept), True


# ----------------------------------------------------------------------------
# 자동 품질 검사 (manifest.qc_warnings · 콘솔 · GitHub Actions 요약)
# ----------------------------------------------------------------------------
KEY_STOP = {
    "그래서", "그런데", "근데", "그냥", "진짜", "이건", "저건", "그건", "너무", "정말", "결론",
    "요즘", "다들", "직접", "이제", "여러분", "해봤어", "했어", "하는", "있는", "같아", "보면",
    "부터", "까지", "이렇게", "저렇게", "뭐가", "뭔가", "그리고", "하지만", "다시", "아직",
    "바로", "많이", "조금", "완전", "이번", "오늘", "내가", "나도", "너도", "여기", "거기",
}


def content_words(text: str) -> list[str]:
    words = re.findall(r"[가-힣A-Za-z0-9]+", strip_marks(text or ""))
    return [w for w in words if len(w) >= 2 and w not in KEY_STOP]


def _word_in(word: str, haystack: str) -> bool:
    stem = word[:max(2, len(word) - 1)]          # 조사가 붙은 형태까지 잡습니다
    return word in haystack or stem in haystack


def keyword_coverage(narration: str, subtitle: str) -> float:
    """대사 핵심어가 화면 자막에 얼마나 들어갔는지(0~1)."""
    key = content_words(narration)
    sub = strip_marks(subtitle or "")
    if not key:
        return 1.0
    hit = sum(1 for w in key if _word_in(w, sub))
    return hit / len(key)


def qc_check(cuts: list[dict], *, gap_max: float = 0.1, min_tail: float = 1.0,
             cover_min: float = 0.4) -> dict:
    """렌더 끝에 반드시 돌리는 4가지 자동 검사.
      ① 자막 빈 구간 > 0.1초  ② 자막이 조사·어미로 시작
      ③ 마지막 컷 대사 뒤 여운 ≥ 1.0초  ④ narration·subtitle 핵심어 누락/빈 값
    추가로 하드컷(자막 시간 겹침 금지)까지 확인합니다.
    """
    warns: list[str] = []
    per_cut: list[dict] = []
    for c in cuts:
        n = c.get("index")
        dur = float(c.get("duration") or 0)
        times = c.get("subtitle_times") or []
        # 반전 컷은 첫 자막 전에 의도한 침목이 있습니다(그만큼은 빈 구간으로 보지 않음)
        prev = float(c.get("pause_before_ms") or 0) / 1000.0
        for k, span in enumerate(times):
            s, e = float(span[0]), float(span[1])
            if s - prev > gap_max:
                warns.append(f"CUT {n}: 자막 빈 구간 {s - prev:.2f}초 (자막 {k + 1} 앞)")
            prev = e
        if dur - prev > gap_max:
            warns.append(f"CUT {n}: 마지막 자막 뒤 빈 구간 {dur - prev:.2f}초")
        for k in range(len(times) - 1):
            if float(times[k][1]) - float(times[k + 1][0]) > 0.001:
                warns.append(f"CUT {n}: 자막 {k + 1}·{k + 2} 표시 시간이 겹칩니다(하드컷 위반)")

        for k, ch in enumerate(c.get("subtitle_chunks") or []):
            first = str(ch).strip().split(" ")[0] if str(ch).strip() else ""
            if first in PARTICLE_TOKENS:
                warns.append(f"CUT {n}: 자막 {k + 1} '{ch}' — 조사/어미 '{first}'로 시작")

        nar = str(c.get("narration") or "")
        sub = str(c.get("subtitle") or "")
        dialog_mode = bool(c.get("dialog_mode"))
        dlg_subs = [str(x) for x in (c.get("subtitle_chunks") or []) if str(x).strip()]
        if dialog_mode and dlg_subs:          # 대사별 자막은 컷 subtitle 대신 대사 자막으로 검사합니다
            sub = " ".join(dlg_subs)
        if not nar.strip():
            warns.append(f"CUT {n}: narration 이 비어 있습니다")
        if not sub.strip():
            warns.append(f"CUT {n}: subtitle 이 비어 있습니다")
        cov = keyword_coverage(nar, sub)
        missing = [w for w in content_words(nar) if not _word_in(w, strip_marks(sub))]
        # 대사 블록(dialog) 컷은 자막이 한 대사만 줄여 보여 주므로 그 대사와 짝을 지어 평가합니다
        best_line = ""
        for line in c.get("dialog_texts") or []:
            line_cov = keyword_coverage(line, sub)
            if line_cov > cov:
                cov, best_line = line_cov, str(line)
        if best_line:
            missing = [w for w in content_words(best_line) if not _word_in(w, strip_marks(sub))]
        if dialog_mode:
            # 대사 자막은 대사마다 따로 — 가장 안 맞는 대사 한 쌍을 기준으로 봅니다
            pairs = list(zip([str(t) for t in (c.get("dialog_texts") or [])], dlg_subs))
            if pairs:
                cov, worst_spoken, worst_sub = min(
                    ((keyword_coverage(t, s), t, s) for t, s in pairs), key=lambda x: x[0])
                missing = [w for w in content_words(worst_spoken)
                           if not _word_in(w, strip_marks(worst_sub))]
        per_cut.append({"cut": n, "keyword_coverage": round(cov, 2),
                        "missing_keywords": missing[:4]})
        if nar.strip() and sub.strip() and cov < cover_min:
            warns.append(
                f"CUT {n}: 자막에 대사 핵심어 누락 (일치 {cov:.0%}) — " + ", ".join(missing[:3])
            )

    if cuts:
        last = cuts[-1]
        tail = float(last.get("duration") or 0) - float(last.get("voice_seconds") or 0)
        if tail < min_tail:
            warns.append(f"마지막 컷 여운 {tail:.2f}초 — {min_tail:.1f}초 이상이어야 합니다")

    return {
        "ok": not warns,
        "warnings": warns,
        "checks": {
            "subtitle_gap_max_sec": gap_max,
            "last_tail_min_sec": min_tail,
            "keyword_cover_min": cover_min,
        },
        "cuts": per_cut,
    }


def report_qc(report: dict) -> None:
    warns = report.get("warnings") or []
    log(f"품질 검사: {'통과 (경고 0건)' if not warns else f'경고 {len(warns)}건'}")
    for w in warns:
        log(f"  ! {w}")
    path = os.environ.get("GITHUB_STEP_SUMMARY")
    if not path:
        return
    try:
        with open(path, "a", encoding="utf-8") as f:
            f.write("\n### 🔍 자동 품질 검사\n\n")
            if not warns:
                f.write("- 통과 — 자막 빈틈·조사 시작·엔딩 여운·핵심어 누락 없음\n")
            else:
                for w in warns:
                    f.write(f"- ⚠️ {w}\n")
            for c in report.get("cuts") or []:
                f.write(f"  - CUT {c['cut']}: 자막-대사 일치 {c['keyword_coverage']:.0%}\n")
    except Exception as e:  # noqa: BLE001
        log(f"  (Actions 요약 기록 실패·무시: {e})")


# ----------------------------------------------------------------------------
# main
# ----------------------------------------------------------------------------
def main() -> int:
    ap = argparse.ArgumentParser(description="0원 쇼츠 렌더러")
    ap.add_argument("--input", required=True, help="payload.json 경로")
    ap.add_argument("--output", default="output/shorts_final.mp4")
    ap.add_argument("--workdir", default="", help="중간 산출물 폴더(기본: output/_build)")
    ap.add_argument("--keep", action="store_true", help="중간 산출물 보관")
    ap.add_argument("--no-bgm", action="store_true", help="BGM·SFX 없이 렌더")
    args = ap.parse_args()

    payload = json.loads(Path(args.input).read_text(encoding="utf-8"))
    cuts_in = payload.get("cuts") or []
    if not cuts_in:
        raise SystemExit("payload에 cuts가 비어 있습니다.")

    title = (payload.get("title") or "").strip()
    voice = _voice_spec(payload.get("voice")) or DEFAULT_VOICE
    voice_map = build_voice_map(payload, voice)
    voice_styles = build_voice_styles(payload)
    explicit_voices = (payload.get("voices") if isinstance(payload.get("voices"), dict) else {})
    rate = _voice_spec(payload.get("rate")) or DEFAULT_RATE
    template = str(payload.get("template") or "default").strip().lower() or "default"
    community = template == "community"
    pitch = (payload.get("pitch") or ("+6Hz" if community else "+0Hz")).strip()
    ending_text = str(payload.get("ending") or "").strip()
    cm_info = community_info(payload) if community else None
    cm_layout = community_layout(title, cm_info) if community else None
    pexels_key = os.environ.get("PEXELS_API_KEY", "").strip()
    use_bgm = (payload.get("bgm", True) is not False) and not args.no_bgm
    use_sfx = (payload.get("sfx", True) is not False) and not args.no_bgm
    speed = max(0.5, min(2.0, float(payload.get("speed", DEFAULT_SPEED) or DEFAULT_SPEED)))
    body_reveal = payload.get("body_reveal", True) is not False
    count_up = (payload.get("count_up", True) is not False) and HAS_DRAWTEXT

    # 캐릭터 시트(영어)가 있으면 모든 컷 비주얼 프롬프트 앞에 붙여 같은 인물로 고정
    # 시리즈 프리셋(트윈스파파)이 켜지면 그림체·가족 캐릭터가 이 값을 덮어씁니다(편마다 바꾸지 않음).
    series_style, series_sheet = resolve_series_preset(payload, template)
    char_sheet = re.sub(r"\s+", " ", str(payload.get("character_sheet") or "")).strip()
    if series_sheet:
        if char_sheet and char_sheet != series_sheet:
            log(f"시리즈 고정 캐릭터 사용 — payload 캐릭터 시트는 무시: {char_sheet[:70]}")
        char_sheet = series_sheet
        log(f"시리즈 프리셋({SERIES_PRESET}) · 그림체 고정: {series_style}")
        log(f"  고정 인물: {char_sheet}")
    char_prefix = ""
    if char_sheet and not re.search(r"[가-힣]", char_sheet):
        char_prefix = re.sub(r"[^A-Za-z0-9\s,'.-]", " ", char_sheet)[:240].strip()
    if char_prefix:
        log(f"캐릭터 시트 고정: {char_prefix}")

    # 숨김 요소(예: 모자 아래 대머리)는 반전 컷 전까지 프롬프트에서 걷어냅니다
    char_secret = re.sub(r"\s+", " ", str(payload.get("character_secret") or "")).strip()
    char_cover = re.sub(r"\s+", " ", str(payload.get("character_cover") or "")).strip()
    try:
        reveal_at = int(payload.get("character_reveal") or 0)
    except Exception:  # noqa: BLE001
        reveal_at = 0
    if char_secret:
        log(f"숨길 요소: {char_secret} (반전 컷 {reveal_at or '없음'} 전까지 가림)")

    def with_character(q: str) -> str:
        base = str(q or "").strip()
        if not char_prefix:
            return base
        if char_prefix.lower()[:24] in base.lower():
            return base
        return f"{char_prefix}, {base}" if base else char_prefix

    out_path = Path(args.output)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    work = Path(args.workdir) if args.workdir else out_path.parent / "_build"
    work.mkdir(parents=True, exist_ok=True)

    log(f"폰트: {FONT_PATH}")
    log(f"컷 {len(cuts_in)}개 · 보이스 {voice} · 속도 {rate} · 배속 {speed:g}x · "
        f"템플릿 {template} · Pexels {'사용' if pexels_key else '없음'} · BGM {'ON' if use_bgm else 'OFF'}"
        + (f" · 조회/추천 카운트업 {'ON' if count_up else 'OFF'}" if community else ""))

    # 자막 글씨 크기는 영상 전체에서 같아야 깔끔합니다(화면 자막 기준으로 계산)
    all_chunks: list[str] = []
    for cut in cuts_in:
        has_dialog = bool(cut.get("dialog") is not None or cut.get("lines") is not None)
        nar = (cut.get("narration") or cut.get("subtitle") or "").strip()
        if not parse_tokens(nar) and not has_dialog:
            continue
        # 대화 컷은 화면에 실제로 뜨는 대사 자막(항목 subtitle 우선)으로 글씨 크기를 정합니다
        disp_texts: list[str] = []
        raw_dlg = cut.get("dialog") if cut.get("dialog") is not None else cut.get("lines")
        if isinstance(raw_dlg, dict):
            raw_dlg = [raw_dlg]
        if isinstance(raw_dlg, list):
            for item in raw_dlg:
                if isinstance(item, dict):
                    t = str(item.get("subtitle") or item.get("text") or item.get("narration") or "").strip()
                elif isinstance(item, str):
                    t = item.strip()
                    t = re.sub(r"^[^:：]{1,12}[:：]\s*", "", t)
                else:
                    t = ""
                if t:
                    disp_texts.append(t)
        if not disp_texts:
            disp_texts = [(cut.get("subtitle") or cut.get("narration") or "").strip()]
        chunk_max = CM_CHUNK_LEN if community else CHUNK_MAX_LEN
        for dt in disp_texts:
            groups = split_chunks_tokens(parse_tokens(dt), max_len=chunk_max)
            all_chunks += [tokens_plain(g) for g in groups]
    if community:
        sub_font = pick_community_font([c for c in all_chunks if c])
    else:
        sub_font = pick_sub_font(all_chunks) if all_chunks else None

    started = time.time()
    results: list[dict] = []
    for i, cut in enumerate(cuts_in):
        has_dialog = bool(cut.get("dialog") is not None or cut.get("lines") is not None)
        narration = (cut.get("narration") or cut.get("subtitle") or "").strip()
        subtitle = (cut.get("subtitle") or cut.get("narration") or "").strip()
        if not narration and not has_dialog:
            continue
        state = re.sub(r"\s+", " ", str(cut.get("character_state") or cut.get("state") or "")).strip()
        prompt = merge_character_state(with_character(cut.get("visual_query", "")), char_prefix, state)
        prompt = with_series_style(prompt, series_style)
        if series_sheet and SERIES_GRANDMA_HINT.search(json.dumps(cut, ensure_ascii=False)) \
                and "grandmother" not in prompt.lower():
            prompt = f"{prompt}, {SERIES_GRANDMA}"
        if char_secret and (not reveal_at or i + 1 < reveal_at):
            prompt, masked = mask_secret(prompt, char_secret, char_cover)
            if masked:
                log(f"  CUT {i + 1}: 숨길 요소 가림 ({char_secret})")

        # 화자·대사 블록 → 목소리 (지정 없으면 기본 보이스 그대로 = 하위 호환)
        segs, spoken = cut_segments(cut, narration, voice_map, voice, voice_styles,
                                   explicit_voices=explicit_voices)
        if not segs:
            continue
        narration = spoken or narration

        # 반전 컷: zoom_punch: true (또는 reverse / character_reveal 컷) 이면
        # 컷 앞 정적(pause_before_ms, 기본 0.5초) + 임팩트 줌 + 효과음
        raw_punch = cut.get("zoom_punch")
        if raw_punch is None:
            raw_punch = cut.get("reverse")
        if raw_punch is None:
            raw_punch = bool(reveal_at and reveal_at == i + 1)
        punch = bool(raw_punch) if raw_punch is not None and not isinstance(raw_punch, str) else truthy(raw_punch)
        try:
            pause_ms = int(cut.get("pause_before_ms"))
        except Exception:  # noqa: BLE001
            pause_ms = PAUSE_REVEAL_MS if punch else 0
        cut_voice = segs[0].get("voice") or voice
        word_src = re.sub(r"[^가-힣A-Za-z0-9 ]", " ", subtitle).split(" ")
        visual, kind = fetch_visual(
            prompt, i, work, pexels_key,
            word=next((w for w in word_src if w), ""),
            image_url=(cut.get("image_url") or "").strip(),
            image_fit=("blur" if community else (cut.get("image_fit") or "blur").strip().lower()),
        )
        results.append(render_cut(
            index=i, total=len(cuts_in), visual=visual, visual_kind=kind,
            narration=narration, subtitle=subtitle, title=title,
            voice=cut_voice, rate=rate, work=work, sub_font=sub_font,
            template=template, community_meta=cm_info, cm_layout=cm_layout,
            pitch=pitch,
            effect=str(cut.get("effect") or "").strip().lower(),
            sfx=str(cut.get("sfx") or "").strip().lower(),
            speed=speed,
            character_state=state,
            segments=segs,
            pause_before_ms=pause_ms,
            zoom_punch=punch,
            body_reveal=body_reveal,
            count_up=count_up,
            ending=(ending_text if i == len(cuts_in) - 1 else ""),
            dialog_display=([str(s.get("display") or s.get("text") or "") for s in segs]
                            if has_dialog else None),
        ))

    if not results:
        raise SystemExit("유효한 컷이 없습니다.")

    raw = work / "concat_raw.mp4"
    concat_cuts(results, raw, work)

    starts: list[float] = []
    acc = 0.0
    for c in results:
        starts.append(round(acc, 3))
        acc += c["duration"]

    audio_mode = mix_audio(
        raw, out_path, starts=starts, total=acc,
        use_bgm=use_bgm, use_sfx=use_sfx, work=work,
        sfx_events=[(starts[i], r.get("sfx") or "") for i, r in enumerate(results)],
    )
    if audio_mode in ("none", "failed"):
        shutil.copyfile(raw, out_path)

    speed = max(0.5, min(2.0, float(payload.get("speed", DEFAULT_SPEED) or DEFAULT_SPEED)))
    if abs(speed - 1.0) > 0.01:
        sped = work / "sped.mp4"
        log(f"전체 영상 {speed:.2f}x 배속 적용 중…")
        run([
            FFMPEG, "-y", "-i", str(out_path),
            # fps 필터를 필터체인 안에 넣어야 영상과 소리가 같은 지점에서 줄어듭니다(-r만 주면 영상이 몇 프레임 늦어짐)
            "-vf", f"setpts=PTS/{speed:.4f},fps={FPS}",
            "-af", f"atempo={speed:.4f}",
            "-c:v", "libx264", "-preset", "medium", "-crf", "19",
            "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-ac", "2",
            "-movflags", "+faststart", str(sped),
        ], timeout=900)
        shutil.move(str(sped), str(out_path))

    thumb = out_path.with_name("thumbnail.jpg")
    try:
        make_thumbnail(out_path, thumb)
    except Exception as e:  # noqa: BLE001
        log(f"썸네일 생성 실패(무시): {e}")

    total_dur = audio_duration(out_path)

    # ── 자동 품질 검사 (4가지) ──
    qc = qc_check(results)
    report_qc(qc)

    manifest = {
        "title": title,
        "template": template,
        "voice": voice,
        "rate": rate,
        "speed": speed,
        "voices": {k: voice_map[k] for k in sorted({k for r in results for k in (r.get("speaker_keys") or [])}) if k in voice_map},
        "voice_styles": {k: v for k, v in voice_styles.items() if k in {s for r in results for s in (r.get("speaker_keys") or [])}},
        "ending": ending_text,
        "cut_long_warnings": [r["index"] for r in results if (r.get("duration") or 0) / max(speed, 0.01) > CUT_LONG_SECONDS],
        "character_sheet": char_sheet,
        "series_preset": SERIES_PRESET if series_sheet else None,
        "series_style": series_style or None,
        "character_secret": char_secret,
        "character_reveal": reveal_at,
        "cut_count": len(results),
        "duration": round(total_dur, 2),
        "audio": audio_mode,
        "voice_mode": "cut",
        "body_reveal": bool(community and body_reveal),
        "count_up": bool(community and count_up),
        "output": str(out_path),
        "thumbnail": str(thumb) if thumb.exists() else None,
        "cuts": [{k: v for k, v in c.items() if k != "file"} for c in results],
        "qc_ok": qc["ok"],
        "qc_warnings": qc["warnings"],
        "qc": qc,
        "render_seconds": round(time.time() - started, 1),
    }
    (out_path.parent / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    log(f"완료: {out_path} ({total_dur:.1f}s, {out_path.stat().st_size / 1e6:.1f}MB)")
    print(json.dumps({"ok": True, "output": str(out_path), "duration": round(total_dur, 2),
                      "qc_warnings": len(qc["warnings"])}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
