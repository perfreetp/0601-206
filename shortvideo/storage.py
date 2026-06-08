import os
import json
import shutil
import uuid
from datetime import datetime
from typing import List, Optional, Dict, Any, Type, TypeVar
from pathlib import Path

from .models import (
    Account, Column, Material, Script, Outline, Caption,
    Cover, Schedule, Stats, Topic, Review, PlatformPackage, PublishLog
)

T = TypeVar("T")


class Workspace:
    ROOT_CONFIG = ".sv_workspace"
    DATA_DIR = "data"
    MATERIALS_DIR = "materials"
    EXPORTS_DIR = "exports"

    def __init__(self, base_path: Optional[str] = None):
        self.base_path = Path(base_path or os.getcwd()).resolve()
        self.data_path = self.base_path / self.DATA_DIR
        self.materials_path = self.base_path / self.MATERIALS_DIR
        self.exports_path = self.base_path / self.EXPORTS_DIR

    @property
    def is_initialized(self) -> bool:
        return (self.base_path / self.ROOT_CONFIG).exists()

    def initialize(self):
        if self.is_initialized:
            return
        (self.base_path / self.ROOT_CONFIG).write_text(
            json.dumps({"created_at": datetime.now().isoformat(), "version": "0.1.0"}, ensure_ascii=False, indent=2),
            encoding="utf-8"
        )
        self.data_path.mkdir(exist_ok=True)
        self.materials_path.mkdir(exist_ok=True)
        self.exports_path.mkdir(exist_ok=True)
        for sub in ["accounts", "columns", "scripts", "materials", "outlines",
                    "captions", "covers", "schedules", "stats", "topics",
                    "reviews", "platform_packages", "publish_logs"]:
            (self.data_path / sub).mkdir(exist_ok=True)

    def _ensure_init(self):
        if not self.is_initialized:
            raise RuntimeError("工作区未初始化，请先运行 sv init")

    def _list_json(self, subdir: str) -> List[Path]:
        path = self.data_path / subdir
        if not path.exists():
            return []
        return sorted(p for p in path.glob("*.json"))

    def _read_json(self, file_path: Path) -> Dict[str, Any]:
        return json.loads(file_path.read_text(encoding="utf-8"))

    def _write_json(self, file_path: Path, data: Dict[str, Any]):
        file_path.parent.mkdir(parents=True, exist_ok=True)
        file_path.write_text(
            json.dumps(data, ensure_ascii=False, indent=2),
            encoding="utf-8"
        )

    def _save(self, subdir: str, obj_id: str, obj: Any):
        self._ensure_init()
        fp = self.data_path / subdir / f"{obj_id}.json"
        self._write_json(fp, obj.to_dict())

    def _load_all(self, subdir: str, cls: Type[T]) -> List[T]:
        self._ensure_init()
        items = []
        for fp in self._list_json(subdir):
            data = self._read_json(fp)
            items.append(cls.from_dict(data))
        return items

    def _load_one(self, subdir: str, obj_id: str, cls: Type[T]) -> Optional[T]:
        self._ensure_init()
        fp = self.data_path / subdir / f"{obj_id}.json"
        if not fp.exists():
            return None
        return cls.from_dict(self._read_json(fp))

    def _delete(self, subdir: str, obj_id: str) -> bool:
        self._ensure_init()
        fp = self.data_path / subdir / f"{obj_id}.json"
        if fp.exists():
            fp.unlink()
            return True
        return False

    # ---- Accounts ----
    def save_account(self, account: Account):
        self._save("accounts", account.name, account)

    def list_accounts(self) -> List[Account]:
        return self._load_all("accounts", Account)

    def get_account(self, name: str) -> Optional[Account]:
        return self._load_one("accounts", name, Account)

    # ---- Columns ----
    def save_column(self, column: Column):
        self._save("columns", column.name, column)

    def list_columns(self, account: Optional[str] = None) -> List[Column]:
        cols = self._load_all("columns", Column)
        if account:
            cols = [c for c in cols if c.account == account]
        return cols

    def get_column(self, name: str) -> Optional[Column]:
        return self._load_one("columns", name, Column)

    # ---- Materials ----
    def save_material(self, material: Material):
        self._save("materials", material.id, material)

    def list_materials(self, mtype: Optional[str] = None) -> List[Material]:
        mats = self._load_all("materials", Material)
        if mtype:
            mats = [m for m in mats if m.type == mtype]
        return mats

    def get_material(self, mid: str) -> Optional[Material]:
        return self._load_one("materials", mid, Material)

    def import_material_file(self, src_path: str, mtype: str, description: str = "",
                             tags: Optional[List[str]] = None) -> Material:
        self._ensure_init()
        src = Path(src_path).resolve()
        if not src.exists():
            raise FileNotFoundError(f"源文件不存在: {src}")
        mid = f"{mtype}_{uuid.uuid4().hex[:8]}"
        ext = src.suffix
        dest_dir = self.materials_path / mtype
        dest_dir.mkdir(parents=True, exist_ok=True)
        dest = dest_dir / f"{mid}{ext}"
        shutil.copy2(src, dest)
        mat = Material(
            id=mid,
            type=mtype,
            path=str(dest.relative_to(self.base_path)),
            description=description,
            tags=tags or []
        )
        self.save_material(mat)
        return mat

    # ---- Scripts ----
    def save_script(self, script: Script):
        self._save("scripts", script.id, script)

    def list_scripts(self, column: Optional[str] = None,
                     date_from: Optional[str] = None,
                     date_to: Optional[str] = None) -> List[Script]:
        scripts = self._load_all("scripts", Script)
        if column:
            scripts = [s for s in scripts if s.column == column]
        if date_from:
            scripts = [s for s in scripts if s.imported_at >= date_from]
        if date_to:
            scripts = [s for s in scripts if s.imported_at <= date_to]
        return scripts

    def get_script(self, sid: str) -> Optional[Script]:
        return self._load_one("scripts", sid, Script)

    def attach_material_to_script(self, script_id: str, material_id: str) -> bool:
        script = self.get_script(script_id)
        if script is None:
            return False
        mat = self.get_material(material_id)
        if mat is None:
            return False
        if material_id not in script.materials:
            script.materials.append(material_id)
            self.save_script(script)
        return True

    def detach_material_from_script(self, script_id: str, material_id: str) -> bool:
        script = self.get_script(script_id)
        if script is None:
            return False
        if material_id in script.materials:
            script.materials.remove(material_id)
            self.save_script(script)
            return True
        return False

    def list_script_materials(self, script_id: str) -> List[Material]:
        script = self.get_script(script_id)
        if script is None:
            return []
        result = []
        for mid in script.materials:
            mat = self.get_material(mid)
            if mat:
                result.append(mat)
        return result

    def import_script_file(self, file_path: str, title: str, column: str,
                           summary: str = "") -> Script:
        self._ensure_init()
        fp = Path(file_path).resolve()
        if not fp.exists():
            raise FileNotFoundError(f"脚本文件不存在: {fp}")
        content = fp.read_text(encoding="utf-8")
        sid = f"script_{uuid.uuid4().hex[:8]}"
        script = Script(
            id=sid,
            title=title,
            column=column,
            content=content,
            summary=summary
        )
        self.save_script(script)
        return script

    # ---- Outlines ----
    def save_outline(self, outline: Outline):
        self._save("outlines", outline.script_id, outline)

    def list_outlines(self) -> List[Outline]:
        return self._load_all("outlines", Outline)

    def get_outline(self, script_id: str) -> Optional[Outline]:
        return self._load_one("outlines", script_id, Outline)

    # ---- Captions ----
    def save_caption(self, caption: Caption):
        self._save("captions", caption.script_id, caption)

    def list_captions(self) -> List[Caption]:
        return self._load_all("captions", Caption)

    def get_caption(self, script_id: str) -> Optional[Caption]:
        return self._load_one("captions", script_id, Caption)

    # ---- Covers ----
    def save_cover(self, cover: Cover):
        self._save("covers", cover.script_id, cover)

    def list_covers(self) -> List[Cover]:
        return self._load_all("covers", Cover)

    def get_cover(self, script_id: str) -> Optional[Cover]:
        return self._load_one("covers", script_id, Cover)

    # ---- Schedules ----
    def save_schedule(self, schedule: Schedule):
        self._save("schedules", schedule.script_id, schedule)

    def list_schedules(self, date_from: Optional[str] = None,
                       date_to: Optional[str] = None,
                       status: Optional[str] = None,
                       platform: Optional[str] = None,
                       script_id: Optional[str] = None,
                       exclude_statuses: Optional[List[str]] = None) -> List[Schedule]:
        scheds = self._load_all("schedules", Schedule)
        if date_from:
            scheds = [s for s in scheds if s.publish_date >= date_from]
        if date_to:
            scheds = [s for s in scheds if s.publish_date <= date_to]
        if status:
            scheds = [s for s in scheds if s.status == status]
        if exclude_statuses:
            scheds = [s for s in scheds if s.status not in exclude_statuses]
        if platform:
            scheds = [s for s in scheds if platform in s.platforms]
        if script_id:
            scheds = [s for s in scheds if s.script_id == script_id]
        return scheds

    def get_schedule(self, script_id: str) -> Optional[Schedule]:
        return self._load_one("schedules", script_id, Schedule)

    def set_schedule_published(self, script_id: str, platform: str,
                               actual_date: str = "", actual_time: str = ""):
        s = self.get_schedule(script_id)
        if s is None:
            return
        if actual_date:
            s.actual_publish_date = actual_date
        if actual_time:
            s.actual_publish_time = actual_time
        # 如果所有平台都发布完毕，整体状态改为 published
        if s.status not in ("published",):
            s.status = "published"
        self.save_schedule(s)

    def delay_schedule(self, script_id: str, delay_days: int, reason: str = ""):
        s = self.get_schedule(script_id)
        if s is None:
            return None
        from datetime import datetime, timedelta
        try:
            d = datetime.strptime(s.publish_date, "%Y-%m-%d")
            new_d = d + timedelta(days=delay_days)
            s.publish_date = new_d.strftime("%Y-%m-%d")
            if reason:
                if s.delay_reason:
                    s.delay_reason = s.delay_reason + "; " + reason
                else:
                    s.delay_reason = reason
            self.save_schedule(s)
            return s.publish_date
        except Exception:
            return None

    def set_schedule_review_completed(self, script_id: str):
        s = self.get_schedule(script_id)
        if s is None:
            return
        if not s.review_completed_at:
            s.review_completed_at = datetime.now().isoformat()
            self.save_schedule(s)

    # ---- Publish Logs ----
    def save_publish_log(self, log: PublishLog):
        self._save("publish_logs", log.id, log)

    def list_publish_logs(self, script_id: Optional[str] = None,
                          platform: Optional[str] = None,
                          action: Optional[str] = None) -> List[PublishLog]:
        logs = self._load_all("publish_logs", PublishLog)
        if script_id:
            logs = [l for l in logs if l.script_id == script_id]
        if platform:
            logs = [l for l in logs if l.platform == platform]
        if action:
            logs = [l for l in logs if l.action == action]
        logs.sort(key=lambda l: l.created_at, reverse=True)
        return logs

    def create_publish_log(self, script_id: str, platform: str, action: str,
                           operator: str = "", note: str = "",
                           actual_publish_date: str = "", actual_publish_time: str = "",
                           delay_days: int = 0, delay_reason: str = "",
                           package_path: str = "") -> PublishLog:
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        log_id = f"pl_{script_id}_{platform}_{ts}_{uuid.uuid4().hex[:4]}"
        log = PublishLog(
            id=log_id, script_id=script_id, platform=platform,
            action=action, operator=operator, note=note,
            actual_publish_date=actual_publish_date,
            actual_publish_time=actual_publish_time,
            delay_days=delay_days, delay_reason=delay_reason,
            package_path=package_path
        )
        self.save_publish_log(log)
        return log

    # ---- Stats ----
    def save_stats(self, stats: Stats):
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        sid = f"{stats.script_id}_{stats.platform}_{ts}_{uuid.uuid4().hex[:4]}"
        self._save("stats", sid, stats)

    def list_stats(self, platform: Optional[str] = None,
                   script_id: Optional[str] = None) -> List[Stats]:
        all_stats = self._load_all("stats", Stats)
        if platform:
            all_stats = [s for s in all_stats if s.platform == platform]
        if script_id:
            all_stats = [s for s in all_stats if s.script_id == script_id]
        return all_stats

    def list_stats_latest(self, platform: Optional[str] = None,
                          script_id: Optional[str] = None) -> List[Stats]:
        """取每个(脚本,平台)组合的最新一条记录"""
        all_stats = self.list_stats(platform=platform, script_id=script_id)
        latest_map = {}
        for s in all_stats:
            key = (s.script_id, s.platform)
            if key not in latest_map or s.recorded_at > latest_map[key].recorded_at:
                latest_map[key] = s
        return list(latest_map.values())

    # ---- Topics ----
    def save_topic(self, topic: Topic):
        self._save("topics", topic.id, topic)

    def list_topics(self, status: Optional[str] = None,
                    priority: Optional[str] = None) -> List[Topic]:
        topics = self._load_all("topics", Topic)
        if status:
            topics = [t for t in topics if t.status == status]
        if priority:
            topics = [t for t in topics if t.priority == priority]
        return topics

    def get_topic(self, tid: str) -> Optional[Topic]:
        return self._load_one("topics", tid, Topic)

    def create_topic(self, title: str, description: str = "",
                     priority: str = "medium", tags: Optional[List[str]] = None) -> Topic:
        self._ensure_init()
        tid = f"topic_{uuid.uuid4().hex[:8]}"
        topic = Topic(
            id=tid,
            title=title,
            description=description,
            priority=priority,
            tags=tags or []
        )
        self.save_topic(topic)
        return topic

    # ---- Reviews ----
    def save_review(self, review: Review):
        review.updated_at = datetime.now().isoformat()
        self._save("reviews", review.script_id, review)

    def get_review(self, script_id: str) -> Optional[Review]:
        r = self._load_one("reviews", script_id, Review)
        if r:
            r.ensure_items()
        return r

    def get_or_create_review(self, script_id: str) -> Review:
        r = self.get_review(script_id)
        if r is None:
            r = Review(script_id=script_id)
            r.ensure_items()
            self.save_review(r)
        return r

    def list_reviews(self) -> List[Review]:
        rs = self._load_all("reviews", Review)
        for r in rs:
            r.ensure_items()
        return rs

    def approve_item(self, script_id: str, item_name: str,
                     comment: str = "", reviewer: str = "") -> bool:
        r = self.get_or_create_review(script_id)
        for item in r.items:
            if item.name == item_name:
                item.status = "approved"
                item.comment = comment
                item.reviewer = reviewer
                item.reviewed_at = datetime.now().isoformat()
                if r.is_fully_approved():
                    r.overall_status = "approved"
                else:
                    r.overall_status = "partial"
                self.save_review(r)
                return True
        return False

    def reject_item(self, script_id: str, item_name: str,
                    comment: str = "", reviewer: str = "") -> bool:
        r = self.get_or_create_review(script_id)
        for item in r.items:
            if item.name == item_name:
                item.status = "rejected"
                item.comment = comment
                item.reviewer = reviewer
                item.reviewed_at = datetime.now().isoformat()
                r.overall_status = "rejected"
                self.save_review(r)
                return True
        return False

    def reset_item(self, script_id: str, item_name: str) -> bool:
        r = self.get_or_create_review(script_id)
        for item in r.items:
            if item.name == item_name:
                item.status = "pending"
                item.comment = ""
                item.reviewed_at = ""
                item.reviewer = ""
                if r.is_fully_approved():
                    r.overall_status = "approved"
                elif any(i.status != "pending" for i in r.items):
                    r.overall_status = "partial"
                else:
                    r.overall_status = "pending"
                self.save_review(r)
                return True
        return False

    # ---- Platform Packages ----
    def save_platform_package(self, pkg: PlatformPackage):
        sid = f"{pkg.script_id}_{pkg.platform}"
        self._save("platform_packages", sid, pkg)

    def get_platform_package(self, script_id: str, platform: str) -> Optional[PlatformPackage]:
        sid = f"{script_id}_{platform}"
        return self._load_one("platform_packages", sid, PlatformPackage)

    def get_or_create_platform_package(self, script_id: str, platform: str) -> PlatformPackage:
        pkg = self.get_platform_package(script_id, platform)
        if pkg is None:
            pkg = PlatformPackage(script_id=script_id, platform=platform)
            self.save_platform_package(pkg)
        return pkg

    def list_platform_packages(self, script_id: Optional[str] = None) -> List[PlatformPackage]:
        pkgs = self._load_all("platform_packages", PlatformPackage)
        if script_id:
            pkgs = [p for p in pkgs if p.script_id == script_id]
        return pkgs
