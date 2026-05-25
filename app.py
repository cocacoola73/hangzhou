from __future__ import annotations

import json
import os
import queue
import random
import shutil
import sqlite3
import threading
import time
import uuid
import webbrowser
from datetime import datetime
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlencode, urlparse
from urllib.request import Request, urlopen

from PIL import Image, ImageOps


ROOT = Path(__file__).resolve().parent
DB_PATH = ROOT / "event_jobs.sqlite3"
CONFIG_PATH = ROOT / "config.json"
BACKGROUNDS_PATH = ROOT / "backgrounds.json"
PRINT_TEMPLATES_PATH = ROOT / "print_templates.json"
KIOSK_SETTINGS_PATH = ROOT / "kiosk_settings.json"
RUNTIME_STATE_PATH = ROOT / "runtime_state.json"

FOLDERS = {
    "captures": ROOT / "captures",
    "selected": ROOT / "selected",
    "composites": ROOT / "composites",
    "print_ready": ROOT / "print_ready",
    "print_assets": ROOT / "print_assets",
    "videos": ROOT / "videos",
    "upload_queue": ROOT / "upload_queue",
    "logs": ROOT / "logs",
    "thumbnails": ROOT / "thumbnails",
}

IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".tif", ".tiff"}

DEFAULT_CONFIG = {
    "host": "127.0.0.1",
    "port": 8765,
    "event_prefix": "HZ",
    "print": {
        "width_px": 1800,
        "height_px": 1200,
        "background": "white",
    },
    "comfy": {
        "enabled": False,
        "server": "http://127.0.0.1:8188",
        "input_dir": "D:/ComfyUI_Portable/ComfyUI_windows_portable/ComfyUI/input",
        "output_dir": "D:/ComfyUI_Portable/ComfyUI_windows_portable/ComfyUI/output",
        "workflow": "workflows/operator_qwen_template.json",
        "background_node_id": "1",
        "person_node_id": "2",
        "save_node_id": "27",
        "timeout_seconds": 420,
        "note": "MVP keeps this disabled unless a tested ComfyUI workflow adapter is added.",
    },
    "qr": {
        "public_base_url": "http://127.0.0.1:8765",
    },
    "tokens": {
        "label": "운영 토큰",
        "total": 0,
        "used": 0,
        "source": "manual",
        "note": "Codex 대화의 실제 토큰 사용량은 로컬 앱에서 직접 읽을 수 없습니다.",
    },
}

DEFAULT_PRINT_TEMPLATES = {
    "default_template_id": "event_4x6_qr",
    "templates": [
        {
            "id": "event_4x6_qr",
            "name": "4x6 행사 로고 + QR",
            "width_px": 1200,
            "height_px": 1800,
            "background": "white",
            "fit": "cover",
            "margin_px": 0,
            "copies": 1,
            "photo_box": {"x": 48, "y": 72, "width": 930, "height": 1680},
            "overlays": [
                {
                    "id": "event_logo",
                    "label": "행사 로고",
                    "source": "print_assets/event_logo.png",
                    "box": {"x": 996, "y": 1300, "width": 180, "height": 170},
                    "fit": "contain"
                },
                {
                    "id": "download_qr",
                    "label": "다운로드 QR",
                    "source": "print_assets/download_qr.png",
                    "box": {"x": 996, "y": 1490, "width": 180, "height": 260},
                    "fit": "contain"
                }
            ],
            "enabled": True,
        },
        {
            "id": "postcard_portrait",
            "name": "4x6 세로 엽서",
            "width_px": 1200,
            "height_px": 1800,
            "background": "white",
            "fit": "contain",
            "margin_px": 0,
            "copies": 1,
            "enabled": True,
        },
    ],
}

DEFAULT_KIOSK_SETTINGS = {
    "template_id": "ko_default",
    "template_name": "Korean Default",
    "icon": "sparkles",
    "logo_path": "",
    "eyebrow": "ITDA AI PHOTO STUDIO",
    "title": "당신의 여행 장면을 만들고 있어요",
    "idle_place": "Ready",
    "idle_headline": "사진을 기다리고 있어요",
    "idle_message": "촬영이 시작되면 이 화면에 제작 과정이 나타납니다.",
    "recent_title": "방금 만들어진 여행 이미지",
    "count_today": "오늘",
    "count_making": "제작 중",
    "count_complete": "완성",
    "selected_prefix": "테크라이더 선택",
    "phase_ready": "Ready",
    "phase_photo": "사진을 AI 장면으로 바꾸는 중",
    "phase_print": "프린트할 이미지를 준비했어요",
    "phase_video": "이제 영상으로 움직일 차례",
    "phase_check": "직원이 확인 중",
    "step_photo": "촬영 사진",
    "step_print": "프린트 이미지",
    "step_video": "AI 영상",
    "recent_empty": "첫 촬영을 기다리고 있어요.",
    "status_queued_headline": "사진을 준비하고 있어요",
    "status_creating_still_headline": "AI가 여행 장면을 만들고 있어요",
    "status_print_ready_headline": "프린트할 이미지가 완성됐어요",
    "status_video_pending_headline": "이 사진을 영상으로 준비하고 있어요",
    "status_ready_for_kling_headline": "AI 영상으로 움직이는 중이에요",
    "status_done_headline": "완성됐어요",
    "status_error_headline": "직원이 확인하고 있어요",
    "status_default_headline": "여행 장면을 준비하고 있어요",
    "status_queued_message": "{place} 배경으로 사진을 정리하는 중입니다.",
    "status_creating_still_message": "{place}의 분위기에 맞춰 조명과 색감을 맞추고 있어요.",
    "status_print_ready_message": "이 이미지가 곧 인쇄되어 손에 전달됩니다.",
    "status_video_pending_message": "완성된 사진을 바탕으로 짧은 여행 영상을 만들 준비를 하고 있어요.",
    "status_ready_for_kling_message": "프린트 이미지를 영상 장면으로 확장하고 있어요.",
    "status_done_message": "당신의 AI 여행 이미지가 완성됐습니다.",
    "status_error_message": "잠시만 기다려 주세요. 직원이 작업을 확인하고 있습니다.",
    "status_default_message": "잠시만 기다려 주세요. 당신의 여행 장면을 만들고 있어요.",
}

DEFAULT_RUNTIME_STATE = {
    "selected_background_id": "Haeundae",
    "updated_at": None,
}


class AppState:
    def __init__(self) -> None:
        self.config = load_config()
        self.jobs: queue.Queue[str] = queue.Queue()
        self.worker = threading.Thread(target=self.worker_loop, daemon=True)

    def start(self) -> None:
        ensure_folders()
        init_db()
        self.worker.start()

    def worker_loop(self) -> None:
        while True:
            job_id = self.jobs.get()
            try:
                process_job(job_id, self.config)
            except Exception as exc:  # noqa: BLE001
                update_job(job_id, status="error", error_message=str(exc))
                log(f"job {job_id} failed: {exc}")
            finally:
                self.jobs.task_done()


def now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def ensure_folders() -> None:
    for folder in FOLDERS.values():
        folder.mkdir(parents=True, exist_ok=True)


def load_config() -> dict[str, Any]:
    if not CONFIG_PATH.exists():
        CONFIG_PATH.write_text(json.dumps(DEFAULT_CONFIG, indent=2), encoding="utf-8")
        return DEFAULT_CONFIG
    with CONFIG_PATH.open("r", encoding="utf-8") as fh:
        loaded = json.load(fh)
    return merge_dicts(DEFAULT_CONFIG, loaded)


