"""Studio background jobs and headless Blender subprocess lifecycle.

StudioStateManager owns the lock, job records, subscriptions and state snapshots.
This mixin runs and updates jobs without owning a second copy of that state.
"""

from __future__ import annotations

import copy
import json
import os
import signal
import subprocess
import sys
import threading
import uuid
from pathlib import Path
from typing import Any

from pipeline.config import REPO_ROOT, now_iso
from pipeline.studio_agents import _sanitize_exe_label
from pipeline.studio_mcp_tools import (
    DEFAULT_RETOPO_MAX_FACES,
    DEFAULT_RETOPO_MIN_FACES,
    PYMESHLAB_OPERATIONS,
)

PREVIEW_WORKER_SCRIPT = REPO_ROOT / "blender_scripts" / "studio_preview_worker.py"
ALLOWED_ASSET_SUFFIXES = frozenset({".glb", ".gltf", ".blend"})
ALLOWED_PYMESHLAB_OPERATIONS = frozenset(PYMESHLAB_OPERATIONS)
JOB_LOG_TAIL_LIMIT = 40
JOB_LOG_LINE_MAX_CHARS = 300


class StageEditError(ValueError):
    """A stage-edit validation or lifecycle guard error with a stable localizable code."""


def _validate_asset_path(raw_path: str) -> Path:
    if not isinstance(raw_path, str) or not raw_path.strip():
        raise ValueError("Asset path is required")
    cleaned = raw_path.strip()
    try:
        resolved = Path(cleaned).resolve(strict=True)
    except OSError as exc:
        raise ValueError(f"Asset file not found: {cleaned}") from exc
    if not resolved.is_file():
        raise ValueError(f"Asset path is not a file: {cleaned}")
    if resolved.suffix.lower() not in ALLOWED_ASSET_SUFFIXES:
        allowed = ", ".join(sorted(ALLOWED_ASSET_SUFFIXES))
        raise ValueError(f"Unsupported asset format '{resolved.suffix}'. Expected one of: {allowed}")
    return resolved


def _popen_session_kwargs() -> dict[str, Any]:
    return {"start_new_session": True} if os.name != "nt" else {}


def _terminate_process_tree(proc: subprocess.Popen[Any]) -> None:
    """Best-effort termination of a subprocess and any child processes (e.g. headless Blender)."""
    poll_fn = getattr(proc, "poll", None)
    if callable(poll_fn) and poll_fn() is not None:
        return
    pid = getattr(proc, "pid", None)
    if isinstance(pid, int) and pid > 0:
        if os.name == "nt":
            try:
                subprocess.run(
                    ["taskkill", "/PID", str(pid), "/T", "/F"],
                    capture_output=True,
                    timeout=5,
                    check=False,
                )
            except (OSError, subprocess.SubprocessError):
                pass
        else:
            try:
                os.killpg(pid, signal.SIGTERM)
            except OSError:
                pass
    if not (callable(poll_fn) and poll_fn() is not None):
        try:
            proc.terminate()
        except OSError:
            pass


def _append_job_log_locked(job: dict[str, Any], line: str) -> None:
    tail = job.setdefault("log_tail", [])
    tail.append(line[:JOB_LOG_LINE_MAX_CHARS])
    if len(tail) > JOB_LOG_TAIL_LIMIT:
        job["log_tail"] = tail[-JOB_LOG_TAIL_LIMIT:]


def _build_retopo_cmd(
    resolved_input: Path,
    work_dir: Path,
    *,
    max_iters: int,
    min_faces: int | None,
    max_faces: int | None,
    min_quad_ratio: float | None,
    min_valence4_ratio: float | None,
    pymeshlab_operation: str | None,
    dry_run: bool,
) -> list[str]:
    cmd: list[str] = [
        sys.executable,
        str(REPO_ROOT / "run_pipeline.py"),
        "retopo",
        "--input",
        str(resolved_input),
        "--out",
        str(work_dir),
        "--max-iters",
        str(max_iters),
    ]
    if min_faces is not None:
        cmd.extend(["--min-faces", str(min_faces)])
    if max_faces is not None:
        cmd.extend(["--max-faces", str(max_faces)])
    if min_quad_ratio is not None:
        cmd.extend(["--min-quad-ratio", str(min_quad_ratio)])
    if min_valence4_ratio is not None:
        cmd.extend(["--min-valence4-ratio", str(min_valence4_ratio)])
    if pymeshlab_operation is not None:
        cmd.extend(["--pymeshlab-operation", pymeshlab_operation])
    if dry_run:
        cmd.append("--dry-run")
    return cmd


