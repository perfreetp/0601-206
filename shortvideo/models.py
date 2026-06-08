from dataclasses import dataclass, field, asdict
from datetime import datetime, date
from typing import List, Dict, Optional, Any


@dataclass
class Account:
    name: str
    platform: str
    followers: int = 0
    description: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Account":
        return cls(**data)


@dataclass
class Column:
    name: str
    account: str
    description: str = ""
    tags: List[str] = field(default_factory=list)
    frequency: str = "weekly"
    target_duration: int = 300
    created_at: str = field(default_factory=lambda: datetime.now().isoformat())

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Column":
        return cls(**data)


@dataclass
class Material:
    id: str
    type: str
    path: str
    description: str = ""
    tags: List[str] = field(default_factory=list)
    imported_at: str = field(default_factory=lambda: datetime.now().isoformat())

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Material":
        return cls(**data)


@dataclass
class Script:
    id: str
    title: str
    column: str
    content: str
    summary: str = ""
    materials: List[str] = field(default_factory=list)
    imported_at: str = field(default_factory=lambda: datetime.now().isoformat())

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Script":
        return cls(**data)


@dataclass
class OutlinePoint:
    index: int
    title: str
    content: str
    start_time: int = 0
    end_time: int = 0
    key_words: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "OutlinePoint":
        return cls(**data)


@dataclass
class Outline:
    script_id: str
    points: List[OutlinePoint] = field(default_factory=list)
    total_duration: int = 0
    created_at: str = field(default_factory=lambda: datetime.now().isoformat())

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d["points"] = [p.to_dict() for p in self.points]
        return d

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Outline":
        points = [OutlinePoint.from_dict(p) for p in data.get("points", [])]
        data = {**data, "points": points}
        return cls(**data)


@dataclass
class CaptionLine:
    index: int
    start_time: float
    end_time: float
    text: str
    is_corrected: bool = False
    original_text: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "CaptionLine":
        return cls(**data)


@dataclass
class Caption:
    script_id: str
    lines: List[CaptionLine] = field(default_factory=list)
    language: str = "zh-CN"
    created_at: str = field(default_factory=lambda: datetime.now().isoformat())

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d["lines"] = [l.to_dict() for l in self.lines]
        return d

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Caption":
        lines = [CaptionLine.from_dict(l) for l in data.get("lines", [])]
        data = {**data, "lines": lines}
        return cls(**data)


@dataclass
class CoverOption:
    id: str
    title: str
    subtitle: str = ""
    keywords: List[str] = field(default_factory=list)
    style: str = "default"
    is_selected: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "CoverOption":
        return cls(**data)


@dataclass
class Cover:
    script_id: str
    options: List[CoverOption] = field(default_factory=list)
    created_at: str = field(default_factory=lambda: datetime.now().isoformat())

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d["options"] = [o.to_dict() for o in self.options]
        return d

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Cover":
        options = [CoverOption.from_dict(o) for o in data.get("options", [])]
        data = {**data, "options": options}
        return cls(**data)


@dataclass
class Schedule:
    script_id: str
    publish_date: str
    publish_time: str
    platforms: List[str] = field(default_factory=list)
    reminder: bool = True
    reminder_hours_before: int = 24
    status: str = "scheduled"
    notes: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Schedule":
        return cls(**data)


@dataclass
class Stats:
    script_id: str
    platform: str
    views: int = 0
    completion_rate: float = 0.0
    likes: int = 0
    comments: int = 0
    shares: int = 0
    favorites: int = 0
    comment_keywords: List[Dict[str, Any]] = field(default_factory=list)
    recorded_at: str = field(default_factory=lambda: datetime.now().isoformat())

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Stats":
        return cls(**data)


@dataclass
class Topic:
    id: str
    title: str
    description: str = ""
    priority: str = "medium"
    status: str = "pending"
    tags: List[str] = field(default_factory=list)
    created_at: str = field(default_factory=lambda: datetime.now().isoformat())

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Topic":
        return cls(**data)