def merge_dicts(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    merged = dict(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = merge_dicts(merged[key], value)
        else:
            merged[key] = value
    return merged


def db() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    with db() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS jobs (
                job_id TEXT PRIMARY KEY,
                capture_path TEXT NOT NULL,
                background_id TEXT,
                selected_path TEXT,
                composite_path TEXT,
                print_path TEXT,
                kling_task_id TEXT,
                video_path TEXT,
                cloud_url TEXT,
                qr_url TEXT,
                status TEXT NOT NULL,
                error_message TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )
        columns = {
            row["name"]
            for row in conn.execute("PRAGMA table_info(jobs)").fetchall()
        }
        if "background_id" not in columns:
            conn.execute("ALTER TABLE jobs ADD COLUMN background_id TEXT")
        if "print_template_id" not in columns:
            conn.execute("ALTER TABLE jobs ADD COLUMN print_template_id TEXT")
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS print_queue (
                queue_id INTEGER PRIMARY KEY AUTOINCREMENT,
                job_id TEXT NOT NULL,
                template_id TEXT NOT NULL,
                print_path TEXT NOT NULL,
                copies INTEGER NOT NULL DEFAULT 1,
                status TEXT NOT NULL,
                error_message TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                printed_at TEXT
            )
            """
        )


def list_captures() -> list[dict[str, Any]]:
    captures = []
    for folder in [FOLDERS["captures"]]:
        for path in folder.iterdir():
            if path.is_file() and path.suffix.lower() in IMAGE_EXTENSIONS:
                thumb = thumbnail_for(path)
                stat = path.stat()
                captures.append(
                    {
                        "name": path.name,
                        "path": str(path),
                        "url": f"/media/captures/{path.name}",
                        "thumbnail": f"/media/thumbnails/{thumb.name}",
                        "mtime": stat.st_mtime,
                        "size": stat.st_size,
                    }
                )
    captures.sort(key=lambda item: item["mtime"], reverse=True)
    return captures[:80]


def token_usage(config: dict[str, Any]) -> dict[str, Any]:
    tokens = config.get("tokens", {})
    total = int(tokens.get("total") or 0)
    used = int(tokens.get("used") or 0)
    remaining = max(total - used, 0) if total else None
    percent = round((used / total) * 100, 1) if total else None
    return {
        "label": tokens.get("label", "운영 토큰"),
        "total": total,
        "used": used,
        "remaining": remaining,
        "percent": percent,
        "source": tokens.get("source", "manual"),
        "note": tokens.get("note", ""),
    }


def load_backgrounds() -> dict[str, Any]:
    if not BACKGROUNDS_PATH.exists():
        return {"default_background_id": None, "backgrounds": []}
    with BACKGROUNDS_PATH.open("r", encoding="utf-8") as fh:
        data = json.load(fh)
    for item in data.get("backgrounds", []):
        preview = item.get("assets", {}).get("preview")
        if preview:
            item["preview_url"] = f"/asset/{preview.replace(os.sep, '/')}"
    return data


def load_print_templates() -> dict[str, Any]:
    if not PRINT_TEMPLATES_PATH.exists():
        PRINT_TEMPLATES_PATH.write_text(
            json.dumps(DEFAULT_PRINT_TEMPLATES, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        return DEFAULT_PRINT_TEMPLATES
    with PRINT_TEMPLATES_PATH.open("r", encoding="utf-8") as fh:
        data = json.load(fh)
    return merge_dicts(DEFAULT_PRINT_TEMPLATES, data)


def load_kiosk_settings() -> dict[str, Any]:
    if not KIOSK_SETTINGS_PATH.exists():
        save_kiosk_settings(DEFAULT_KIOSK_SETTINGS)
        return dict(DEFAULT_KIOSK_SETTINGS)
    with KIOSK_SETTINGS_PATH.open("r", encoding="utf-8") as fh:
        data = json.load(fh)
    return merge_dicts(DEFAULT_KIOSK_SETTINGS, data)


def save_kiosk_settings(settings: dict[str, Any]) -> dict[str, Any]:
    clean = {}
    for key, default in DEFAULT_KIOSK_SETTINGS.items():
        value = settings.get(key, default)
        clean[key] = str(value).strip() or default
    KIOSK_SETTINGS_PATH.write_text(
        json.dumps(clean, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return clean


def kiosk_templates_dir() -> Path:
    path = ROOT / "kiosk_text_templates"
    path.mkdir(parents=True, exist_ok=True)
    return path


def list_kiosk_templates() -> list[dict[str, Any]]:
    templates = []
    kiosk_templates_dir()
    for path in sorted((ROOT / "kiosk_text_templates").glob("*.json")):
        try:
            with path.open("r", encoding="utf-8") as fh:
                data = merge_dicts(DEFAULT_KIOSK_SETTINGS, json.load(fh))
            templates.append(
                {
                    "id": path.stem,
                    "name": data.get("template_name") or path.stem,
                    "icon": data.get("icon") or "",
                    "path": str(path),
                }
            )
        except Exception as exc:  # noqa: BLE001
            log(f"failed to load kiosk template {path}: {exc}")
    return templates


def load_kiosk_template(template_id: str) -> dict[str, Any]:
    safe_id = safe_template_id(template_id)
    path = kiosk_templates_dir() / f"{safe_id}.json"
    if not path.exists():
        raise FileNotFoundError(f"Kiosk template not found: {safe_id}")
    with path.open("r", encoding="utf-8") as fh:
        return merge_dicts(DEFAULT_KIOSK_SETTINGS, json.load(fh))


def save_kiosk_template(template_id: str, settings: dict[str, Any]) -> dict[str, Any]:
    safe_id = safe_template_id(template_id)
    clean = save_kiosk_settings({**settings, "template_id": safe_id})
    path = kiosk_templates_dir() / f"{safe_id}.json"
    path.write_text(
        json.dumps(clean, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return clean


def safe_template_id(template_id: str | None) -> str:
    value = (template_id or "ko_default").strip().replace(" ", "_")
    safe = "".join(ch for ch in value if ch.isalnum() or ch in {"_", "-"})
    return safe or "ko_default"


def load_runtime_state() -> dict[str, Any]:
    if not RUNTIME_STATE_PATH.exists():
        return save_runtime_state(DEFAULT_RUNTIME_STATE)
    with RUNTIME_STATE_PATH.open("r", encoding="utf-8") as fh:
        data = json.load(fh)
    return merge_dicts(DEFAULT_RUNTIME_STATE, data)


def save_runtime_state(state: dict[str, Any]) -> dict[str, Any]:
    selected_background_id = valid_background_id(state.get("selected_background_id"))
    clean = {
        "selected_background_id": selected_background_id,
        "updated_at": now_iso(),
    }
    RUNTIME_STATE_PATH.write_text(
        json.dumps(clean, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return clean


def valid_print_template_id(template_id: str | None) -> str:
    data = load_print_templates()
    templates = [item for item in data.get("templates", []) if item.get("enabled", True)]
    ids = {item["id"] for item in templates}
    selected = template_id or data.get("default_template_id")
    if selected in ids:
        return selected
    if templates:
        return templates[0]["id"]
    raise ValueError("No print template is configured")


def print_template_by_id(template_id: str | None) -> dict[str, Any]:
    selected = valid_print_template_id(template_id)
    for item in load_print_templates().get("templates", []):
        if item.get("id") == selected:
            return item
    raise ValueError(f"Print template not found: {selected}")


def valid_background_id(background_id: str | None) -> str:
    data = load_backgrounds()
    backgrounds = [item for item in data.get("backgrounds", []) if item.get("enabled", True)]
    ids = {item["id"] for item in backgrounds}
    selected = background_id or data.get("default_background_id")
    if selected in ids:
        return selected
    if backgrounds:
        return backgrounds[0]["id"]
    raise ValueError("No background is configured")


def thumbnail_for(path: Path) -> Path:
    thumb = FOLDERS["thumbnails"] / f"{path.stem}_{int(path.stat().st_mtime)}.jpg"
    if thumb.exists():
        return thumb

    for old in FOLDERS["thumbnails"].glob(f"{path.stem}_*.jpg"):
        try:
            old.unlink()
        except OSError:
            pass

    with Image.open(path) as img:
        img = ImageOps.exif_transpose(img)
        img.thumbnail((360, 240))
        canvas = Image.new("RGB", (360, 240), "white")
        x = (360 - img.width) // 2
        y = (240 - img.height) // 2
        canvas.paste(img.convert("RGB"), (x, y))
        canvas.save(thumb, quality=86)
    return thumb


def create_job(
    capture_name: str,
    config: dict[str, Any],
    background_id: str | None,
    print_template_id: str | None,
) -> dict[str, Any]:
    source = safe_media_path("captures", capture_name)
    if not source.exists():
        raise FileNotFoundError(f"Capture not found: {capture_name}")
    selected_background_id = valid_background_id(background_id)
    selected_print_template_id = valid_print_template_id(print_template_id)

    job_id = next_job_id(config.get("event_prefix", "HZ"))
    selected = FOLDERS["selected"] / f"{job_id}{source.suffix.lower()}"
    shutil.copy2(source, selected)

    qr_url = f"{config['qr']['public_base_url'].rstrip('/')}/status/{job_id}"
    created = now_iso()
    with db() as conn:
        conn.execute(
            """
            INSERT INTO jobs (
                job_id, capture_path, background_id, print_template_id, selected_path, status, qr_url, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                job_id,
                str(source),
                selected_background_id,
                selected_print_template_id,
                str(selected),
                "queued",
                qr_url,
                created,
                created,
            ),
        )
    STATE.jobs.put(job_id)
    return get_job(job_id)


def next_job_id(prefix: str) -> str:
    date_part = datetime.now().strftime("%m%d")
    with db() as conn:
        row = conn.execute(
            "SELECT COUNT(*) AS count FROM jobs WHERE job_id LIKE ?",
            (f"{prefix}_{date_part}_%",),
        ).fetchone()
    return f"{prefix}_{date_part}_{int(row['count']) + 1:04d}"


def process_job(job_id: str, config: dict[str, Any]) -> None:
    update_job(job_id, status="creating_still", error_message=None)
    job = get_job(job_id)
    selected = Path(job["selected_path"])

    composite = FOLDERS["composites"] / f"{job_id}_composite.jpg"
    if config.get("comfy", {}).get("enabled"):
        create_comfy_composite(job, composite, config)
    else:
        create_local_composite(selected, composite)
    update_job(job_id, composite_path=str(composite), status="print_ready")

    template_id = job.get("print_template_id") or valid_print_template_id(None)
    print_path = FOLDERS["print_ready"] / f"{job_id}_{template_id}_print.jpg"
    template = print_template_by_id(template_id)
    create_print_ready(composite, print_path, config, template)
    update_job(job_id, print_path=str(print_path), status="video_pending")
    enqueue_print_job(job_id, template_id, print_path, int(template.get("copies") or 1))

    # Kling integration is intentionally asynchronous and non-blocking in the MVP.
    update_job(job_id, kling_task_id=f"placeholder_{job_id}", status="ready_for_kling")


def create_comfy_composite(job: dict[str, Any], destination: Path, config: dict[str, Any]) -> None:
    comfy = config["comfy"]
    server = comfy["server"].rstrip("/")
    input_dir = Path(comfy["input_dir"])
    output_dir = Path(comfy["output_dir"])
    workflow_path = ROOT / comfy["workflow"]
    job_id = job["job_id"]

    if not workflow_path.exists():
        raise FileNotFoundError(f"ComfyUI workflow not found: {workflow_path}")
    if not input_dir.exists():
        raise FileNotFoundError(f"ComfyUI input folder not found: {input_dir}")
    if not output_dir.exists():
        raise FileNotFoundError(f"ComfyUI output folder not found: {output_dir}")

    selected_path = Path(job["selected_path"])
    background = background_for_job(job.get("background_id"))
    background_path = background_asset_path(background)

    person_name = upload_to_comfy_input(server, selected_path, f"{job_id}_person")
    background_name = upload_to_comfy_input(server, background_path, f"{job_id}_{background['id']}_background")
    prefix = f"ITDA/{job_id}_FINAL"

    prompt = build_comfy_prompt(
        workflow_path=workflow_path,
        person_image=person_name,
        background_image=background_name,
        output_prefix=prefix,
        comfy=config["comfy"],
        server=server,
    )

    prompt_id = queue_comfy_prompt(server, prompt)
    output_file = wait_for_comfy_output(server, prompt_id, output_dir, int(comfy["timeout_seconds"]))
    shutil.copy2(output_file, destination)


def background_for_job(background_id: str | None) -> dict[str, Any]:
    data = load_backgrounds()
    selected = valid_background_id(background_id)
    for item in data.get("backgrounds", []):
        if item.get("id") == selected:
            return item
    raise ValueError(f"Background not found: {selected}")


def background_asset_path(background: dict[str, Any]) -> Path:
    assets = background.get("assets", {})
    candidates = [assets.get("back"), assets.get("preview")]
    for candidate in candidates:
        if not candidate:
            continue
        path = (ROOT / candidate).resolve()
        if path.exists():
            return path
    raise FileNotFoundError(f"No back.png or preview.jpg found for {background.get('id')}")


def copy_to_comfy_input(source: Path, input_dir: Path, stem: str) -> str:
    suffix = source.suffix.lower() or ".png"
    target_name = f"{stem}{suffix}"
    target = input_dir / target_name
    shutil.copy2(source, target)
    return target_name


def upload_to_comfy_input(server: str, source: Path, stem: str) -> str:
    suffix = source.suffix.lower() or ".png"
    filename = f"{stem}{suffix}"
    boundary = f"----ITDABoundary{uuid.uuid4().hex}"
    content_type = "image/jpeg" if suffix in {".jpg", ".jpeg"} else "image/png"
    file_bytes = source.read_bytes()
    parts = [
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="image"; filename="{filename}"\r\n'
        f"Content-Type: {content_type}\r\n\r\n".encode("utf-8"),
        file_bytes,
        f"\r\n--{boundary}\r\n"
        'Content-Disposition: form-data; name="type"\r\n\r\n'
        "input\r\n".encode("utf-8"),
        f"--{boundary}\r\n"
        'Content-Disposition: form-data; name="overwrite"\r\n\r\n'
        "true\r\n".encode("utf-8"),
        f"--{boundary}--\r\n".encode("utf-8"),
    ]
    body = b"".join(parts)
    req = Request(
        f"{server}/upload/image",
        data=body,
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        method="POST",
    )
    with urlopen(req, timeout=60) as res:
        result = json.loads(res.read().decode("utf-8"))
    return result.get("name") or filename


def build_comfy_prompt(
    workflow_path: Path,
    person_image: str,
    background_image: str,
    output_prefix: str,
    comfy: dict[str, Any],
    server: str,
) -> dict[str, Any]:
    with workflow_path.open("r", encoding="utf-8") as fh:
        workflow = json.load(fh)
    workflow = json.loads(json.dumps(workflow))

    nodes = {str(node["id"]): node for node in workflow.get("nodes", [])}
    nodes[str(comfy["background_node_id"])]["widgets_values"][0] = background_image
    nodes[str(comfy["person_node_id"])]["widgets_values"][0] = person_image
    nodes[str(comfy["save_node_id"])]["widgets_values"][0] = output_prefix

    # Keep event outputs varied while preserving the workflow's proven settings.
    if "20" in nodes and nodes["20"].get("widgets_values"):
        nodes["20"]["widgets_values"][0] = random.randint(1, 2**63 - 1)

    object_info = get_comfy_object_info(server)
    return convert_ui_workflow_to_api_prompt(workflow, object_info)


def get_comfy_object_info(server: str) -> dict[str, Any]:
    with urlopen(f"{server}/object_info", timeout=20) as res:
        return json.loads(res.read().decode("utf-8"))


def convert_ui_workflow_to_api_prompt(
    workflow: dict[str, Any],
    object_info: dict[str, Any],
) -> dict[str, Any]:
    links = {link[0]: link for link in workflow.get("links", [])}
    prompt: dict[str, Any] = {}

    for node in workflow.get("nodes", []):
        node_id = str(node["id"])
        inputs: dict[str, Any] = {}
        linked_names = set()
        for input_info in node.get("inputs", []) or []:
            link_id = input_info.get("link")
            name = input_info.get("name")
            if link_id is None or name is None:
                continue
            link = links.get(link_id)
            if not link:
                continue
            inputs[name] = [str(link[1]), int(link[2])]
            linked_names.add(name)

        widget_values = list(node.get("widgets_values") or [])
        widget_index = 0
        input_order = (
            object_info.get(node.get("type"), {})
            .get("input_order", {})
        )
        ordered_names = list(input_order.get("required", [])) + list(input_order.get("optional", []))
        required_info = (
            object_info.get(node.get("type"), {})
            .get("input", {})
            .get("required", {})
        )
        optional_info = (
            object_info.get(node.get("type"), {})
            .get("input", {})
            .get("optional", {})
        )
        for name in ordered_names:
            if name in linked_names:
                continue
            if widget_index < len(widget_values):
                inputs[name] = widget_values[widget_index]
                widget_index += 1
                spec = required_info.get(name) or optional_info.get(name)
                metadata = spec[1] if isinstance(spec, list) and len(spec) > 1 else {}
                if (
                    isinstance(metadata, dict)
                    and metadata.get("control_after_generate")
                    and widget_index < len(widget_values)
                    and isinstance(widget_values[widget_index], str)
                ):
                    widget_index += 1

        for value in widget_values[widget_index:]:
            if node.get("type") == "LoadImage" and "image" not in inputs:
                inputs["image"] = value
            elif node.get("type") == "SaveImage" and "filename_prefix" not in inputs:
                inputs["filename_prefix"] = value
            elif node.get("type") == "CLIPTextEncode" and "text" not in inputs:
                inputs["text"] = value

        prompt[node_id] = {
            "class_type": node["type"],
            "inputs": inputs,
        }
    return prompt


def queue_comfy_prompt(server: str, prompt: dict[str, Any]) -> str:
    payload = json.dumps({"prompt": prompt}).encode("utf-8")
    req = Request(
        f"{server}/prompt",
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urlopen(req, timeout=30) as res:
        data = json.loads(res.read().decode("utf-8"))
    if "prompt_id" not in data:
        raise RuntimeError(f"ComfyUI did not return prompt_id: {data}")
    return data["prompt_id"]


def wait_for_comfy_output(server: str, prompt_id: str, output_dir: Path, timeout_seconds: int) -> Path:
    deadline = time.time() + timeout_seconds
    last_error = None
    while time.time() < deadline:
        try:
            with urlopen(f"{server}/history/{prompt_id}", timeout=10) as res:
                history = json.loads(res.read().decode("utf-8"))
            item = history.get(prompt_id)
            if item:
                status = item.get("status", {})
                if status.get("status_str") == "error":
                    raise RuntimeError(json.dumps(status, ensure_ascii=False))
                outputs = item.get("outputs", {})
                for output in outputs.values():
                    for image in output.get("images", []):
                        filename = image.get("filename")
                        if filename and "_FINAL" in filename:
                            path = output_dir / image.get("subfolder", "") / filename
                            if path.exists():
                                return path
                for output in outputs.values():
                    for image in output.get("images", []):
                        filename = image.get("filename")
                        if filename:
                            path = output_dir / image.get("subfolder", "") / filename
                            if path.exists():
                                return path
        except Exception as exc:  # noqa: BLE001
            last_error = exc
        time.sleep(2)
    raise TimeoutError(f"Timed out waiting for ComfyUI output. Last error: {last_error}")


def create_local_composite(source: Path, destination: Path) -> None:
    with Image.open(source) as img:
        img = ImageOps.exif_transpose(img).convert("RGB")
        img.save(destination, quality=94)


def create_print_ready(
    source: Path,
    destination: Path,
    config: dict[str, Any],
    template: dict[str, Any] | None = None,
) -> None:
    template = template or {}
    width = int(template.get("width_px") or config["print"]["width_px"])
    height = int(template.get("height_px") or config["print"]["height_px"])
    background = template.get("background") or config["print"].get("background", "white")
    fit = template.get("fit", "contain")
    margin = max(int(template.get("margin_px") or 0), 0)
    photo_box = template.get("photo_box") or {
        "x": margin,
        "y": margin,
        "width": max(width - (margin * 2), 1),
        "height": max(height - (margin * 2), 1),
    }
    with Image.open(source) as img:
        img = ImageOps.exif_transpose(img).convert("RGB")
        canvas = Image.new("RGB", (width, height), background)
        paste_image_box(canvas, img, photo_box, fit)
        for overlay in template.get("overlays", []):
            paste_template_overlay(canvas, overlay)
        canvas.save(destination, quality=95)


def paste_template_overlay(canvas: Image.Image, overlay: dict[str, Any]) -> None:
    source = overlay.get("source")
    box = overlay.get("box")
    if not source or not box:
        return
    path = template_asset_path(source)
    if not path.exists() or not path.is_file():
        log(f"print overlay missing: {source}")
        return
    with Image.open(path) as img:
        img = ImageOps.exif_transpose(img).convert("RGBA")
        paste_image_box(canvas, img, box, overlay.get("fit", "contain"))


def template_asset_path(source: str) -> Path:
    path = (ROOT / source).resolve()
    if path == ROOT.resolve() or ROOT.resolve() not in path.parents:
        raise ValueError(f"Invalid print template asset path: {source}")
    return path


def paste_image_box(canvas: Image.Image, img: Image.Image, box: dict[str, Any], fit: str) -> None:
    x = int(box.get("x", 0))
    y = int(box.get("y", 0))
    width = max(int(box.get("width", 1)), 1)
    height = max(int(box.get("height", 1)), 1)
    target_size = (width, height)
    if fit == "cover":
        placed = ImageOps.fit(img, target_size, Image.Resampling.LANCZOS, centering=(0.5, 0.5))
        canvas.paste(placed, (x, y), placed if placed.mode == "RGBA" else None)
        return

    placed = img.copy()
    placed.thumbnail(target_size, Image.Resampling.LANCZOS)
    paste_x = x + (width - placed.width) // 2
    paste_y = y + (height - placed.height) // 2
    canvas.paste(placed, (paste_x, paste_y), placed if placed.mode == "RGBA" else None)


def enqueue_print_job(job_id: str, template_id: str, print_path: Path, copies: int = 1) -> None:
    created = now_iso()
    with db() as conn:
        existing = conn.execute(
            "SELECT queue_id FROM print_queue WHERE job_id = ? AND template_id = ?",
            (job_id, template_id),
        ).fetchone()
        if existing:
            conn.execute(
                """
                UPDATE print_queue
                SET print_path = ?, copies = ?, status = 'queued', error_message = NULL, updated_at = ?, printed_at = NULL
                WHERE queue_id = ?
                """,
                (str(print_path), copies, created, existing["queue_id"]),
            )
            return
        conn.execute(
            """
            INSERT INTO print_queue (
                job_id, template_id, print_path, copies, status, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (job_id, template_id, str(print_path), copies, "queued", created, created),
        )


def list_print_queue() -> list[dict[str, Any]]:
    with db() as conn:
        rows = conn.execute(
            """
            SELECT pq.*, jobs.background_id, jobs.status AS job_status
            FROM print_queue pq
            LEFT JOIN jobs ON jobs.job_id = pq.job_id
            ORDER BY
                CASE pq.status
                    WHEN 'queued' THEN 0
                    WHEN 'printing' THEN 1
                    WHEN 'printed' THEN 2
                    WHEN 'cancelled' THEN 3
                    ELSE 4
                END,
                pq.created_at ASC
            LIMIT 120
            """
        ).fetchall()
    templates = {
        item["id"]: item
        for item in load_print_templates().get("templates", [])
    }
    items = []
    for row in rows:
        item = dict(row)
        template = templates.get(item["template_id"], {})
        item["template_name"] = template.get("name") or item["template_id"]
        items.append(item)
    return items


def update_print_queue(queue_id: int, status: str) -> dict[str, Any]:
    fields: dict[str, Any] = {"status": status, "updated_at": now_iso()}
    if status == "printed":
        fields["printed_at"] = fields["updated_at"]
    elif status == "queued":
        fields["printed_at"] = None
        fields["error_message"] = None
    clause = ", ".join(f"{key} = ?" for key in fields)
    values = list(fields.values()) + [queue_id]
    with db() as conn:
        conn.execute(f"UPDATE print_queue SET {clause} WHERE queue_id = ?", values)
        row = conn.execute("SELECT * FROM print_queue WHERE queue_id = ?", (queue_id,)).fetchone()
    if row is None:
        raise KeyError(queue_id)
    return dict(row)


def list_jobs() -> list[dict[str, Any]]:
    with db() as conn:
        rows = conn.execute("SELECT * FROM jobs ORDER BY created_at DESC LIMIT 80").fetchall()
    return [dict(row) for row in rows]


def display_payload() -> dict[str, Any]:
    jobs = list_jobs()
    current = jobs[0] if jobs else None
    recent = jobs[:6]
    runtime = load_runtime_state()
    settings = load_kiosk_settings()
    return {
        "settings": settings,
        "runtime": decorate_runtime_state(runtime),
        "current": decorate_display_job(current, settings) if current else None,
        "recent": [decorate_display_job(job, settings) for job in recent],
        "counts": {
            "today": len(jobs),
            "making": sum(1 for job in jobs if job.get("status") in {"queued", "creating_still", "print_ready", "video_pending", "ready_for_kling"}),
            "complete": sum(1 for job in jobs if job.get("status") in {"done", "ready_for_kling", "video_pending"}),
        },
        "updated_at": now_iso(),
    }


def decorate_runtime_state(runtime: dict[str, Any]) -> dict[str, Any]:
    background_id = valid_background_id(runtime.get("selected_background_id"))
    background = background_for_job(background_id)
    preview = background.get("assets", {}).get("preview")
    return {
        "selected_background_id": background_id,
        "selected_background_label": display_background_label(background_id),
        "selected_background_preview": f"/asset/{preview}" if preview else None,
        "updated_at": runtime.get("updated_at"),
    }


def decorate_display_job(job: dict[str, Any] | None, settings: dict[str, Any]) -> dict[str, Any] | None:
    if not job:
        return None
    status = job.get("status") or "queued"
    image_path, image_kind = display_image_source(job, status)
    background_id = job.get("background_id") or "Haeundae"
    phase = display_phase(status)
    return {
        "job_id": job.get("job_id"),
        "background_id": background_id,
        "background_label": display_background_label(background_id),
        "status": status,
        "phase": phase,
        "phase_label": display_phase_label(phase, settings),
        "headline": display_status_headline(status, settings),
        "message": display_status_message(status, background_id, settings),
        "image_url": media_link(image_path, image_kind),
        "print_url": media_link(job.get("print_path"), "print_ready"),
        "progress": display_status_progress(status),
        "created_at": job.get("created_at"),
    }


def display_image_source(job: dict[str, Any], status: str) -> tuple[str | None, str]:
    if status in {"print_ready", "video_pending", "ready_for_kling", "done"} and job.get("print_path"):
        return job.get("print_path"), "print_ready"
    if job.get("composite_path"):
        return job.get("composite_path"), "composites"
    if job.get("selected_path"):
        return job.get("selected_path"), "selected"
    return job.get("capture_path"), "captures"


def display_phase(status: str) -> str:
    if status in {"queued", "creating_still"}:
        return "photo"
    if status in {"print_ready", "video_pending"}:
        return "print"
    if status in {"ready_for_kling", "done"}:
        return "video"
    if status == "error":
        return "check"
    return "photo"


def display_phase_label(phase: str, settings: dict[str, Any]) -> str:
    labels = {
        "photo": settings.get("phase_photo", DEFAULT_KIOSK_SETTINGS["phase_photo"]),
        "print": settings.get("phase_print", DEFAULT_KIOSK_SETTINGS["phase_print"]),
        "video": settings.get("phase_video", DEFAULT_KIOSK_SETTINGS["phase_video"]),
        "check": settings.get("phase_check", DEFAULT_KIOSK_SETTINGS["phase_check"]),
    }
    return labels.get(phase, settings.get("phase_photo", DEFAULT_KIOSK_SETTINGS["phase_photo"]))


def display_background_label(background_id: str) -> str:
    labels = {
        "Haeundae": "해운대 백사장",
        "Gamcheon": "감천문화마을",
        "Sacheon": "사천 바다케이블카",
        "Yeojwacheon": "여좌천 벚꽃길",
        "Ganjeolgot": "간절곶 풍차",
    }
    return labels.get(background_id, background_id)


def display_status_headline(status: str, settings: dict[str, Any]) -> str:
    labels = {
        "queued": settings.get("status_queued_headline"),
        "creating_still": settings.get("status_creating_still_headline"),
        "print_ready": settings.get("status_print_ready_headline"),
        "video_pending": settings.get("status_video_pending_headline"),
        "ready_for_kling": settings.get("status_ready_for_kling_headline"),
        "done": settings.get("status_done_headline"),
        "error": settings.get("status_error_headline"),
    }
    return labels.get(status) or settings.get("status_default_headline", DEFAULT_KIOSK_SETTINGS["status_default_headline"])


def display_status_message(status: str, background_id: str, settings: dict[str, Any]) -> str:
    place = display_background_label(background_id)
    labels = {
        "queued": settings.get("status_queued_message"),
        "creating_still": settings.get("status_creating_still_message"),
        "print_ready": settings.get("status_print_ready_message"),
        "video_pending": settings.get("status_video_pending_message"),
        "ready_for_kling": settings.get("status_ready_for_kling_message"),
        "done": settings.get("status_done_message"),
        "error": settings.get("status_error_message"),
    }
    template = labels.get(status) or settings.get("status_default_message", DEFAULT_KIOSK_SETTINGS["status_default_message"])
    return template.replace("{place}", place)


def display_status_progress(status: str) -> int:
    progress = {
        "queued": 18,
        "creating_still": 52,
        "print_ready": 74,
        "video_pending": 84,
        "ready_for_kling": 92,
        "done": 100,
        "error": 35,
    }
    return progress.get(status, 40)


def get_job(job_id: str) -> dict[str, Any]:
    with db() as conn:
        row = conn.execute("SELECT * FROM jobs WHERE job_id = ?", (job_id,)).fetchone()
    if row is None:
        raise KeyError(job_id)
    return dict(row)


def update_job(job_id: str, **fields: Any) -> None:
    if not fields:
        return
    fields["updated_at"] = now_iso()
    clause = ", ".join(f"{key} = ?" for key in fields)
    values = list(fields.values()) + [job_id]
    with db() as conn:
        conn.execute(f"UPDATE jobs SET {clause} WHERE job_id = ?", values)


def safe_media_path(kind: str, name: str) -> Path:
    if kind not in FOLDERS:
        raise ValueError("Unknown media folder")
    clean_name = Path(unquote(name)).name
    path = (FOLDERS[kind] / clean_name).resolve()
    folder = FOLDERS[kind].resolve()
    if folder not in path.parents and path != folder:
        raise ValueError("Invalid path")
    return path


def log(message: str) -> None:
    line = f"{now_iso()} {message}\n"
    with (FOLDERS["logs"] / "app.log").open("a", encoding="utf-8") as fh:
        fh.write(line)


class Handler(BaseHTTPRequestHandler):
    server_version = "ITDAHangzhouMVP/0.1"

    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        if parsed.path == "/":
            return self.html(INDEX_HTML)
        if parsed.path == "/display":
            return self.html(DISPLAY_HTML)
        if parsed.path == "/api/captures":
            return self.json({"captures": list_captures()})
        if parsed.path == "/api/backgrounds":
            return self.json(load_backgrounds())
        if parsed.path == "/api/print-templates":
            return self.json(load_print_templates())
        if parsed.path == "/api/kiosk-settings":
            return self.json({"settings": load_kiosk_settings()})
        if parsed.path == "/api/kiosk-templates":
            return self.json({"templates": list_kiosk_templates()})
        if parsed.path == "/api/runtime-state":
            return self.json({"state": load_runtime_state()})
        if parsed.path == "/api/print-queue":
            return self.json({"queue": list_print_queue()})
        if parsed.path == "/api/jobs":
            return self.json({"jobs": list_jobs()})
        if parsed.path == "/api/display":
            return self.json(display_payload())
        if parsed.path == "/api/usage":
            return self.json({"usage": token_usage(STATE.config)})
        if parsed.path.startswith("/api/jobs/"):
            job_id = parsed.path.rsplit("/", 1)[-1]
            try:
                return self.json({"job": get_job(job_id)})
            except KeyError:
                return self.error(HTTPStatus.NOT_FOUND, "Job not found")
        if parsed.path.startswith("/status/"):
            job_id = parsed.path.rsplit("/", 1)[-1]
            try:
                return self.html(status_page(get_job(job_id)))
            except KeyError:
                return self.error(HTTPStatus.NOT_FOUND, "Job not found")
        if parsed.path.startswith("/media/"):
            return self.media(parsed.path)
        if parsed.path.startswith("/asset/"):
            return self.asset(parsed.path)
        return self.error(HTTPStatus.NOT_FOUND, "Not found")

    def do_POST(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        if parsed.path == "/api/jobs":
            payload = self.read_json()
            try:
                job = create_job(
                    payload["capture_name"],
                    STATE.config,
                    payload.get("background_id"),
                    payload.get("print_template_id"),
                )
            except Exception as exc:  # noqa: BLE001
                return self.error(HTTPStatus.BAD_REQUEST, str(exc))
            return self.json({"job": job}, status=HTTPStatus.CREATED)
        if parsed.path.startswith("/api/print-queue/"):
            parts = parsed.path.strip("/").split("/")
            if len(parts) != 4:
                return self.error(HTTPStatus.NOT_FOUND, "Not found")
            try:
                queue_id = int(parts[2])
            except ValueError:
                return self.error(HTTPStatus.BAD_REQUEST, "Invalid queue id")
            status_by_action = {
                "printed": "printed",
                "cancel": "cancelled",
                "retry": "queued",
            }
            if parts[3] not in status_by_action:
                return self.error(HTTPStatus.NOT_FOUND, "Not found")
            try:
                queue_item = update_print_queue(queue_id, status_by_action[parts[3]])
            except KeyError:
                return self.error(HTTPStatus.NOT_FOUND, "Queue item not found")
            return self.json({"queue_item": queue_item})
        if parsed.path == "/api/kiosk-settings":
            payload = self.read_json()
            return self.json({"settings": save_kiosk_settings(payload)})
        if parsed.path.startswith("/api/kiosk-templates/"):
            template_id = parsed.path.rsplit("/", 1)[-1]
            payload = self.read_json()
            if payload.get("action") == "load":
                settings = load_kiosk_template(template_id)
                return self.json({"settings": save_kiosk_settings(settings)})
            settings = save_kiosk_template(template_id, payload)
            return self.json({"settings": settings, "templates": list_kiosk_templates()})
        if parsed.path == "/api/runtime-state":
            payload = self.read_json()
            return self.json({"state": save_runtime_state(payload)})
        return self.error(HTTPStatus.NOT_FOUND, "Not found")

    def read_json(self) -> dict[str, Any]:
        length = int(self.headers.get("content-length", "0"))
        body = self.rfile.read(length).decode("utf-8")
        return json.loads(body or "{}")

    def html(self, body: str, status: HTTPStatus = HTTPStatus.OK) -> None:
        data = body.encode("utf-8")
        self.send_response(status)
        self.send_header("content-type", "text/html; charset=utf-8")
        self.send_header("content-length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def json(self, body: dict[str, Any], status: HTTPStatus = HTTPStatus.OK) -> None:
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("content-type", "application/json; charset=utf-8")
        self.send_header("content-length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def error(self, status: HTTPStatus, message: str) -> None:
        self.json({"error": message}, status=status)

    def media(self, request_path: str) -> None:
        parts = request_path.split("/", 3)
        if len(parts) < 4:
            return self.error(HTTPStatus.NOT_FOUND, "Missing media name")
        _, _, kind, name = parts
        try:
            path = safe_media_path(kind, name)
        except ValueError as exc:
            return self.error(HTTPStatus.BAD_REQUEST, str(exc))
        if not path.exists() or not path.is_file():
            return self.error(HTTPStatus.NOT_FOUND, "Media not found")

        content_type = "application/octet-stream"
        if path.suffix.lower() in {".jpg", ".jpeg"}:
            content_type = "image/jpeg"
        elif path.suffix.lower() == ".png":
            content_type = "image/png"
        elif path.suffix.lower() == ".webp":
            content_type = "image/webp"
        data = path.read_bytes()
        self.send_response(HTTPStatus.OK)
        self.send_header("content-type", content_type)
        self.send_header("content-length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def asset(self, request_path: str) -> None:
        rel = unquote(request_path.removeprefix("/asset/"))
        path = (ROOT / rel).resolve()
        if ROOT.resolve() not in path.parents:
            return self.error(HTTPStatus.BAD_REQUEST, "Invalid asset path")
        if not path.exists() or not path.is_file():
            return self.error(HTTPStatus.NOT_FOUND, "Asset not found")
        data = path.read_bytes()
        content_type = "application/octet-stream"
        if path.suffix.lower() in {".jpg", ".jpeg"}:
            content_type = "image/jpeg"
        elif path.suffix.lower() == ".png":
            content_type = "image/png"
        self.send_response(HTTPStatus.OK)
        self.send_header("content-type", content_type)
        self.send_header("content-length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, format: str, *args: Any) -> None:
        log(format % args)


def status_page(job: dict[str, Any]) -> str:
    video = job.get("cloud_url") or job.get("video_path")
    video_block = (
        f'<a class="download" href="{video}">Download video</a>'
        if video
        else "<p>영상은 준비 중입니다. 잠시 후 이 페이지를 새로고침해 주세요.</p>"
    )
    still = media_link(job.get("print_path"), "print_ready")
    return f"""
<!doctype html>
<html lang="ko">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{job["job_id"]}</title>
  <style>{CSS}</style>
</head>
<body class="status-page">
  <main class="status-card">
    <p class="eyebrow">ITDA Hangzhou</p>
    <h1>{job["job_id"]}</h1>
    <p class="badge">{job["status"]}</p>
    {f'<img class="status-image" src="{still}" alt="print still">' if still else ''}
    {video_block}
  </main>
</body>
</html>
"""


def media_link(path_value: str | None, kind: str) -> str | None:
    if not path_value:
        return None
    path = Path(path_value)
    return f"/media/{kind}/{path.name}"


DISPLAY_HTML = """
<!doctype html>
<html lang="ko">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>ITDA AI Photo Studio</title>
  <style>__CSS__</style>
</head>
<body class="display-body">
  <div class="display-shell">
    <header class="display-header">
      <div>
        <div id="kioskLogo" class="kiosk-logo"></div>
        <p id="kioskEyebrow" class="display-eyebrow">ITDA AI PHOTO STUDIO</p>
        <h1 id="kioskTitle">당신의 여행 장면을 만들고 있어요</h1>
      </div>
      <div class="display-counts">
        <span><em id="countTodayLabel">오늘</em><b id="countToday">0</b></span>
        <span><em id="countMakingLabel">제작 중</em><b id="countMaking">0</b></span>
        <span><em id="countCompleteLabel">완성</em><b id="countComplete">0</b></span>
      </div>
    </header>
    <main class="display-stage">
      <section class="hero-job" id="heroJob">
        <div class="hero-image-wrap">
          <div class="processing-ring"></div>
          <img id="heroImage" alt="AI photo preview">
          <div id="videoTransition" class="video-transition" aria-hidden="true">
            <span></span><span></span><span></span>
          </div>
        </div>
        <div class="hero-copy">
          <span id="heroPlace" class="place-pill">-</span>
          <div id="selectedBackgroundPreview" class="selected-background-preview"></div>
          <p id="phaseLabel" class="phase-label">AI 제작 중</p>
          <h2 id="heroHeadline">사진을 기다리고 있어요</h2>
          <p id="heroMessage">촬영이 시작되면 이 화면에 제작 과정이 나타납니다.</p>
          <div class="display-steps">
            <span data-step="photo" id="stepPhotoLabel">촬영 사진</span>
            <span data-step="print" id="stepPrintLabel">프린트 이미지</span>
            <span data-step="video" id="stepVideoLabel">AI 영상</span>
          </div>
          <div class="progress-track">
            <div id="heroProgress" class="progress-fill"></div>
          </div>
          <p id="heroJobId" class="hero-job-id">Ready</p>
        </div>
      </section>
      <aside class="recent-strip">
        <h3 id="recentTitle">방금 만들어진 여행 이미지</h3>
        <div id="recentJobs" class="recent-jobs"></div>
      </aside>
    </main>
  </div>
  <script>
    let lastJobId = null;

    async function loadDisplay() {
      const res = await fetch('/api/display');
      const data = await res.json();
      renderDisplay(data);
    }

    function renderDisplay(data) {
      document.querySelector('#countToday').textContent = data.counts?.today || 0;
      document.querySelector('#countMaking').textContent = data.counts?.making || 0;
      document.querySelector('#countComplete').textContent = data.counts?.complete || 0;
      renderKioskSettings(data.settings || {});
      ensureProgressSignals();
      renderCurrent(data.current, data.runtime || {});
      renderRecent(data.recent || []);
    }

    function renderKioskSettings(settings) {
      window.lastKioskSettings = settings;
      ensureProgressSignals();
      const logo = document.querySelector('#kioskLogo');
      if (settings.logo_path) {
        logo.innerHTML = `<img src="/asset/${settings.logo_path}" alt="">`;
      } else {
        logo.textContent = iconSymbol(settings.icon || 'sparkles');
      }
      document.querySelector('#kioskEyebrow').textContent = settings.eyebrow || 'ITDA AI PHOTO STUDIO';
      document.querySelector('#kioskTitle').textContent = settings.title || '당신의 여행 장면을 만들고 있어요';
      document.querySelector('#recentTitle').textContent = settings.recent_title || '방금 만들어진 여행 이미지';
      document.querySelector('#countTodayLabel').textContent = settings.count_today || '오늘';
      document.querySelector('#countMakingLabel').textContent = settings.count_making || '제작 중';
      document.querySelector('#countCompleteLabel').textContent = settings.count_complete || '완성';
      document.querySelector('#stepPhotoLabel').textContent = settings.step_photo || '촬영 사진';
      document.querySelector('#stepPrintLabel').textContent = settings.step_print || '프린트 이미지';
      document.querySelector('#stepVideoLabel').textContent = settings.step_video || 'AI 영상';
    }

    function iconSymbol(icon) {
      const icons = {
        sparkles: '*',
        camera: '[ ]',
        print: '#',
        video: '>>',
        busan: 'BUSAN'
      };
      return icons[icon] || icon || '*';
    }

    function ensureProgressSignals() {
      const steps = document.querySelector('.display-steps');
      if (!steps) return;
      const photo = document.querySelector('#stepPhotoLabel');
      const print = document.querySelector('#stepPrintLabel');
      const video = document.querySelector('#stepVideoLabel');
      if (!photo || !print || !video) return;
      photo.textContent = '나의사진';
      print.textContent = '여행중';
      video.textContent = '나의추억';
      if (steps.dataset.signalReady === 'true') return;
      print.insertAdjacentHTML('beforebegin', '<i data-connector="photo-print">AI 합성 중</i>');
      video.insertAdjacentHTML('beforebegin', '<i data-connector="print-video">영상 제작 중</i>');
      steps.dataset.signalReady = 'true';
    }

    function renderCurrent(job, runtime) {
      const shell = document.querySelector('#heroJob');
      if (!job) {
        document.querySelector('#heroImage').src = runtime.selected_background_preview || '';
        document.querySelector('#heroPlace').textContent = runtime.selected_background_label || window.lastKioskSettings?.idle_place || 'Ready';
        document.querySelector('#selectedBackgroundPreview').textContent = runtime.selected_background_label
          ? `${window.lastKioskSettings?.selected_prefix || '테크라이더 선택'}: ${runtime.selected_background_label}`
          : '';
        document.querySelector('#heroHeadline').textContent = window.lastKioskSettings?.idle_headline || '사진을 기다리고 있어요';
        document.querySelector('#heroMessage').textContent = window.lastKioskSettings?.idle_message || '촬영이 시작되면 이 화면에 제작 과정이 나타납니다.';
        document.querySelector('#phaseLabel').textContent = 'Ready';
        document.querySelector('#heroProgress').style.width = '0%';
        document.querySelector('#heroJobId').textContent = 'ITDA Hangzhou';
        shell.dataset.phase = 'ready';
        shell.dataset.status = 'ready';
        updateSteps('ready', 'ready');
        return;
      }
      if (lastJobId && lastJobId !== job.job_id) {
        shell.classList.remove('new-job');
        void shell.offsetWidth;
        shell.classList.add('new-job');
      }
      lastJobId = job.job_id;
      shell.dataset.phase = job.phase || 'photo';
      shell.dataset.status = job.status || 'queued';
      document.querySelector('#heroImage').src = job.image_url || '';
      document.querySelector('#heroPlace').textContent = job.background_label || job.background_id || '-';
      document.querySelector('#selectedBackgroundPreview').textContent = `${window.lastKioskSettings?.selected_prefix || '테크라이더 선택'}: ${job.background_label || job.background_id || '-'}`;
      document.querySelector('#phaseLabel').textContent = job.phase_label || 'AI 제작 중';
      document.querySelector('#heroHeadline').textContent = job.headline || 'AI가 여행 장면을 만들고 있어요';
      document.querySelector('#heroMessage').textContent = job.message || '잠시만 기다려 주세요.';
      document.querySelector('#phaseLabel').textContent = phaseCopy(job.status, job.phase_label);
      document.querySelector('#heroProgress').style.width = `${job.progress || 0}%`;
      document.querySelector('#heroJobId').textContent = job.job_id || '';
      updateSteps(job.phase || 'photo', job.status || 'queued');
    }

    function phaseCopy(status, fallback) {
      const labels = {
        queued: '나의사진 선택 완료',
        creating_still: '나의사진을 여행 장면으로 합성 중',
        print_ready: '여행중 이미지 완성',
        video_pending: '여행중 이미지 프린트 대기',
        ready_for_kling: '나의추억 영상 제작 중',
        done: '나의추억 완성',
        error: '직원 확인 중'
      };
      return labels[status] || fallback || '진행 중';
    }

    function updateSteps(phase, status) {
      const order = ['photo', 'print', 'video'];
      const currentIndex = order.indexOf(phase);
      document.querySelectorAll('.display-steps span').forEach(step => {
        const stepIndex = order.indexOf(step.dataset.step);
        step.classList.toggle('active', stepIndex === currentIndex);
        step.classList.toggle('done', currentIndex > stepIndex);
      });
      document.querySelectorAll('.display-steps i').forEach(signal => {
        signal.classList.remove('active', 'done');
      });
      const photoPrint = document.querySelector('[data-connector="photo-print"]');
      const printVideo = document.querySelector('[data-connector="print-video"]');
      if (photoPrint) {
        photoPrint.classList.toggle('active', ['queued', 'creating_still'].includes(status));
        photoPrint.classList.toggle('done', ['print_ready', 'video_pending', 'ready_for_kling', 'done'].includes(status));
      }
      if (printVideo) {
        printVideo.classList.toggle('active', ['video_pending', 'ready_for_kling'].includes(status));
        printVideo.classList.toggle('done', status === 'done');
      }
    }

    function renderRecent(items) {
      const target = document.querySelector('#recentJobs');
      const visible = items.slice(0, 5);
      if (!visible.length) {
        target.innerHTML = `<p class="display-empty">${window.lastKioskSettings?.recent_empty || '첫 촬영을 기다리고 있어요.'}</p>`;
        return;
      }
      target.innerHTML = visible.map(item => `
        <article class="recent-card">
          <img src="${item.image_url || ''}" alt="${item.job_id || ''}">
          <div>
            <strong>${item.background_label || item.background_id || '-'}</strong>
            <span>${item.headline || ''}</span>
          </div>
        </article>
      `).join('');
    }

    loadDisplay();
    setInterval(loadDisplay, 3000);
  </script>
</body>
</html>
""".replace("__CSS__", "")


INDEX_HTML = """
<!doctype html>
<html lang="ko">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>ITDA Tech Rider</title>
  <style>__CSS__</style>
</head>
<body>
  <header>
    <div>
      <p class="eyebrow">ITDA Hangzhou 2026</p>
      <h1>Tech Rider</h1>
    </div>
    <div class="topbar">
      <div id="usagePanel" class="usage-panel" title="config.json의 tokens 값을 표시합니다.">
        <span class="usage-label">운영 토큰</span>
        <strong id="usageUsed">0</strong>
        <span class="usage-divider">/</span>
        <span id="usageTotal">0</span>
        <span class="usage-remaining">남은량 <b id="usageRemaining">-</b></span>
      </div>
      <button id="refreshBtn">새로고침</button>
    </div>
  </header>
  <div class="tech-layout">
    <aside class="tech-sidebar">
      <button class="nav-item active" data-panel-toggle="background-panel">배경 선택</button>
      <button class="nav-item active" data-panel-toggle="capture-panel">촬영 사진</button>
      <button class="nav-item active" data-panel-toggle="job-panel">진행 상태</button>
      <button class="nav-item" data-panel-toggle="kiosk-editor-panel">키오스크 편집</button>
      <button class="nav-item" data-panel-toggle="api-apply-panel">Kling API</button>
      <button class="nav-item" data-panel-toggle="print-fixed-panel">프린트 규격</button>
      <button class="nav-item" data-panel-toggle="print-queue-panel">프린트 대기열</button>
    </aside>
    <main class="tech-main">
    <section class="background-panel tech-panel">
      <div class="section-title">
        <div>
          <h2>촬영 전 배경 선택</h2>
          <p class="section-note">선택한 배경은 다음 사진 작업에 저장됩니다.</p>
        </div>
        <span id="selectedBackgroundLabel">-</span>
      </div>
      <div id="backgrounds" class="background-grid"></div>
    </section>
    <section class="kiosk-editor-panel tech-panel hidden-panel">
      <div class="section-title">
        <div>
          <h2>키오스크 텍스트 편집기</h2>
          <p class="section-note">키오스크의 모든 문구를 언어 템플릿으로 저장하고 불러옵니다.</p>
        </div>
        <span id="kioskTemplateLabel">ko_default</span>
      </div>
      <div class="kiosk-form">
        <label>템플릿 ID <input id="kioskTemplateIdInput" type="text"></label>
        <label>템플릿 이름 <input id="kioskTemplateNameInput" type="text"></label>
        <label>아이콘 <input id="kioskIconInput" type="text" placeholder="sparkles / camera / print / video"></label>
        <label>로고/이미지 경로 <input id="kioskLogoPathInput" type="text" placeholder="예: print_assets/event_logo.png"></label>
        <label>상단 작은 제목 <input id="kioskEyebrowInput" type="text"></label>
        <label>메인 제목 <input id="kioskTitleInput" type="text"></label>
        <label>대기 장소 표시 <input id="kioskIdlePlaceInput" type="text"></label>
        <label>대기 상태 제목 <input id="kioskIdleHeadlineInput" type="text"></label>
        <label>대기 상태 안내 <input id="kioskIdleMessageInput" type="text"></label>
        <label>최근 작업 제목 <input id="kioskRecentTitleInput" type="text"></label>
        <label>카운터: 오늘 <input id="kioskCountTodayInput" type="text"></label>
        <label>카운터: 제작 중 <input id="kioskCountMakingInput" type="text"></label>
        <label>카운터: 완성 <input id="kioskCountCompleteInput" type="text"></label>
        <label>선택 배경 접두어 <input id="kioskSelectedPrefixInput" type="text"></label>
        <label>단계: 촬영 <input id="kioskStepPhotoInput" type="text"></label>
        <label>단계: 프린트 <input id="kioskStepPrintInput" type="text"></label>
        <label>단계: 영상 <input id="kioskStepVideoInput" type="text"></label>
        <label>문구 없음 <input id="kioskRecentEmptyInput" type="text"></label>
        <details class="kiosk-details">
          <summary>진행 상태 문구 편집</summary>
          <div class="kiosk-form nested">
            <label>접수 제목 <input id="statusQueuedHeadlineInput" type="text"></label>
            <label>AI 생성 제목 <input id="statusCreatingHeadlineInput" type="text"></label>
            <label>프린트 제목 <input id="statusPrintHeadlineInput" type="text"></label>
            <label>영상 대기 제목 <input id="statusVideoPendingHeadlineInput" type="text"></label>
            <label>영상 생성 제목 <input id="statusReadyVideoHeadlineInput" type="text"></label>
            <label>완성 제목 <input id="statusDoneHeadlineInput" type="text"></label>
            <label>오류 제목 <input id="statusErrorHeadlineInput" type="text"></label>
            <label>접수 안내 <input id="statusQueuedMessageInput" type="text"></label>
            <label>AI 생성 안내 <input id="statusCreatingMessageInput" type="text"></label>
            <label>프린트 안내 <input id="statusPrintMessageInput" type="text"></label>
            <label>영상 대기 안내 <input id="statusVideoPendingMessageInput" type="text"></label>
            <label>영상 생성 안내 <input id="statusReadyVideoMessageInput" type="text"></label>
            <label>완성 안내 <input id="statusDoneMessageInput" type="text"></label>
            <label>오류 안내 <input id="statusErrorMessageInput" type="text"></label>
          </div>
        </details>
        <div class="kiosk-template-actions">
          <button id="saveKioskSettingsBtn">현재 문구 적용</button>
          <button id="saveKioskTemplateBtn" class="secondary">템플릿으로 저장</button>
          <select id="kioskTemplateSelect"></select>
          <button id="loadKioskTemplateBtn" class="secondary">템플릿 불러오기</button>
        </div>
      </div>
    </section>
    <section class="api-apply-panel tech-panel hidden-panel">
      <div class="section-title">
        <div>
          <h2>Kling API 적용</h2>
          <p class="section-note">아직 실제 호출은 하지 않고, API 연결 메뉴와 생성 비용 계산기만 준비합니다.</p>
        </div>
        <span>Cost</span>
      </div>
      <div class="api-layout">
        <div class="api-card">
          <div class="api-card-title">
            <strong>Resource Package</strong>
            <small>구매 후보</small>
          </div>
          <div class="api-package-grid">
            <label>패키지 금액
              <select id="klingPackageInput">
                <option value="9.8:100">Trial $9.8 / 100 units</option>
                <option value="98:1000" selected>Trial $98 / 1000 units</option>
                <option value="11:11">Trial $11 / 11 units</option>
              </select>
            </label>
            <label>보유 units
              <input id="klingUnitsInput" type="number" min="1" step="1" value="1000">
            </label>
            <label>패키지 가격($)
              <input id="klingPriceInput" type="number" min="0" step="0.01" value="98">
            </label>
            <label>유효기간
              <input id="klingValidInput" type="text" value="30일">
            </label>
          </div>
          <div class="api-note">
            $98 패키지는 1000 units, 30일, 동시 5개 작업 기준으로 잡았습니다.
          </div>
        </div>
        <div class="api-card">
          <div class="api-card-title">
            <strong>Generation Settings</strong>
            <small>모델별 비용 옵션</small>
          </div>
          <div class="api-options-grid">
            <label>모델
              <select id="klingModelInput">
                <option value="v25">Kling 2.5 Turbo</option>
                <option value="v26">Kling 2.6 Std/Pro</option>
                <option value="o1">Kling O1</option>
                <option value="v30" selected>Kling 3.0</option>
              </select>
            </label>
            <label>생성 방식
              <select id="klingTaskInput">
                <option>Text to Video</option>
                <option>Image to Video</option>
                <option>Multi-Image to Video</option>
                <option>Video Extension</option>
                <option>Lip Sync</option>
              </select>
            </label>
            <label>길이(초)
              <input id="klingDurationInput" type="number" min="3" max="15" step="1" value="5">
            </label>
            <label>해상도
              <select id="klingResolutionInput">
                <option value="720">720p</option>
                <option value="1080" selected>1080p</option>
              </select>
            </label>
            <label>품질 모드
              <select id="klingQualityInput">
                <option value="std">Standard</option>
                <option value="pro" selected>Professional</option>
              </select>
            </label>
            <label>화면 비율
              <select id="klingRatioInput">
                <option>9:16</option>
                <option selected>16:9</option>
                <option>1:1</option>
              </select>
            </label>
          </div>
          <div class="api-toggle-row">
            <label><input id="klingAudioInput" type="checkbox" checked> 네이티브 오디오</label>
            <label><input id="klingVoiceInput" type="checkbox"> 보이스 컨트롤</label>
            <label><input id="klingMultishotInput" type="checkbox"> 멀티샷</label>
          </div>
        </div>
        <div class="api-card api-calculator-card">
          <div class="api-card-title">
            <strong>비용 계산기</strong>
            <small>생성 전 예상치</small>
          </div>
          <div class="cost-summary">
            <div>
              <span>1회 예상 소모</span>
              <strong id="klingCostUnits">0 units</strong>
            </div>
            <div>
              <span>1회 예상 비용</span>
              <strong id="klingCostUsd">$0.00</strong>
            </div>
            <div>
              <span>보유 units 예상 생성</span>
              <strong id="klingRunCount">0회</strong>
            </div>
          </div>
          <div class="api-rate-editor">
            <label>초당 units
              <input id="klingRateInput" type="number" min="0.1" step="0.1" value="12">
            </label>
            <label>추가 units
              <input id="klingExtraInput" type="number" min="0" step="1" value="0">
            </label>
          </div>
          <div class="cost-meter">
            <div id="klingCostMeter"></div>
          </div>
          <p id="klingCostMemo" class="api-note">Kling 3.0 1080p 네이티브 오디오 기준: 12 units/sec.</p>
        </div>
        <div class="api-card api-wide-card">
          <div class="api-card-title">
            <strong>프롬프트 메뉴 초안</strong>
            <small>다음 구현 예정</small>
          </div>
          <div class="prompt-planner-grid">
            <label>기본 프롬프트
              <textarea placeholder="장면, 인물, 동작, 카메라 움직임을 입력"></textarea>
            </label>
            <label>네거티브 프롬프트
              <textarea placeholder="피해야 할 요소 입력"></textarea>
            </label>
            <label>멀티샷 구성
              <textarea placeholder="Shot 1, Shot 2, Shot 3..."></textarea>
            </label>
          </div>
        </div>
      </div>
    </section>
    <section class="print-fixed-panel tech-panel hidden-panel">
      <div class="section-title">
        <div>
          <h2>프린트 규격</h2>
          <p class="section-note">이번 행사는 4x6 세로 출력으로 고정됩니다.</p>
        </div>
        <span>4x6 세로</span>
      </div>
      <div class="fixed-print-card">
        <strong>자동 적용</strong>
        <span>1200 x 1800 px · QR 포함 · 1매</span>
      </div>
    </section>
    <section class="capture-panel tech-panel">
      <div class="section-title">
        <h2>최근 촬영 사진</h2>
        <span id="captureCount">0</span>
      </div>
      <div id="captures" class="capture-grid"></div>
    </section>
    <section class="job-panel tech-panel">
      <div class="section-title">
        <h2>진행 상태</h2>
        <span id="jobCount">0</span>
      </div>
      <div id="jobs" class="job-list"></div>
    </section>
    <section class="print-queue-panel tech-panel hidden-panel">
      <div class="section-title">
        <h2>프린트 대기열</h2>
        <span id="printQueueCount">0</span>
      </div>
      <div id="printQueue" class="print-queue-list"></div>
    </section>
    </main>
  </div>
  <script>
    let selectedBackgroundId = null;
    let kioskSettings = {};

    async function loadAll() {
      const [backgroundsRes, kioskRes, templateRes, capturesRes, jobsRes, queueRes, usageRes] = await Promise.all([
        fetch('/api/backgrounds'),
        fetch('/api/kiosk-settings'),
        fetch('/api/kiosk-templates'),
        fetch('/api/captures'),
        fetch('/api/jobs'),
        fetch('/api/print-queue'),
        fetch('/api/usage')
      ]);
      const backgrounds = await backgroundsRes.json();
      const kiosk = await kioskRes.json();
      const kioskTemplates = await templateRes.json();
      const captures = await capturesRes.json();
      const jobs = await jobsRes.json();
      const queue = await queueRes.json();
      const usage = await usageRes.json();
      renderBackgrounds(backgrounds);
      renderKioskForm(kiosk.settings || {});
      renderKioskTemplates(kioskTemplates.templates || []);
      renderCaptures(captures.captures || []);
      renderJobs(jobs.jobs || []);
      renderPrintQueue(queue.queue || []);
      renderUsage(usage.usage || {});
    }

    function setupPanelToggles() {
      document.querySelectorAll('[data-panel-toggle]').forEach(button => {
        button.addEventListener('click', () => {
          const panelName = button.dataset.panelToggle;
          const panel = document.querySelector(`.${panelName}`);
          if (!panel) return;
          const willHide = !panel.classList.contains('hidden-panel');
          panel.classList.toggle('hidden-panel', willHide);
          button.classList.toggle('active', !willHide);
          if (!willHide) {
            panel.classList.remove('panel-collapsed');
            const collapseBtn = panel.querySelector('.panel-collapse-btn');
            if (collapseBtn) collapseBtn.textContent = '접기';
            panel.scrollIntoView({ behavior: 'smooth', block: 'start' });
          }
        });
      });
    }

    function setupPanelDropdowns() {
      const defaultCollapsed = new Set([
        'kiosk-editor-panel',
        'api-apply-panel',
        'print-fixed-panel',
        'print-queue-panel'
      ]);
      document.querySelectorAll('.tech-main .tech-panel').forEach(panel => {
        const sectionTitle = panel.querySelector('.section-title');
        if (!sectionTitle) return;
        if (!panel.querySelector('.panel-body')) {
          const body = document.createElement('div');
          body.className = 'panel-body';
          const movable = Array.from(panel.children).filter(node => node !== sectionTitle);
          movable.forEach(node => body.appendChild(node));
          panel.appendChild(body);
        }
        let btn = sectionTitle.querySelector('.panel-collapse-btn');
        if (!btn) {
          btn = document.createElement('button');
          btn.type = 'button';
          btn.className = 'panel-collapse-btn';
          sectionTitle.appendChild(btn);
        }
        const isDefaultClosed = Array.from(panel.classList).some(name => defaultCollapsed.has(name));
        if (isDefaultClosed) panel.classList.add('panel-collapsed');
        btn.textContent = panel.classList.contains('panel-collapsed') ? '펼치기' : '접기';
        btn.addEventListener('click', () => {
          panel.classList.toggle('panel-collapsed');
          btn.textContent = panel.classList.contains('panel-collapsed') ? '펼치기' : '접기';
        });
      });
    }

    function renderBackgrounds(data) {
      const items = (data.backgrounds || []).filter(item => item.enabled !== false);
      if (!selectedBackgroundId) {
        selectedBackgroundId = data.default_background_id || (items[0] && items[0].id) || null;
      }
      const current = items.find(item => item.id === selectedBackgroundId) || items[0];
      if (current) selectedBackgroundId = current.id;
      document.querySelector('#selectedBackgroundLabel').textContent = current ? current.id : '-';
      const target = document.querySelector('#backgrounds');
      if (!items.length) {
        target.innerHTML = '<p class="empty">등록된 배경이 없습니다.</p>';
        return;
      }
      target.innerHTML = items.map(item => `
        <button class="background-card ${item.id === selectedBackgroundId ? 'active' : ''}" data-background="${item.id}">
          <img src="${item.preview_url}" alt="${item.id}">
          <span>${item.id}</span>
          <small>${item.title_en || ''}</small>
        </button>
      `).join('');
      target.querySelectorAll('button[data-background]').forEach(button => {
        button.addEventListener('click', () => {
          selectedBackgroundId = button.dataset.background;
          renderBackgrounds(data);
          saveRuntimeBackground(selectedBackgroundId);
        });
      });
    }

    async function saveRuntimeBackground(backgroundId) {
      await fetch('/api/runtime-state', {
        method: 'POST',
        headers: { 'content-type': 'application/json' },
        body: JSON.stringify({ selected_background_id: backgroundId })
      });
    }

    function renderKioskForm(settings) {
      kioskSettings = settings;
      document.querySelector('#kioskTemplateLabel').textContent = settings.template_id || 'ko_default';
      document.querySelector('#kioskTemplateIdInput').value = settings.template_id || '';
      document.querySelector('#kioskTemplateNameInput').value = settings.template_name || '';
      document.querySelector('#kioskIconInput').value = settings.icon || '';
      document.querySelector('#kioskLogoPathInput').value = settings.logo_path || '';
      document.querySelector('#kioskEyebrowInput').value = settings.eyebrow || '';
      document.querySelector('#kioskTitleInput').value = settings.title || '';
      document.querySelector('#kioskIdlePlaceInput').value = settings.idle_place || '';
      document.querySelector('#kioskIdleHeadlineInput').value = settings.idle_headline || '';
      document.querySelector('#kioskIdleMessageInput').value = settings.idle_message || '';
      document.querySelector('#kioskRecentTitleInput').value = settings.recent_title || '';
      document.querySelector('#kioskCountTodayInput').value = settings.count_today || '';
      document.querySelector('#kioskCountMakingInput').value = settings.count_making || '';
      document.querySelector('#kioskCountCompleteInput').value = settings.count_complete || '';
      document.querySelector('#kioskSelectedPrefixInput').value = settings.selected_prefix || '';
      document.querySelector('#kioskStepPhotoInput').value = settings.step_photo || '';
      document.querySelector('#kioskStepPrintInput').value = settings.step_print || '';
      document.querySelector('#kioskStepVideoInput').value = settings.step_video || '';
      document.querySelector('#kioskRecentEmptyInput').value = settings.recent_empty || '';
      document.querySelector('#statusQueuedHeadlineInput').value = settings.status_queued_headline || '';
      document.querySelector('#statusCreatingHeadlineInput').value = settings.status_creating_still_headline || '';
      document.querySelector('#statusPrintHeadlineInput').value = settings.status_print_ready_headline || '';
      document.querySelector('#statusVideoPendingHeadlineInput').value = settings.status_video_pending_headline || '';
      document.querySelector('#statusReadyVideoHeadlineInput').value = settings.status_ready_for_kling_headline || '';
      document.querySelector('#statusDoneHeadlineInput').value = settings.status_done_headline || '';
      document.querySelector('#statusErrorHeadlineInput').value = settings.status_error_headline || '';
      document.querySelector('#statusQueuedMessageInput').value = settings.status_queued_message || '';
      document.querySelector('#statusCreatingMessageInput').value = settings.status_creating_still_message || '';
      document.querySelector('#statusPrintMessageInput').value = settings.status_print_ready_message || '';
      document.querySelector('#statusVideoPendingMessageInput').value = settings.status_video_pending_message || '';
      document.querySelector('#statusReadyVideoMessageInput').value = settings.status_ready_for_kling_message || '';
      document.querySelector('#statusDoneMessageInput').value = settings.status_done_message || '';
      document.querySelector('#statusErrorMessageInput').value = settings.status_error_message || '';
    }

    function renderKioskTemplates(templates) {
      const select = document.querySelector('#kioskTemplateSelect');
      if (!templates.length) {
        select.innerHTML = '<option value="">저장된 템플릿 없음</option>';
        return;
      }
      select.innerHTML = templates.map(item => `
        <option value="${item.id}">${item.name || item.id}</option>
      `).join('');
    }

    function renderUsage(usage) {
      document.querySelector('.usage-label').textContent = usage.label || '운영 토큰';
      document.querySelector('#usageUsed').textContent = formatNumber(usage.used || 0);
      document.querySelector('#usageTotal').textContent = usage.total ? formatNumber(usage.total) : '미설정';
      document.querySelector('#usageRemaining').textContent = usage.remaining === null || usage.remaining === undefined
        ? '-'
        : formatNumber(usage.remaining);
      const panel = document.querySelector('#usagePanel');
      panel.style.setProperty('--usage-percent', `${usage.percent || 0}%`);
      panel.title = usage.note || 'config.json의 tokens 값을 표시합니다.';
    }

    function formatNumber(value) {
      return new Intl.NumberFormat('ko-KR').format(value);
    }

    function renderCaptures(items) {
      document.querySelector('#captureCount').textContent = items.length;
      const target = document.querySelector('#captures');
      if (!items.length) {
        target.innerHTML = '<p class="empty">EOS Utility 저장 폴더에 사진이 들어오면 여기에 표시됩니다.</p>';
        return;
      }
      target.innerHTML = items.map(item => `
        <article class="capture-card">
          <img src="${item.thumbnail}" alt="${item.name}">
          <div class="capture-meta">
            <strong title="${item.name}">${item.name}</strong>
            <button data-capture="${item.name}">이 배경으로 선택</button>
          </div>
        </article>
      `).join('');
      target.querySelectorAll('button[data-capture]').forEach(button => {
        button.addEventListener('click', () => createJob(button.dataset.capture));
      });
    }

    function renderJobs(items) {
      document.querySelector('#jobCount').textContent = items.length;
      const target = document.querySelector('#jobs');
      if (!items.length) {
        target.innerHTML = '<p class="empty">선택된 사진이 아직 없습니다.</p>';
        return;
      }
      target.innerHTML = items.map(job => {
        const printUrl = job.print_path ? `/media/print_ready/${job.print_path.split(/[\\\\/]/).pop()}` : '';
        return `
          <article class="job-row">
            <div>
                <strong>${job.job_id}</strong>
              <p>프린트: ${job.print_template_id || '-'}</p>
              <p>${job.background_id || '-'} · ${job.status}${job.error_message ? ' · ' + job.error_message : ''}</p>
            </div>
            <div class="job-actions">
              ${printUrl ? `<a href="${printUrl}" target="_blank">인쇄 이미지</a>` : ''}
              <a href="/status/${job.job_id}" target="_blank">QR 페이지</a>
            </div>
          </article>
        `;
      }).join('');
    }

    function renderPrintQueue(items) {
      document.querySelector('#printQueueCount').textContent = items.filter(item => item.status === 'queued').length;
      const target = document.querySelector('#printQueue');
      if (!items.length) {
        target.innerHTML = '<p class="empty">아직 프린트 대기 항목이 없습니다.</p>';
        return;
      }
      target.innerHTML = items.map(item => {
        const printUrl = item.print_path ? `/media/print_ready/${item.print_path.split(/[\\\\/]/).pop()}` : '';
        const statusLabel = printQueueStatusLabel(item.status);
        return `
          <article class="print-queue-row ${item.status}">
            <div class="print-queue-main">
              <strong>${item.job_id}</strong>
              <p>${item.template_name || item.template_id} · ${item.copies || 1}매 · ${statusLabel}</p>
            </div>
            <div class="job-actions">
              ${printUrl ? `<a href="${printUrl}" target="_blank">이미지 열기</a>` : ''}
              ${item.status === 'queued' ? `<button data-queue-action="printed" data-queue-id="${item.queue_id}">출력 완료</button>` : ''}
              ${item.status === 'queued' ? `<button class="secondary" data-queue-action="cancel" data-queue-id="${item.queue_id}">취소</button>` : ''}
              ${item.status !== 'queued' ? `<button class="secondary" data-queue-action="retry" data-queue-id="${item.queue_id}">다시 대기</button>` : ''}
            </div>
          </article>
        `;
      }).join('');
      target.querySelectorAll('button[data-queue-action]').forEach(button => {
        button.addEventListener('click', () => updatePrintQueue(button.dataset.queueId, button.dataset.queueAction));
      });
    }

    function printQueueStatusLabel(status) {
      const labels = {
        queued: '대기',
        printed: '완료',
        cancelled: '취소',
        printing: '출력 중'
      };
      return labels[status] || status;
    }

    async function createJob(captureName) {
      if (!selectedBackgroundId) {
        alert('먼저 배경을 선택해 주세요.');
        return;
      }
      const res = await fetch('/api/jobs', {
        method: 'POST',
        headers: { 'content-type': 'application/json' },
        body: JSON.stringify({
          capture_name: captureName,
          background_id: selectedBackgroundId
        })
      });
      if (!res.ok) {
        const err = await res.json();
        alert(err.error || '작업 생성 실패');
      }
      await loadAll();
    }

    async function saveKioskSettings() {
      const payload = collectKioskForm();
      const res = await fetch('/api/kiosk-settings', {
        method: 'POST',
        headers: { 'content-type': 'application/json' },
        body: JSON.stringify(payload)
      });
      if (!res.ok) {
        const err = await res.json();
        alert(err.error || '키오스크 문구 저장 실패');
        return;
      }
      const data = await res.json();
      renderKioskForm(data.settings || {});
      alert('키오스크 문구를 저장했습니다.');
    }

    function collectKioskForm() {
      return {
        ...kioskSettings,
        template_id: document.querySelector('#kioskTemplateIdInput').value,
        template_name: document.querySelector('#kioskTemplateNameInput').value,
        icon: document.querySelector('#kioskIconInput').value,
        logo_path: document.querySelector('#kioskLogoPathInput').value,
        eyebrow: document.querySelector('#kioskEyebrowInput').value,
        title: document.querySelector('#kioskTitleInput').value,
        idle_place: document.querySelector('#kioskIdlePlaceInput').value,
        idle_headline: document.querySelector('#kioskIdleHeadlineInput').value,
        idle_message: document.querySelector('#kioskIdleMessageInput').value,
        recent_title: document.querySelector('#kioskRecentTitleInput').value,
        count_today: document.querySelector('#kioskCountTodayInput').value,
        count_making: document.querySelector('#kioskCountMakingInput').value,
        count_complete: document.querySelector('#kioskCountCompleteInput').value,
        selected_prefix: document.querySelector('#kioskSelectedPrefixInput').value,
        step_photo: document.querySelector('#kioskStepPhotoInput').value,
        step_print: document.querySelector('#kioskStepPrintInput').value,
        step_video: document.querySelector('#kioskStepVideoInput').value,
        recent_empty: document.querySelector('#kioskRecentEmptyInput').value,
        status_queued_headline: document.querySelector('#statusQueuedHeadlineInput').value,
        status_creating_still_headline: document.querySelector('#statusCreatingHeadlineInput').value,
        status_print_ready_headline: document.querySelector('#statusPrintHeadlineInput').value,
        status_video_pending_headline: document.querySelector('#statusVideoPendingHeadlineInput').value,
        status_ready_for_kling_headline: document.querySelector('#statusReadyVideoHeadlineInput').value,
        status_done_headline: document.querySelector('#statusDoneHeadlineInput').value,
        status_error_headline: document.querySelector('#statusErrorHeadlineInput').value,
        status_queued_message: document.querySelector('#statusQueuedMessageInput').value,
        status_creating_still_message: document.querySelector('#statusCreatingMessageInput').value,
        status_print_ready_message: document.querySelector('#statusPrintMessageInput').value,
        status_video_pending_message: document.querySelector('#statusVideoPendingMessageInput').value,
        status_ready_for_kling_message: document.querySelector('#statusReadyVideoMessageInput').value,
        status_done_message: document.querySelector('#statusDoneMessageInput').value,
        status_error_message: document.querySelector('#statusErrorMessageInput').value
      };
    }

    async function saveKioskTemplate() {
      const payload = collectKioskForm();
      const templateId = payload.template_id || 'ko_default';
      const res = await fetch(`/api/kiosk-templates/${encodeURIComponent(templateId)}`, {
        method: 'POST',
        headers: { 'content-type': 'application/json' },
        body: JSON.stringify(payload)
      });
      if (!res.ok) {
        const err = await res.json();
        alert(err.error || '템플릿 저장 실패');
        return;
      }
      const data = await res.json();
      renderKioskForm(data.settings || {});
      renderKioskTemplates(data.templates || []);
      alert('키오스크 템플릿을 저장했습니다.');
    }

    async function loadKioskTemplate() {
      const templateId = document.querySelector('#kioskTemplateSelect').value;
      if (!templateId) return;
      const res = await fetch(`/api/kiosk-templates/${encodeURIComponent(templateId)}`, {
        method: 'POST',
        headers: { 'content-type': 'application/json' },
        body: JSON.stringify({ action: 'load' })
      });
      if (!res.ok) {
        const err = await res.json();
        alert(err.error || '템플릿 불러오기 실패');
        return;
      }
      const data = await res.json();
      renderKioskForm(data.settings || {});
      alert('키오스크 템플릿을 적용했습니다.');
    }

    async function updatePrintQueue(queueId, action) {
      const res = await fetch(`/api/print-queue/${queueId}/${action}`, { method: 'POST' });
      if (!res.ok) {
        const err = await res.json();
        alert(err.error || '프린트 대기열 변경 실패');
      }
      await loadAll();
    }

    function applyKlingPackage() {
      const value = document.querySelector('#klingPackageInput').value;
      const [price, units] = value.split(':').map(Number);
      document.querySelector('#klingPriceInput').value = price || 98;
      document.querySelector('#klingUnitsInput').value = units || 1000;
      document.querySelector('#klingValidInput').value = value === '11:11' ? '180일' : '30일';
      updateKlingCalculator();
    }

    function updateKlingRateFromModel() {
      const model = document.querySelector('#klingModelInput').value;
      const quality = document.querySelector('#klingQualityInput').value;
      const resolution = document.querySelector('#klingResolutionInput').value;
      const audio = document.querySelector('#klingAudioInput').checked;
      const voice = document.querySelector('#klingVoiceInput').checked;
      const duration = Number(document.querySelector('#klingDurationInput').value || 0);
      let rate = 2;
      let extra = 0;
      let memo = 'Kling 2.5 Turbo 기본 초안 기준: 2 units/sec.';

      if (model === 'v25') {
        rate = quality === 'pro' ? 7 : 2;
        memo = quality === 'pro'
          ? 'Kling 2.5 Turbo Professional 기준: 7 units/sec.'
          : 'Kling 2.5 Turbo Standard 기준: 2 units/sec.';
      } else if (model === 'v26') {
        rate = quality === 'pro' ? 7 : 4;
        if (audio) rate += 2;
        memo = audio
          ? 'Kling 2.6 오디오 사용 추정치입니다. 실제 차감은 구매 콘솔 기준으로 확인합니다.'
          : 'Kling 2.6 영상 생성 추정치입니다.';
      } else if (model === 'o1') {
        rate = quality === 'pro' ? 10 : 8;
        memo = 'Kling O1은 고급 멀티모달 모델로 보수적인 추정 단가를 적용했습니다.';
      } else {
        if (audio) {
          rate = resolution === '1080' ? 12 : 9;
          memo = `Kling 3.0 ${resolution}p 네이티브 오디오 기준: ${rate} units/sec.`;
        } else {
          rate = resolution === '1080' ? 8 : 6;
          memo = `Kling 3.0 ${resolution}p 무음 기준: ${rate} units/sec.`;
        }
        if (voice) {
          extra += duration * 2;
          memo += ' 보이스 컨트롤은 2 units/sec를 추가했습니다.';
        }
      }

      document.querySelector('#klingRateInput').value = rate;
      document.querySelector('#klingExtraInput').value = Math.round(extra);
      document.querySelector('#klingCostMemo').textContent = memo;
      updateKlingCalculator();
    }

    function updateKlingCalculator() {
      const units = Number(document.querySelector('#klingUnitsInput').value || 0);
      const price = Number(document.querySelector('#klingPriceInput').value || 0);
      const duration = Number(document.querySelector('#klingDurationInput').value || 0);
      const rate = Number(document.querySelector('#klingRateInput').value || 0);
      const extra = Number(document.querySelector('#klingExtraInput').value || 0);
      const perUnitUsd = units > 0 ? price / units : 0;
      const costUnits = Math.max((duration * rate) + extra, 0);
      const costUsd = costUnits * perUnitUsd;
      const runCount = costUnits > 0 ? Math.floor(units / costUnits) : 0;
      const percent = units > 0 ? Math.min((costUnits / units) * 100, 100) : 0;

      document.querySelector('#klingCostUnits').textContent = `${formatNumber(Math.round(costUnits * 10) / 10)} units`;
      document.querySelector('#klingCostUsd').textContent = `$${costUsd.toFixed(2)}`;
      document.querySelector('#klingRunCount').textContent = `${formatNumber(runCount)}회`;
      document.querySelector('#klingCostMeter').style.width = `${percent}%`;
    }

    function bindKlingCalculator() {
      const rateInputs = [
        '#klingUnitsInput',
        '#klingPriceInput',
        '#klingDurationInput',
        '#klingRateInput',
        '#klingExtraInput'
      ];
      const modelInputs = [
        '#klingModelInput',
        '#klingQualityInput',
        '#klingResolutionInput',
        '#klingAudioInput',
        '#klingVoiceInput'
      ];
      document.querySelector('#klingPackageInput').addEventListener('change', applyKlingPackage);
      rateInputs.forEach(selector => {
        document.querySelector(selector).addEventListener('input', () => {
          if (selector === '#klingDurationInput') updateKlingRateFromModel();
          else updateKlingCalculator();
        });
      });
      modelInputs.forEach(selector => {
        document.querySelector(selector).addEventListener('change', updateKlingRateFromModel);
      });
      updateKlingRateFromModel();
    }

    document.querySelector('#refreshBtn').addEventListener('click', loadAll);
    document.querySelector('#saveKioskSettingsBtn').addEventListener('click', saveKioskSettings);
    document.querySelector('#saveKioskTemplateBtn').addEventListener('click', saveKioskTemplate);
    document.querySelector('#loadKioskTemplateBtn').addEventListener('click', loadKioskTemplate);
    bindKlingCalculator();
    setupPanelDropdowns();
    setupPanelToggles();
    loadAll();
    setInterval(loadAll, 3000);
  </script>
</body>
</html>
""".replace("__CSS__", "")


CSS = """
:root {
  color-scheme: dark;
  font-family: Arial, "Malgun Gothic", sans-serif;
  background: #0f1318;
  color: #edf2f7;
}
* { box-sizing: border-box; }
body { margin: 0; min-height: 100vh; }
header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 24px 28px;
  background: #161c23;
  border-bottom: 1px solid #2a3440;
}
.eyebrow {
  margin: 0 0 4px;
  color: #94a3b8;
  font-size: 13px;
  letter-spacing: 0;
  text-transform: uppercase;
}
h1, h2 { margin: 0; line-height: 1.1; }
h1 { font-size: 30px; }
h2 { font-size: 18px; }
.topbar {
  display: flex;
  align-items: center;
  gap: 12px;
  flex-wrap: wrap;
  justify-content: flex-end;
}
.usage-panel {
  --usage-percent: 0%;
  position: relative;
  display: flex;
  align-items: center;
  gap: 7px;
  min-height: 42px;
  padding: 9px 12px;
  overflow: hidden;
  border: 1px solid #334155;
  border-radius: 8px;
  background:
    linear-gradient(90deg, rgba(44, 125, 160, 0.35) var(--usage-percent), transparent 0),
    #111820;
  color: #dbeafe;
  font-size: 13px;
}
.usage-panel strong {
  color: #ffffff;
  font-size: 16px;
}
.usage-label {
  color: #a7c7dc;
  font-weight: 700;
}
.usage-divider { color: #64748b; }
.usage-remaining {
  margin-left: 5px;
  color: #b9c6d4;
}
.usage-remaining b { color: #8ee0b0; }
button, a.download {
  border: 0;
  border-radius: 6px;
  background: #2c7da0;
  color: #ffffff;
  padding: 10px 14px;
  font-weight: 700;
  cursor: pointer;
  text-decoration: none;
}
button:hover, a.download:hover { background: #3d91b6; }
.tech-layout {
  display: grid;
  grid-template-columns: 220px minmax(0, 1fr);
  align-items: start;
  gap: 0;
}
.tech-sidebar {
  position: sticky;
  top: 0;
  display: grid;
  gap: 8px;
  height: calc(100vh - 86px);
  padding: 16px 12px;
  overflow: auto;
  background: #111820;
  border-right: 1px solid #2a3440;
}
.nav-item {
  width: 100%;
  min-height: 42px;
  background: transparent;
  border: 1px solid #2a3440;
  color: #b9c6d4;
  text-align: left;
}
.nav-item.active {
  background: #17231f;
  border-color: #8ee0b0;
  color: #ffffff;
}
.tech-main {
  display: grid;
  grid-template-columns: minmax(0, 1.4fr) minmax(360px, 0.8fr);
  gap: 20px;
  padding: 20px;
}
.background-panel,
.template-panel,
.kiosk-editor-panel,
.api-apply-panel,
.print-fixed-panel {
  grid-column: 1 / -1;
}
section {
  min-width: 0;
  background: #161c23;
  border: 1px solid #2a3440;
  border-radius: 8px;
  padding: 16px;
}
.hidden-panel {
  display: none !important;
}
.section-title {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 14px;
  gap: 12px;
}
.section-note {
  margin: 6px 0 0;
  color: #94a3b8;
  font-size: 13px;
}
.section-title span {
  min-width: 36px;
  text-align: center;
  padding: 5px 8px;
  border-radius: 999px;
  background: #222b36;
  color: #dbeafe;
  font-weight: 700;
}
.panel-collapse-btn {
  min-height: 32px;
  padding: 6px 10px;
  border: 1px solid #334155;
  border-radius: 6px;
  background: #111820;
  color: #b9c6d4;
  font-size: 12px;
  font-weight: 800;
}
.panel-collapse-btn:hover {
  background: #1a2430;
}
.panel-body {
  display: grid;
  gap: 14px;
}
.panel-collapsed .panel-body {
  display: none;
}
.capture-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(210px, 1fr));
  gap: 12px;
}
.background-grid {
  display: grid;
  grid-template-columns: repeat(5, minmax(0, 1fr));
  gap: 12px;
}
.template-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(180px, 1fr));
  gap: 12px;
}
.kiosk-form {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
}
.kiosk-form.nested {
  grid-template-columns: repeat(2, minmax(0, 1fr));
  padding-top: 12px;
}
.kiosk-details {
  grid-column: 1 / -1;
  padding: 12px;
  border: 1px solid #2a3440;
  border-radius: 8px;
  background: #111820;
}
.kiosk-details summary {
  cursor: pointer;
  color: #8ee0b0;
  font-weight: 800;
}
.kiosk-form label {
  display: grid;
  gap: 6px;
  color: #b9c6d4;
  font-size: 13px;
  font-weight: 700;
}
.kiosk-form input {
  width: 100%;
  min-height: 42px;
  padding: 9px 11px;
  border: 1px solid #334155;
  border-radius: 6px;
  background: #111820;
  color: #edf2f7;
  font: inherit;
}
.kiosk-form button {
  align-self: end;
}
.kiosk-form select {
  min-height: 42px;
  padding: 9px 11px;
  border: 1px solid #334155;
  border-radius: 6px;
  background: #111820;
  color: #edf2f7;
  font: inherit;
}
.kiosk-template-actions {
  grid-column: 1 / -1;
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  align-items: center;
}
.kiosk-template-actions select {
  min-width: 220px;
}
.fixed-print-card {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 14px;
  border: 1px solid #2a3440;
  border-radius: 8px;
  background: #111820;
}
.fixed-print-card strong {
  color: #8ee0b0;
}
.fixed-print-card span {
  color: #b9c6d4;
}
.api-layout {
  display: grid;
  grid-template-columns: minmax(0, 0.95fr) minmax(0, 1.1fr) minmax(320px, 0.8fr);
  gap: 12px;
}
.api-card {
  display: grid;
  gap: 14px;
  min-width: 0;
  padding: 14px;
  border: 1px solid #2a3440;
  border-radius: 8px;
  background: #111820;
}
.api-wide-card {
  grid-column: 1 / -1;
}
.api-card-title {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}
.api-card-title strong {
  color: #ffffff;
  font-size: 16px;
}
.api-card-title small {
  color: #8ee0b0;
  font-weight: 800;
}
.api-package-grid,
.api-options-grid,
.api-rate-editor,
.prompt-planner-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
}
.prompt-planner-grid {
  grid-template-columns: repeat(3, minmax(0, 1fr));
}
.api-card label {
  display: grid;
  gap: 6px;
  color: #b9c6d4;
  font-size: 13px;
  font-weight: 700;
}
.api-card input,
.api-card select,
.api-card textarea {
  width: 100%;
  min-height: 42px;
  padding: 9px 11px;
  border: 1px solid #334155;
  border-radius: 6px;
  background: #0f151c;
  color: #edf2f7;
  font: inherit;
}
.api-card textarea {
  min-height: 92px;
  resize: vertical;
  line-height: 1.4;
}
.api-toggle-row {
  display: flex;
  gap: 10px;
  flex-wrap: wrap;
}
.api-toggle-row label {
  display: flex;
  align-items: center;
  gap: 7px;
  min-height: 38px;
  padding: 8px 10px;
  border: 1px solid #2a3440;
  border-radius: 6px;
  background: #141d26;
}
.api-toggle-row input {
  width: auto;
  min-height: auto;
}
.api-note {
  margin: 0;
  color: #94a3b8;
  font-size: 13px;
  line-height: 1.45;
}
.cost-summary {
  display: grid;
  gap: 10px;
}
.cost-summary div {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  min-height: 48px;
  padding: 10px 12px;
  border-radius: 8px;
  background: #17231f;
}
.cost-summary span {
  color: #b9c6d4;
  font-size: 13px;
}
.cost-summary strong {
  color: #8ee0b0;
  font-size: 20px;
}
.cost-meter {
  height: 12px;
  overflow: hidden;
  border-radius: 999px;
  background: #22303c;
}
.cost-meter div {
  width: 0%;
  height: 100%;
  border-radius: inherit;
  background: linear-gradient(90deg, #70c8ee, #8ee0b0);
  transition: width 220ms ease;
}
.background-card {
  display: grid;
  gap: 8px;
  width: 100%;
  padding: 8px;
  border: 1px solid #2a3440;
  border-radius: 8px;
  background: #111820;
  color: #edf2f7;
  text-align: left;
}
.background-card img {
  width: 100%;
  aspect-ratio: 16 / 9;
  object-fit: cover;
  border-radius: 6px;
  border: 1px solid #26323e;
}
.background-card span {
  font-size: 15px;
  font-weight: 800;
}
.background-card small {
  min-height: 30px;
  color: #94a3b8;
  font-size: 12px;
  line-height: 1.25;
}
.background-card.active {
  outline: 3px solid #8ee0b0;
  border-color: #8ee0b0;
  background: #17231f;
}
.template-card {
  display: grid;
  gap: 6px;
  min-height: 92px;
  padding: 12px;
  border: 1px solid #2a3440;
  border-radius: 8px;
  background: #111820;
  color: #edf2f7;
  text-align: left;
}
.template-card strong {
  font-size: 15px;
}
.template-card span,
.template-card small {
  color: #94a3b8;
  font-size: 12px;
}
.template-card.active {
  outline: 3px solid #8ee0b0;
  border-color: #8ee0b0;
  background: #17231f;
}
.capture-card {
  overflow: hidden;
  border: 1px solid #2a3440;
  border-radius: 8px;
  background: #111820;
}
.capture-card img {
  display: block;
  width: 100%;
  aspect-ratio: 3 / 2;
  object-fit: cover;
  background: #202832;
}
.capture-meta {
  display: grid;
  gap: 8px;
  padding: 10px;
}
.capture-meta strong {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: 13px;
}
.job-list,
.print-queue-list { display: grid; gap: 10px; }
.job-row,
.print-queue-row {
  display: grid;
  gap: 12px;
  padding: 12px;
  border: 1px solid #2a3440;
  border-radius: 8px;
  background: #111820;
}
.print-queue-row.printed { opacity: 0.72; }
.print-queue-row.cancelled { opacity: 0.58; }
.job-row p,
.print-queue-row p { margin: 4px 0 0; color: #94a3b8; font-size: 13px; }
.job-actions {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
}
.job-actions a {
  color: #70c8ee;
  font-weight: 700;
  text-decoration: none;
}
.job-actions button {
  padding: 7px 10px;
}
.job-actions button.secondary {
  background: #334155;
}
.job-actions button.secondary:hover {
  background: #475569;
}
.empty {
  margin: 0;
  color: #94a3b8;
  padding: 22px;
  text-align: center;
  border: 1px dashed #3b4856;
  border-radius: 8px;
}
.status-page {
  display: grid;
  place-items: center;
  padding: 20px;
}
.status-card {
  width: min(520px, 100%);
  background: #161c23;
  border: 1px solid #2a3440;
  border-radius: 8px;
  padding: 24px;
  text-align: center;
}
.badge {
  display: inline-flex;
  padding: 7px 12px;
  border-radius: 999px;
  background: #222b36;
  font-weight: 700;
}
.status-image {
  width: 100%;
  margin: 16px 0;
  border-radius: 8px;
  border: 1px solid #2a3440;
}
@media (max-width: 900px) {
  header { align-items: flex-start; gap: 12px; padding: 18px; flex-direction: column; }
  .topbar { width: 100%; justify-content: space-between; }
  .usage-panel { flex: 1; min-width: 240px; }
  .tech-layout { grid-template-columns: 1fr; }
  .tech-sidebar {
    position: static;
    height: auto;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    border-right: 0;
    border-bottom: 1px solid #2a3440;
  }
  .tech-main { grid-template-columns: 1fr; padding: 12px; }
  .background-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .kiosk-form { grid-template-columns: 1fr; }
  .api-layout,
  .api-package-grid,
  .api-options-grid,
  .api-rate-editor,
  .prompt-planner-grid { grid-template-columns: 1fr; }
}
@media (max-width: 520px) {
  .background-grid { grid-template-columns: 1fr; }
}
.display-body {
  min-height: 100vh;
  overflow: hidden;
  background:
    radial-gradient(circle at 18% 18%, rgba(61, 145, 182, 0.22), transparent 32%),
    linear-gradient(135deg, #081018 0%, #111820 46%, #16251f 100%);
}
.display-shell {
  display: grid;
  grid-template-rows: auto 1fr;
  width: 100vw;
  height: 100vh;
  padding: 28px;
  gap: 22px;
}
.display-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 24px;
  padding: 0;
  background: transparent;
  border: 0;
}
.kiosk-logo {
  display: inline-grid;
  place-items: center;
  min-width: 54px;
  min-height: 54px;
  margin-bottom: 10px;
  padding: 8px 12px;
  border: 1px solid rgba(142, 224, 176, 0.28);
  border-radius: 8px;
  background: rgba(142, 224, 176, 0.08);
  color: #8ee0b0;
  font-size: 26px;
  font-weight: 900;
}
.kiosk-logo img {
  max-width: 150px;
  max-height: 54px;
  object-fit: contain;
}
.display-eyebrow {
  margin: 0 0 8px;
  color: #8ee0b0;
  font-size: 18px;
  font-weight: 800;
  letter-spacing: 0;
}
.display-header h1 {
  font-size: clamp(34px, 4vw, 68px);
  line-height: 1;
}
.display-counts {
  display: flex;
  gap: 12px;
  flex-wrap: wrap;
  justify-content: flex-end;
}
.display-counts span {
  display: grid;
  gap: 2px;
  min-width: 104px;
  padding: 12px 14px;
  border: 1px solid rgba(142, 224, 176, 0.28);
  border-radius: 8px;
  background: rgba(17, 24, 32, 0.74);
  color: #b9c6d4;
  font-size: 13px;
}
.display-counts em {
  font-style: normal;
}
.display-counts b {
  color: #ffffff;
  font-size: 28px;
}
.display-stage {
  display: grid;
  grid-template-columns: minmax(0, 1.55fr) minmax(320px, 0.55fr);
  gap: 22px;
  min-height: 0;
  padding: 0;
}
.hero-job {
  display: grid;
  grid-template-columns: minmax(0, 1.05fr) minmax(360px, 0.75fr);
  align-items: center;
  gap: 26px;
  min-height: 0;
  padding: 24px;
  border: 1px solid rgba(142, 224, 176, 0.2);
  border-radius: 8px;
  background: rgba(10, 16, 24, 0.68);
}
.hero-job.new-job {
  animation: newJobPulse 1.1s ease-out;
}
@keyframes newJobPulse {
  0% { box-shadow: 0 0 0 0 rgba(142, 224, 176, 0.42); }
  100% { box-shadow: 0 0 0 32px rgba(142, 224, 176, 0); }
}
.hero-image-wrap {
  position: relative;
  display: grid;
  place-items: center;
  min-width: 0;
  height: 100%;
  min-height: 360px;
}
.hero-image-wrap img {
  position: relative;
  z-index: 2;
  max-width: 100%;
  max-height: calc(100vh - 220px);
  object-fit: contain;
  border-radius: 8px;
  border: 1px solid rgba(255, 255, 255, 0.12);
  background: #0f1318;
  box-shadow: 0 26px 80px rgba(0, 0, 0, 0.4);
  transition: transform 500ms ease, box-shadow 500ms ease;
}
.hero-job[data-phase="print"] .hero-image-wrap img {
  padding: 14px;
  background: #f8fafc;
  box-shadow: 0 28px 90px rgba(0, 0, 0, 0.52), 0 0 0 1px rgba(255, 255, 255, 0.28);
}
.hero-job[data-phase="video"] .hero-image-wrap img {
  transform: translateX(-18px) rotate(-1deg);
}
.processing-ring {
  position: absolute;
  z-index: 1;
  width: min(58vw, 560px);
  aspect-ratio: 1;
  border-radius: 50%;
  border: 2px solid rgba(142, 224, 176, 0.12);
  border-top-color: rgba(142, 224, 176, 0.72);
  animation: spin 3.5s linear infinite;
}
.video-transition {
  position: absolute;
  z-index: 1;
  display: none;
  right: 2%;
  width: min(28vw, 280px);
  gap: 10px;
  opacity: 0;
}
.video-transition span {
  display: block;
  width: 72px;
  aspect-ratio: 9 / 16;
  border: 2px solid rgba(112, 200, 238, 0.55);
  border-radius: 6px;
  background:
    linear-gradient(180deg, rgba(112, 200, 238, 0.16), rgba(142, 224, 176, 0.16)),
    rgba(255, 255, 255, 0.05);
  box-shadow: 0 18px 40px rgba(0, 0, 0, 0.26);
}
.video-transition span:nth-child(2) {
  transform: translateY(24px);
}
.video-transition span:nth-child(3) {
  transform: translateY(48px);
}
.hero-job[data-phase="video"] .video-transition {
  display: flex;
  animation: filmDrift 2.8s ease-in-out infinite;
}
@keyframes filmDrift {
  0%, 100% { opacity: 0.55; transform: translateX(0); }
  50% { opacity: 1; transform: translateX(22px); }
}
@keyframes spin {
  to { transform: rotate(360deg); }
}
.hero-copy {
  min-width: 0;
}
.place-pill {
  display: inline-flex;
  margin-bottom: 18px;
  padding: 9px 14px;
  border-radius: 999px;
  background: rgba(112, 200, 238, 0.14);
  color: #70c8ee;
  font-size: 22px;
  font-weight: 800;
}
.phase-label {
  margin: 0 0 10px !important;
  color: #8ee0b0 !important;
  font-size: clamp(17px, 1.45vw, 26px) !important;
  font-weight: 800;
}
.selected-background-preview {
  min-height: 24px;
  margin-bottom: 8px;
  color: #b9c6d4;
  font-size: clamp(15px, 1.2vw, 22px);
  font-weight: 700;
}
.hero-copy h2 {
  max-width: 820px;
  font-size: clamp(36px, 5vw, 78px);
  line-height: 1.02;
}
.hero-copy p {
  margin: 18px 0 0;
  color: #c8d4df;
  font-size: clamp(20px, 2vw, 34px);
  line-height: 1.32;
}
.progress-track {
  height: 14px;
  margin-top: 30px;
  overflow: hidden;
  border-radius: 999px;
  background: rgba(255, 255, 255, 0.1);
}
.display-steps {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(96px, 0.72fr) minmax(0, 1fr) minmax(96px, 0.72fr) minmax(0, 1fr);
  gap: 10px;
  margin-top: 28px;
  align-items: stretch;
}
.display-steps span,
.display-steps i {
  min-height: 54px;
  display: grid;
  place-items: center;
  padding: 10px;
  border: 1px solid rgba(255, 255, 255, 0.1);
  border-radius: 8px;
  background: rgba(255, 255, 255, 0.05);
  color: #94a3b8;
  font-size: clamp(14px, 1.2vw, 20px);
  font-weight: 800;
  text-align: center;
}
.display-steps i {
  position: relative;
  overflow: hidden;
  font-style: normal;
  color: #7d8a99;
  font-size: clamp(12px, 0.95vw, 16px);
}
.display-steps i::before {
  content: "";
  position: absolute;
  inset: 0;
  background: linear-gradient(90deg, transparent, rgba(112, 200, 238, 0.5), transparent);
  transform: translateX(-120%);
}
.display-steps span.done {
  color: #8ee0b0;
  border-color: rgba(142, 224, 176, 0.36);
  background: rgba(142, 224, 176, 0.08);
}
.display-steps span.active {
  color: #ffffff;
  border-color: rgba(112, 200, 238, 0.66);
  background: rgba(112, 200, 238, 0.18);
  box-shadow: 0 0 24px rgba(112, 200, 238, 0.16);
}
.display-steps i.active {
  color: #ffffff;
  border-color: rgba(112, 200, 238, 0.66);
  background: rgba(112, 200, 238, 0.14);
  box-shadow: 0 0 24px rgba(112, 200, 238, 0.18);
}
.display-steps i.active::before {
  animation: signalSweep 1.35s ease-in-out infinite;
}
.display-steps i.done {
  color: #8ee0b0;
  border-color: rgba(142, 224, 176, 0.34);
  background: rgba(142, 224, 176, 0.08);
}
@keyframes signalSweep {
  to { transform: translateX(120%); }
}
.progress-fill {
  width: 0%;
  height: 100%;
  border-radius: inherit;
  background: linear-gradient(90deg, #70c8ee, #8ee0b0);
  transition: width 600ms ease;
}
.hero-job-id {
  color: #7d8a99 !important;
  font-size: 16px !important;
}
.recent-strip {
  display: grid;
  grid-template-rows: auto 1fr;
  min-height: 0;
  padding: 20px;
  border: 1px solid rgba(255, 255, 255, 0.1);
  border-radius: 8px;
  background: rgba(17, 24, 32, 0.62);
}
.recent-strip h3 {
  margin: 0 0 16px;
  font-size: 24px;
}
.recent-jobs {
  display: grid;
  gap: 12px;
  align-content: start;
  min-height: 0;
  overflow: hidden;
}
.recent-card {
  display: grid;
  grid-template-columns: 108px minmax(0, 1fr);
  gap: 12px;
  align-items: center;
  padding: 10px;
  border-radius: 8px;
  background: rgba(255, 255, 255, 0.06);
}
.recent-card img {
  width: 108px;
  aspect-ratio: 16 / 10;
  object-fit: cover;
  border-radius: 6px;
  background: #0f1318;
}
.recent-card strong {
  display: block;
  font-size: 17px;
}
.recent-card span {
  display: block;
  margin-top: 4px;
  color: #b9c6d4;
  font-size: 14px;
  line-height: 1.25;
}
.display-empty {
  margin: 0;
  color: #94a3b8;
}
@media (max-width: 1180px) {
  .display-stage,
  .hero-job {
    grid-template-columns: 1fr;
  }
  .recent-strip {
    display: none;
  }
}
"""

INDEX_HTML = INDEX_HTML.replace("<style></style>", f"<style>{CSS}</style>")
DISPLAY_HTML = DISPLAY_HTML.replace("<style></style>", f"<style>{CSS}</style>")


def main() -> None:
    global STATE
    STATE = AppState()
    STATE.start()
    host = STATE.config.get("host", "127.0.0.1")
    port = int(STATE.config.get("port", 8765))
    try:
        server = ThreadingHTTPServer((host, port), Handler)
    except OSError as exc:
        print(f"Could not start server on http://{host}:{port}")
        print(f"Reason: {exc}")
        print("If the app is already open, close the older black window or use the existing browser tab.")
        raise
    print(f"ITDA Hangzhou MVP running at http://{host}:{port}", flush=True)
    if os.environ.get("ITDA_NO_BROWSER") != "1":
        def open_app_windows() -> None:
            webbrowser.open(f"http://{host}:{port}/")
            time.sleep(0.5)
            webbrowser.open(f"http://{host}:{port}/display")

        threading.Timer(1.0, open_app_windows).start()
    server.serve_forever()


STATE: AppState


if __name__ == "__main__":
    main()