def _check_int_param(name: str, val: Any, *, min_val: int | None = None, max_val: int | None = None) -> int:
    if isinstance(val, bool) or not isinstance(val, int):
        raise ValueError(f"Parameter '{name}' must be an integer")
    if min_val is not None and val < min_val:
        raise ValueError(f"Parameter '{name}' must be >= {min_val}")
    if max_val is not None and val > max_val:
        raise ValueError(f"Parameter '{name}' must be <= {max_val}")
    return val


def _check_ratio_param(name: str, val: Any) -> float:
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        raise ValueError(f"Parameter '{name}' must be a number in (0.0, 1.0]")
    fval = float(val)
    if not (0.0 < fval <= 1.0):
        raise ValueError(f"Parameter '{name}' must be in (0.0, 1.0]")
    return fval


def _extract_json_from_text(text: str) -> dict[str, Any] | None:
    stripped = text.strip()
    if not stripped:
        return None
    try:
        parsed = json.loads(stripped)
        if isinstance(parsed, dict):
            return parsed
    except json.JSONDecodeError:
        pass
    decoder = json.JSONDecoder()
    idx = stripped.rfind("{")
    checked = 0
    while idx != -1 and checked < 256:
        checked += 1
        try:
            obj, end = decoder.raw_decode(stripped, idx)
            if isinstance(obj, dict) and not stripped[end:].strip():
                return obj
        except json.JSONDecodeError:
            pass
        idx = stripped.rfind("{", 0, idx)
    return None


def _summarize_triage_profile(
    profile: dict[str, Any],
    *,
    run_id: str,
    input_path: str,
    work_dir: Path,
) -> dict[str, Any]:
    parts = profile.get("parts") if isinstance(profile.get("parts"), list) else []
    tag_set: set[str] = set()
    routes_by_part: dict[str, str] = {}
    route_counts: dict[str, int] = {}

    for part in parts:
        if not isinstance(part, dict):
            continue
        for tag in part.get("asset_tags") or []:
            if tag:
                tag_set.add(str(tag))
        route = str(part.get("recommended_retopo_route") or "").strip()
        part_name = str(part.get("object_name") or part.get("part_id") or "").strip()
        if route:
            route_counts[route] = route_counts.get(route, 0) + 1
            if part_name:
                routes_by_part[part_name] = route

    if not tag_set and isinstance(profile.get("asset_tags"), list):
        for tag in profile["asset_tags"]:
            if tag:
                tag_set.add(str(tag))

    asset_tags = sorted(tag_set)
    unique_routes = list(route_counts.keys())
    if len(unique_routes) == 1:
        recommended_route = unique_routes[0]
    elif len(unique_routes) > 1:
        recommended_route = sorted(route_counts.items(), key=lambda kv: (-kv[1], kv[0]))[0][0]
    else:
        recommended_route = str(
            profile.get("recommended_retopo_route") or profile.get("recommended_route") or "default"
        )

    scene_summary = profile.get("scene_summary") if isinstance(profile.get("scene_summary"), dict) else {}
    return {
        "run_id": run_id,
        "schema_version": str(profile.get("schema_version") or "2.1"),
        "source_path": str(profile.get("source_path") or input_path),
        "work_dir": str(work_dir),
        "mesh_count": int(scene_summary.get("mesh_count", len(parts))),
        "total_faces_raw": int(scene_summary.get("total_faces_raw", 0)),
        "shells_welded": int(scene_summary.get("shells_welded", 0)),
        "welded_non_manifold_edges": int(scene_summary.get("welded_non_manifold_edges", 0)),
        "has_existing_uv": bool(scene_summary.get("has_existing_uv", False)),
        "asset_tags": asset_tags,
        "recommended_retopo_route": recommended_route,
        "routes_by_part": routes_by_part,
        "route_counts": route_counts,
        "available_backends": dict(profile.get("available_backends") or {}),
        "triaged_at": now_iso(),
    }


def _safe_run(fn) -> None:
    try:
        fn()
    except Exception:
        pass


class StudioJobs:
    """Job operations against the state owned by StudioStateManager."""

    _RETOPO_NON_TERMINAL_PHASES = frozenset({"queued", "initializing", "baseline_ready", "running_iteration"})

    def _fail_stage_job(self, job: dict[str, Any], error_msg: str = "") -> None:
        with self._lock:
            if job.get("status") not in {"queued", "running"}:
                return
            job["status"] = "failed"
            job["finished_at"] = now_iso()
            if error_msg:
                job["error"] = error_msg[:600]
            progress = job.get("progress")
            if isinstance(progress, dict):
                progress["phase"] = "failed"
            else:
                job["progress"] = {"phase": "failed"}
            self.broadcast("state", self.snapshot_state())

    def _finish_stage_process(self, job_id: str, proc: subprocess.Popen[Any]) -> None:
        poll_fn = getattr(proc, "poll", None)
        if callable(poll_fn) and poll_fn() is None:
            _terminate_process_tree(proc)
            wait_fn = getattr(proc, "wait", None)
            if callable(wait_fn):
                wait_fn()
        with self._lock:
            self._active_procs.pop(job_id, None)

    def has_job(self, job_id: str) -> bool:
        jid = str(job_id or "").strip()
        if not jid:
            return False
        with self._lock:
            return jid in self.jobs

    def run_blender_probe(self) -> dict[str, Any]:
        blender_path = self._resolve_blender()
        out_dir = self.workspace_dir / "renders" / f"probe_{uuid.uuid4().hex[:8]}"
        out_dir.mkdir(parents=True, exist_ok=True)
        cmd = [
            blender_path,
            "--background",
            "--factory-startup",
            "--python-exit-code",
            "1",
            "--python",
            str(self._preview_worker_script()),
            "--",
            "--action",
            "probe",
            "--out",
            str(out_dir),
        ]
        self.add_log("BLENDER", f"正在探针校验无头 Blender ({_sanitize_exe_label(blender_path)})...")
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=90, check=False)
        probe_json = out_dir / "probe.json"
        if proc.returncode != 0 or not probe_json.is_file():
            err_tail = (proc.stderr or proc.stdout or "Blender probe failed")[-400:]
            self.add_log("ERROR", f"无头 Blender 探针失败: {err_tail}")
            raise RuntimeError(err_tail)
        data = json.loads(probe_json.read_text(encoding="utf-8"))
        with self._lock:
            self.blender_info = {
                "available": True,
                "executable_label": _sanitize_exe_label(blender_path),
                "version": data.get("blender_version", "unknown"),
                "cycles_device": data.get("cycles_device", "CPU"),
                "compute_device_type": data.get("compute_device_type", "CPU"),
                "python_version": data.get("python_version", ""),
                "probed": True,
                "last_probe_at": now_iso(),
            }
        self.add_log(
            "BLENDER",
            f"无头 Blender 就绪：v{self.blender_info['version']} · Cycles={self.blender_info['cycles_device']}",
        )
        self.broadcast("state", self.snapshot_state())
        return self.blender_info

    def start_blender_preview(
        self,
        stage_id: str | None = None,
        input_path: str = "",
        res: int = 512,
        samples: int = 12,
        sync: bool = False,
        *,
        fallback_stage_asset: bool = False,
    ) -> dict[str, Any]:
        res_i = _check_int_param("res", res, min_val=256, max_val=1024)
        samples_i = _check_int_param("samples", samples, min_val=4, max_val=64)
        blender_path = self._resolve_blender()

        with self._lock:
            sid = str(stage_id).strip() if stage_id is not None and str(stage_id).strip() else self.active_stage
            if sid not in self.stages:
                raise StageEditError("stageNotFound")
            cleaned_input = str(input_path or "").strip()
            if not cleaned_input and fallback_stage_asset:
                cleaned_input = str(self.stages[sid].get("asset_path") or "").strip()
            run_id = f"render_{sid}_{uuid.uuid4().hex[:6]}"
            out_dir = self.workspace_dir / "renders" / run_id
            job: dict[str, Any] = {
                "id": run_id,
                "kind": "blender_preview",
                "stage_id": sid,
                "status": "running",
                "input_path": "",
                "work_dir": str(out_dir),
                "started_at": now_iso(),
                "finished_at": None,
                "progress": {"phase": "running", "res": res_i, "samples": samples_i},
                "result": None,
                "error": None,
                "log_tail": [],
            }
            self.jobs[run_id] = job

        resolved_input: Path | None = None
        try:
            resolved_input = _validate_asset_path(cleaned_input) if cleaned_input else None
            with self._lock:
                job["input_path"] = str(resolved_input) if resolved_input is not None else ""
            out_dir.mkdir(parents=True, exist_ok=True)
            cmd = [
                blender_path,
                "--background",
                "--factory-startup",
                "--python-exit-code",
                "1",
                "--python",
                str(self._preview_worker_script()),
                "--",
                "--action",
                "render-preview",
                "--out",
                str(out_dir),
                "--res",
                str(res_i),
                "--samples",
                str(samples_i),
            ]
            if resolved_input is not None:
                cmd.extend(["--input", str(resolved_input)])

            proc = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                **_popen_session_kwargs(),
            )
            with self._lock:
                self._active_procs[run_id] = proc
                initial_job_copy = self._sanitize_job(job)
        except Exception as exc:
            self._fail_stage_job(job, str(exc))
            self.add_log("ERROR", f"[{run_id}] 启动无头 Blender 渲染进程失败: {exc}")
            raise

        source_label = resolved_input.name if resolved_input is not None else "内置开源 Demo 3D 网格"
        self.add_log("BLENDER", f"[{run_id}] 启动无头 Blender 渲染 ({source_label}, {res_i}px, {samples_i} spp)...")
        self.broadcast("state", self.snapshot_state())

        def _worker() -> dict[str, Any]:
            try:
                assert proc.stdout is not None
                try:
                    for raw in proc.stdout:
                        line = raw.strip()
                        if not line:
                            continue
                        with self._lock:
                            _append_job_log_locked(job, line)
                        if any(tok in line for tok in ("Saved:", "Error", "Traceback", "Cycles", "Blender ")):
                            self.add_log("BLENDER", line[:240])
                finally:
                    proc.stdout.close()
                rc = proc.wait()
            finally:
                self._finish_stage_process(run_id, proc)

            with self._lock:
                was_cancelled = job.get("status") == "cancelled"

            if was_cancelled:
                with self._lock:
                    if not job.get("finished_at"):
                        job["finished_at"] = now_iso()
                    job["progress"] = {"phase": "cancelled", "res": res_i, "samples": samples_i}
                    cancelled_copy = self._sanitize_job(job)
                self.broadcast("state", self.snapshot_state())
                return cancelled_copy

            report_file = out_dir / "preview_report.json"
            if rc == 0 and report_file.is_file():
                report = json.loads(report_file.read_text(encoding="utf-8"))
                urls = {
                    k: f"/api/renders/{run_id}/{fname}"
                    for k, fname in report.get("renders", {}).items()
                }
                render_bundle = {
                    "run_id": run_id,
                    "source": report.get("source"),
                    "blender_version": report.get("blender_version"),
                    "cycles_device": report.get("cycles_device"),
                    "elapsed_seconds": report.get("elapsed_seconds"),
                    "summary": report.get("summary", {}),
                    "parts": report.get("parts", []),
                    "urls": urls,
                    "rendered_at": now_iso(),
                }
                with self._lock:
                    self.blender_info["version"] = report.get("blender_version", self.blender_info.get("version"))
                    self.blender_info["cycles_device"] = report.get("cycles_device", self.blender_info.get("cycles_device"))
                    self.blender_info["probed"] = True
                    self.blender_info["last_probe_at"] = now_iso()
                    if sid in self.stages:
                        if resolved_input is not None:
                            self.stages[sid]["asset_path"] = str(resolved_input)
                        self.stages[sid]["latest_render"] = render_bundle
                        s = report.get("summary", {})
                        self.stages[sid]["metrics"] = [
                            {"label": "无头实测面数", "val": f"{s.get('face_count', 0):,}", "ref": f"{s.get('mesh_count', 0)} 部件", "ok": True},
                            {"label": "四边面率", "val": f"{s.get('quad_pct', 0)}%", "ref": "≥ 95.0%", "ok": s.get("quad_pct", 0) >= 95.0},
                            {"label": "非流形边", "val": str(s.get("non_manifold_edges", 0)), "ref": "目标 0", "ok": s.get("non_manifold_edges", 0) == 0},
                            {"label": "Cycles 耗时", "val": f"{report.get('elapsed_seconds', 0)}s", "ref": report.get("cycles_device", "CPU"), "ok": True},
                        ]
                    job["status"] = "completed"
                    job["finished_at"] = now_iso()
                    job["progress"] = {"phase": "completed", "res": res_i, "samples": samples_i}
                    job["result"] = render_bundle
                    job["error"] = None
                    self._save_persisted()
                self.add_log(
                    "BLENDER",
                    f"[{run_id}] 无头渲染完成（{report.get('elapsed_seconds')}s · {report.get('summary', {}).get('face_count', 0)} 面 · {report.get('cycles_device')}），3 张实拍图已回传视口",
                )
                self.broadcast("render_complete", {"stage_id": sid, "render": render_bundle})
                self.broadcast("state", self.snapshot_state())
                return render_bundle

            self._fail_stage_job(job, f"Blender render failed with exit code {rc}")
            self.add_log("ERROR", f"[{run_id}] 无头 Blender 渲染退出码 {rc}")
            raise RuntimeError(f"Blender render failed with exit code {rc}")

        if sync:
            return _worker()
        try:
            threading.Thread(target=lambda: _safe_run(_worker), daemon=True).start()
        except Exception as exc:
            self._finish_stage_process(run_id, proc)
            self._fail_stage_job(job, str(exc))
            raise
        return initial_job_copy

    def start_triage(
        self,
        stage_id: str | None = None,
        input_path: str = "",
        *,
        sync: bool = True,
    ) -> dict[str, Any]:
        with self._lock:
            sid = str(stage_id).strip() if stage_id is not None and str(stage_id).strip() else self.active_stage
            if sid not in self.stages:
                raise StageEditError("stageNotFound")
            raw_input = str(input_path or "").strip() or str(self.stages[sid].get("asset_path") or "").strip()
            run_id = f"triage_{sid}_{uuid.uuid4().hex[:6]}"
            out_dir = self.workspace_dir / "triage" / run_id
            job: dict[str, Any] = {
                "id": run_id,
                "kind": "triage",
                "stage_id": sid,
                "status": "running",
                "input_path": raw_input,
                "work_dir": str(out_dir),
                "started_at": now_iso(),
                "finished_at": None,
                "progress": {"phase": "running"},
                "result": None,
                "error": None,
                "log_tail": [],
            }
            self.jobs[run_id] = job

        try:
            resolved_input = _validate_asset_path(raw_input)
            with self._lock:
                job["input_path"] = str(resolved_input)
            out_dir.mkdir(parents=True, exist_ok=True)
        except Exception as exc:
            self._fail_stage_job(job, str(exc))
            raise

        with self._lock:
            initial_job_copy = self._sanitize_job(job)

        def _worker() -> dict[str, Any]:
            self.add_log("TRIAGE", f"[{run_id}] 正在调用无头 Blender 对 {resolved_input.name} 执行逐件拓扑分类...")
            self.broadcast("state", self.snapshot_state())
            try:
                profile = self._run_triage_asset(resolved_input, out_dir)
                summary = _summarize_triage_profile(
                    profile,
                    run_id=run_id,
                    input_path=str(resolved_input),
                    work_dir=out_dir,
                )
                with self._lock:
                    if sid in self.stages:
                        self.stages[sid]["latest_triage"] = summary
                    job["status"] = "completed"
                    job["finished_at"] = now_iso()
                    job["progress"] = {"phase": "completed", "mesh_count": summary["mesh_count"]}
                    job["result"] = summary
                    job["error"] = None
                    self._save_persisted()
                    job_copy = self._sanitize_job(job)
                self.add_log(
                    "TRIAGE",
                    f"[{run_id}] 分类完成：{summary['mesh_count']} 部件 · 标签={summary['asset_tags']} · 推荐路线={summary['recommended_retopo_route']}",
                )
                self.broadcast("state", self.snapshot_state())
                return {"job": job_copy, "profile": profile}
            except Exception as exc:
                self._fail_stage_job(job, str(exc))
                self.add_log("ERROR", f"[{run_id}] 资产分类失败: {exc}")
                raise

        if sync:
            return _worker()
        try:
            threading.Thread(target=lambda: _safe_run(_worker), daemon=True).start()
        except Exception as exc:
            self._fail_stage_job(job, str(exc))
            raise
        return initial_job_copy

    def _inspect_retopo_progress_safe(self, work_dir: Path, max_iters: int) -> dict[str, Any] | None:
        try:
            progress = self._read_retopo_progress(work_dir, max_iters)
            return progress if isinstance(progress, dict) else None
        except Exception:
            return None

    def _apply_retopo_progress_locked(self, job: dict[str, Any], progress: dict[str, Any]) -> None:
        merged = copy.deepcopy(progress)
        status_val = job.get("status")
        phase_val = str(merged.get("phase") or "")
        result_obj = job.get("result")
        res_status = (
            result_obj["status"].strip()
            if isinstance(result_obj, dict) and isinstance(result_obj.get("status"), str)
            else ""
        )
        if status_val == "cancelled":
            merged["phase"] = "cancelled"
        elif status_val == "completed":
            if res_status == "dry_run":
                merged["phase"] = "dry_run"
            elif phase_val in self._RETOPO_NON_TERMINAL_PHASES or not phase_val:
                merged["phase"] = res_status or "completed"
        elif status_val == "failed":
            if phase_val in self._RETOPO_NON_TERMINAL_PHASES or not phase_val:
                merged["phase"] = res_status or "failed"
        job["progress"] = merged

    def _finalize_retopo_job(
        self,
        run_id: str,
        job: dict[str, Any],
        work_dir: Path,
        max_iters: int,
        rc: int,
        captured_lines: list[str],
    ) -> None:
        parsed_result: dict[str, Any] | None = None
        for candidate_name in ("delivery_scorecard.json", "failure_report.json"):
            report_path = work_dir / candidate_name
            if report_path.is_file():
                try:
                    loaded = json.loads(report_path.read_text(encoding="utf-8-sig"))
                    if isinstance(loaded, dict):
                        parsed_result = loaded
                        break
                except (OSError, json.JSONDecodeError):
                    pass
        if parsed_result is None:
            parsed_result = _extract_json_from_text("\n".join(captured_lines))

        refreshed_progress = self._inspect_retopo_progress_safe(work_dir, max_iters)
        res_status = (
            parsed_result["status"].strip()
            if isinstance(parsed_result, dict) and isinstance(parsed_result.get("status"), str)
            else ""
        )

        with self._lock:
            was_cancelled = job.get("status") == "cancelled"
            if was_cancelled:
                if not job.get("finished_at"):
                    job["finished_at"] = now_iso()
                if refreshed_progress is not None:
                    self._apply_retopo_progress_locked(job, refreshed_progress)
                else:
                    job["progress"]["phase"] = "cancelled"
            elif rc == 0:
                job["status"] = "completed"
                job["finished_at"] = now_iso()
                job["result"] = parsed_result
                job["error"] = None
                if refreshed_progress is not None:
                    self._apply_retopo_progress_locked(job, refreshed_progress)
                else:
                    job["progress"]["phase"] = res_status or "completed"
            else:
                job["status"] = "failed"
                job["finished_at"] = now_iso()
                job["result"] = parsed_result
                if isinstance(parsed_result, dict) and parsed_result.get("reason"):
                    job["error"] = str(parsed_result["reason"])[:600]
                elif job["log_tail"]:
                    job["error"] = " | ".join(job["log_tail"][-3:])[:600]
                else:
                    job["error"] = f"Retopo subprocess exited with code {rc}"
                if refreshed_progress is not None:
                    self._apply_retopo_progress_locked(job, refreshed_progress)
                else:
                    job["progress"]["phase"] = res_status or "failed"
            final_status = job["status"]

        if final_status == "cancelled":
            self.add_log("RETOPO", f"[{run_id}] 重拓扑任务已中止")
        elif final_status == "completed":
            self.add_log("RETOPO", f"[{run_id}] 重拓扑子进程完成（status={res_status or 'completed'}）")
        else:
            self.add_log("ERROR", f"[{run_id}] 重拓扑子进程失败（exit={rc}）")

    def start_retopo(
        self,
        stage_id: str | None = None,
        input_path: str = "",
        *,
        max_iters: int = 5,
        min_faces: int | None = None,
        max_faces: int | None = None,
        min_quad_ratio: float | None = None,
        min_valence4_ratio: float | None = None,
        pymeshlab_operation: str | None = None,
        dry_run: bool = False,
    ) -> dict[str, Any]:
        max_iters_i = _check_int_param("max_iters", max_iters, min_val=1, max_val=12)
        min_faces_i = _check_int_param("min_faces", min_faces, min_val=1) if min_faces is not None else None
        max_faces_i = _check_int_param("max_faces", max_faces, min_val=1) if max_faces is not None else None
        eff_min = min_faces_i if min_faces_i is not None else DEFAULT_RETOPO_MIN_FACES
        eff_max = max_faces_i if max_faces_i is not None else DEFAULT_RETOPO_MAX_FACES
        if eff_min > eff_max:
            raise ValueError(f"Effective min_faces ({eff_min}) cannot exceed max_faces ({eff_max})")
        min_quad_f = _check_ratio_param("min_quad_ratio", min_quad_ratio) if min_quad_ratio is not None else None
        min_val4_f = (
            _check_ratio_param("min_valence4_ratio", min_valence4_ratio)
            if min_valence4_ratio is not None
            else None
        )
        pymeshlab_op: str | None = None
        if pymeshlab_operation is not None:
            if not isinstance(pymeshlab_operation, str) or pymeshlab_operation.strip() not in ALLOWED_PYMESHLAB_OPERATIONS:
                allowed_ops = ", ".join(sorted(ALLOWED_PYMESHLAB_OPERATIONS))
                raise ValueError(
                    f"Invalid pymeshlab_operation '{pymeshlab_operation}'. Expected one of: {allowed_ops}"
                )
            pymeshlab_op = pymeshlab_operation.strip()
        if not isinstance(dry_run, bool):
            raise ValueError("Parameter 'dry_run' must be a boolean")

        with self._lock:
            sid = str(stage_id).strip() if stage_id is not None and str(stage_id).strip() else self.active_stage
            if sid not in self.stages:
                raise StageEditError("stageNotFound")
            raw_input = str(input_path or "").strip() or str(self.stages[sid].get("asset_path") or "").strip()
            run_id = f"retopo_{sid}_{uuid.uuid4().hex[:6]}"
            work_dir = self.workspace_dir / "retopo" / run_id
            job: dict[str, Any] = {
                "id": run_id,
                "kind": "retopo",
                "stage_id": sid,
                "status": "running",
                "input_path": raw_input,
                "work_dir": str(work_dir),
                "max_iters": max_iters_i,
                "dry_run": dry_run,
                "started_at": now_iso(),
                "finished_at": None,
                "progress": {
                    "phase": "queued",
                    "current_iter": 0,
                    "completed_iters": 0,
                    "max_iters": max_iters_i,
                    "latest_strategy": "",
                    "best_score": None,
                    "attempts": [],
                },
                "result": None,
                "error": None,
                "log_tail": [],
            }
            self.jobs[run_id] = job

        try:
            resolved_input = _validate_asset_path(raw_input)
            with self._lock:
                job["input_path"] = str(resolved_input)
            work_dir.mkdir(parents=True, exist_ok=True)
            cmd = _build_retopo_cmd(
                resolved_input,
                work_dir,
                max_iters=max_iters_i,
                min_faces=min_faces_i,
                max_faces=max_faces_i,
                min_quad_ratio=min_quad_f,
                min_valence4_ratio=min_val4_f,
                pymeshlab_operation=pymeshlab_op,
                dry_run=dry_run,
            )

            env = dict(os.environ)
            env["PYTHONIOENCODING"] = "utf-8"
            env["PYTHONUNBUFFERED"] = "1"
            if self.blender_exe:
                env["HELLO_3DNEKO_BLENDER_EXE"] = self.blender_exe

            proc = subprocess.Popen(
                cmd,
                cwd=str(REPO_ROOT),
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                env=env,
                **_popen_session_kwargs(),
            )
            with self._lock:
                self._active_procs[run_id] = proc
                initial_copy = self._sanitize_job(job)
        except Exception as exc:
            self._fail_stage_job(job, str(exc))
            self.add_log("ERROR", f"[{run_id}] 启动重拓扑子进程失败: {exc}")
            raise

        mode_label = "dry-run" if dry_run else f"max_iters={max_iters_i}"
        self.add_log("RETOPO", f"[{run_id}] 启动受控重拓扑子进程 ({resolved_input.name}, {mode_label})...")
        self.broadcast("state", self.snapshot_state())

        def _stream_retopo() -> None:
            captured_lines: list[str] = []
            try:
                assert proc.stdout is not None
                try:
                    for raw in proc.stdout:
                        line = raw.rstrip("\r\n")
                        if len(captured_lines) < 4000:
                            captured_lines.append(line)
                        stripped = line.strip()
                        if not stripped:
                            continue
                        with self._lock:
                            _append_job_log_locked(job, line)
                        if stripped not in ("{", "}", "[", "]", "},", "],"):
                            self.add_log("RETOPO", f"[{run_id}] {stripped[:240]}")
                finally:
                    proc.stdout.close()

                rc = proc.wait()
                self._finish_stage_process(run_id, proc)
                self._finalize_retopo_job(run_id, job, work_dir, max_iters_i, rc, captured_lines)
            except Exception as exc:
                self._finish_stage_process(run_id, proc)
                self._fail_stage_job(job, str(exc))
                self.add_log("ERROR", f"[{run_id}] 重拓扑监控线程异常: {exc}")
            self.broadcast("state", self.snapshot_state())

        try:
            threading.Thread(target=_stream_retopo, daemon=True).start()
        except Exception as exc:
            self._finish_stage_process(run_id, proc)
            self._fail_stage_job(job, str(exc))
            raise
        return initial_copy

    def get_job_status(
        self,
        job_id: str | None = None,
        *,
        kind: str | None = None,
        status: str | None = None,
        limit: int = 10,
    ) -> dict[str, Any]:
        if job_id is not None:
            jid = str(job_id).strip()
            with self._lock:
                job = self.jobs.get(jid)
                if job is None:
                    raise KeyError(f"Job not found: {jid}")
                kind_val = job.get("kind")
                work_dir_str = str(job.get("work_dir") or "").strip()
                max_iters_val = int((job.get("progress") or {}).get("max_iters") or job.get("max_iters") or 5)
            if kind_val == "retopo" and work_dir_str:
                progress = self._inspect_retopo_progress_safe(Path(work_dir_str), max_iters_val)
                if progress is not None:
                    with self._lock:
                        if jid in self.jobs:
                            self._apply_retopo_progress_locked(self.jobs[jid], progress)
            with self._lock:
                return {"job": self._sanitize_job(self.jobs[jid])}

        limit_i = _check_int_param("limit", limit, min_val=1, max_val=50)
        kind_filter = str(kind).strip() if kind is not None and str(kind).strip() else None
        status_filter = str(status).strip() if status is not None and str(status).strip() else None

        retopo_targets: list[tuple[str, Path, int]] = []
        with self._lock:
            matched_ids: list[str] = []
            for jid, job in self.jobs.items():
                if kind_filter is not None and job.get("kind") != kind_filter:
                    continue
                if status_filter is not None and job.get("status") != status_filter:
                    continue
                matched_ids.append(jid)
            selected_ids = matched_ids[-limit_i:]
            for jid in selected_ids:
                job = self.jobs[jid]
                if job.get("kind") == "retopo" and job.get("work_dir"):
                    max_iters_val = int((job.get("progress") or {}).get("max_iters") or job.get("max_iters") or 5)
                    retopo_targets.append((jid, Path(str(job["work_dir"])), max_iters_val))

        refreshed: list[tuple[str, dict[str, Any]]] = []
        for jid, wdir, max_iters_val in retopo_targets:
            progress = self._inspect_retopo_progress_safe(wdir, max_iters_val)
            if progress is not None:
                refreshed.append((jid, progress))

        with self._lock:
            for jid, progress in refreshed:
                if jid in self.jobs:
                    self._apply_retopo_progress_locked(self.jobs[jid], progress)
            items = [self._sanitize_job(self.jobs[jid]) for jid in selected_ids if jid in self.jobs]
        return {"count": len(items), "jobs": items}

    def cancel_job(self, job_id: str) -> bool:
        with self._lock:
            proc = self._active_procs.get(job_id)
            job = self.jobs.get(job_id)
            if proc is None or job is None or job.get("status") != "running":
                return False
            poll_fn = getattr(proc, "poll", None)
            if callable(poll_fn) and poll_fn() is not None:
                return False
            job["status"] = "cancelled"
            job["finished_at"] = now_iso()
            progress = job.get("progress")
            if isinstance(progress, dict):
                progress["phase"] = "cancelled"
            else:
                job["progress"] = {"phase": "cancelled"}
        _terminate_process_tree(proc)
        self.add_log("CANCEL", f"已中止运行中的任务：{job_id}")
        self.broadcast("state", self.snapshot_state())
        return True
