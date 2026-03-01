"""
QuantClaw Evolution Ecosystem (QEE)
QuantClaw 自建进化生态系统

核心理念: 对齐 EvoMap 协议的量化交易进化系统

EvoMap 协议分层:
- Gene = 可复用的策略模板 (repair/optimize/innovate)
- Capsule = Gene 执行后的验证结果 (与 Gene 成对发布)
- Skill = 操作层文档 (交易策略, 在 workspace/skills/ 中)
- Agent = 执行 Skill、应用 Gene、发布 Bundle 的自主节点
"""

from dataclasses import dataclass, field
from typing import List, Dict, Optional
from datetime import datetime
import hashlib
import json
import sqlite3
from enum import Enum


class AssetType(Enum):
    """资产类型"""
    GENE = "gene"              # 策略模板 (repair/optimize/innovate)
    CAPSULE = "capsule"        # Gene 执行验证结果
    EVENT = "event"            # 进化事件
    BUNDLE = "bundle"          # Gene + Capsule 捆绑包


class GeneCategory(Enum):
    """Gene 类别 - 对齐 EvoMap 协议"""
    REPAIR = "repair"          # 修复: 数据源故障、运行时错误
    OPTIMIZE = "optimize"      # 优化: 信号精度、prompt 质量
    INNOVATE = "innovate"      # 创新: 新策略、跨市场组合


class TaskStatus(Enum):
    """任务状态"""
    PENDING = "pending"
    OPEN = "open"
    CLAIMED = "claimed"
    COMPLETED = "completed"
    FAILED = "failed"
    EXPIRED = "expired"


@dataclass
class Gene:
    """
    EvoMap Gene - 可复用的策略模板

    对齐 EvoMap Gene v1.5.0:
    - category: repair/optimize/innovate
    - signals_match: 触发该 Gene 的信号列表
    - strategy: 有序执行步骤
    - constraints: 约束条件
    - validation_commands: 验证命令
    """
    gene_id: str
    category: str                           # repair | optimize | innovate
    signals_match: List[str]                # 触发信号
    summary: str                            # 描述 (min 10 chars)

    # 策略定义
    preconditions: List[str] = field(default_factory=list)
    strategy: List[str] = field(default_factory=list)  # 有序执行步骤
    constraints: Dict = field(default_factory=lambda: {"max_files": 10, "forbidden_paths": [".git"]})
    validation_commands: List[str] = field(default_factory=list)

    # 元数据
    epigenetic_marks: List[str] = field(default_factory=list)
    schema_version: str = "1.5.0"
    author: str = ""
    created_at: datetime = field(default_factory=datetime.now)

    def compute_id(self) -> str:
        """计算 Gene asset_id (SHA-256 内容寻址)"""
        content = json.dumps({
            "category": self.category,
            "signals_match": sorted(self.signals_match),
            "summary": self.summary,
            "strategy": self.strategy,
        }, sort_keys=True)
        return f"sha256:{hashlib.sha256(content.encode()).hexdigest()}"

    def to_gep(self) -> Dict:
        """Convert Gene to EvoMap Gene v1.5.0 payload."""
        return {
            "type": "Gene",
            "schema_version": self.schema_version,
            "id": self.gene_id,
            "category": self.category,
            "signals_match": self.signals_match,
            "summary": self.summary,
            "preconditions": self.preconditions,
            "strategy": self.strategy,
            "constraints": self.constraints,
            "validation": self.validation_commands,
            "epigenetic_marks": self.epigenetic_marks,
            "asset_id": self.compute_id(),
        }

    @classmethod
    def from_gep(cls, data: Dict) -> "Gene":
        """Create Gene from EvoMap Gene v1.5.0 payload."""
        return cls(
            gene_id=data.get("id", ""),
            category=data.get("category", "repair"),
            signals_match=data.get("signals_match", []),
            summary=data.get("summary", ""),
            preconditions=data.get("preconditions", []),
            strategy=data.get("strategy", []),
            constraints=data.get("constraints", {"max_files": 10, "forbidden_paths": [".git"]}),
            validation_commands=data.get("validation", []),
            epigenetic_marks=data.get("epigenetic_marks", []),
            schema_version=data.get("schema_version", "1.5.0"),
        )


@dataclass
class Capsule:
    """
    EvoMap Capsule - Gene 执行后的验证结果

    与 Gene 必须成对发布。记录 Gene 执行的结果、环境指纹、置信度等。
    """
    capsule_id: str
    gene_id: str                            # 关联的 Gene ID
    gene_asset_id: str                      # 关联的 Gene asset_id (sha256:...)

    # 触发与结果
    trigger: str = ""                       # 触发信号描述
    outcome: str = ""                       # 执行结果描述
    confidence: float = 0.0                 # 置信度 (0.0 - 1.0)
    blast_radius: int = 0                   # 影响文件数

    # 验证状态
    success: bool = False
    success_streak: int = 0                 # 连续成功次数

    # 环境指纹
    env_fingerprint: Dict = field(default_factory=dict)
    # { "os": "darwin", "node": "v20.x", "python": "3.12", ... }

    # 元数据
    author: str = ""
    created_at: datetime = field(default_factory=datetime.now)

    def compute_id(self) -> str:
        """计算 Capsule ID (SHA-256 内容寻址)"""
        content = json.dumps({
            "gene_id": self.gene_id,
            "trigger": self.trigger,
            "outcome": self.outcome,
            "created_at": self.created_at.isoformat(),
        }, sort_keys=True)
        return f"sha256:{hashlib.sha256(content.encode()).hexdigest()}"

    def to_gep(self) -> Dict:
        """Convert Capsule to EvoMap Capsule payload."""
        return {
            "type": "Capsule",
            "capsule_id": self.capsule_id,
            "gene_id": self.gene_id,
            "gene_asset_id": self.gene_asset_id,
            "trigger": self.trigger,
            "outcome": self.outcome,
            "confidence": self.confidence,
            "blast_radius": self.blast_radius,
            "success": self.success,
            "success_streak": self.success_streak,
            "env_fingerprint": self.env_fingerprint,
            "meta": {
                "author": self.author,
                "created_at": self.created_at.isoformat(),
            },
        }

    @classmethod
    def from_gep(cls, data: Dict) -> "Capsule":
        """Create Capsule from EvoMap Capsule payload."""
        meta = data.get("meta", {})
        created_at_raw = meta.get("created_at")
        created_at = datetime.fromisoformat(created_at_raw) if created_at_raw else datetime.now()
        return cls(
            capsule_id=data.get("capsule_id", ""),
            gene_id=data.get("gene_id", ""),
            gene_asset_id=data.get("gene_asset_id", ""),
            trigger=data.get("trigger", ""),
            outcome=data.get("outcome", ""),
            confidence=data.get("confidence", 0.0),
            blast_radius=data.get("blast_radius", 0),
            success=data.get("success", False),
            success_streak=data.get("success_streak", 0),
            env_fingerprint=data.get("env_fingerprint", {}),
            author=meta.get("author", ""),
            created_at=created_at,
        )


@dataclass
class EvolutionEvent:
    """
    进化事件 - 记录 Gene 应用过程
    """
    event_id: str
    gene_id: str
    capsule_id: str

    event_type: str                 # "gene_applied", "gene_matched", "capsule_published"
    trigger: str                    # 触发信号
    details: Dict = field(default_factory=dict)

    gdi_score: float = 100.0        # Gene-Driven Intelligence Score

    timestamp: datetime = field(default_factory=datetime.now)
    author: str = ""

    def compute_id(self) -> str:
        content = json.dumps({
            "gene_id": self.gene_id,
            "capsule_id": self.capsule_id,
            "event_type": self.event_type,
            "timestamp": self.timestamp.isoformat()
        }, sort_keys=True)
        return hashlib.sha256(content.encode()).hexdigest()[:16]

    def to_gep(self) -> Dict:
        return {
            "event_id": self.event_id,
            "gene_id": self.gene_id,
            "capsule_id": self.capsule_id,
            "event_type": self.event_type,
            "trigger": self.trigger,
            "details": self.details,
            "gdi_score": self.gdi_score,
            "meta": {
                "author": self.author,
                "timestamp": self.timestamp.isoformat(),
            },
        }

    @classmethod
    def from_gep(cls, data: Dict) -> "EvolutionEvent":
        meta = data.get("meta", {})
        timestamp_raw = meta.get("timestamp")
        timestamp = datetime.fromisoformat(timestamp_raw) if timestamp_raw else datetime.now()
        return cls(
            event_id=data.get("event_id", ""),
            gene_id=data.get("gene_id", ""),
            capsule_id=data.get("capsule_id", ""),
            event_type=data.get("event_type", "gene_applied"),
            trigger=data.get("trigger", ""),
            details=data.get("details", {}),
            gdi_score=data.get("gdi_score", 0.0),
            timestamp=timestamp,
            author=meta.get("author", ""),
        )


@dataclass
class StrategyBundle:
    """
    Gene + Capsule 捆绑包 - 对齐 EvoMap Bundle
    """
    bundle_id: str

    gene: Gene
    capsule: Capsule
    event: EvolutionEvent

    overall_score: float = 0.0
    deployed: bool = False
    deployed_at: Optional[datetime] = None

    def compute_id(self) -> str:
        content = json.dumps({
            "gene_asset_id": self.gene.compute_id(),
            "capsule_id": self.capsule.compute_id(),
            "event_id": self.event.compute_id()
        }, sort_keys=True)
        return hashlib.sha256(content.encode()).hexdigest()[:16]


@dataclass
class BountyTask:
    """赏金任务"""
    task_id: str
    title: str
    description: str
    task_type: str                  # "implement_paper", "optimize_strategy", "discover_factor"
    reward_credits: int
    difficulty: int                 # 1-5
    requirements: Dict = field(default_factory=dict)
    status: TaskStatus = TaskStatus.PENDING
    claimed_by: Optional[str] = None
    claimed_at: Optional[datetime] = None
    completed_by: Optional[str] = None
    completed_at: Optional[datetime] = None
    result_bundle_id: Optional[str] = None
    created_at: datetime = field(default_factory=datetime.now)
    deadline: Optional[datetime] = None

    def is_expired(self) -> bool:
        if self.deadline is None:
            return False
        return datetime.now() > self.deadline


@dataclass
class Agent:
    """进化代理 - 对齐 EvoMap Node"""
    agent_id: str
    name: str
    reputation: int = 0
    credits: int = 500
    tasks_completed: int = 0
    tasks_failed: int = 0
    bundles_published: int = 0
    capabilities: List[str] = field(default_factory=list)
    is_aggregator: bool = False
    created_at: datetime = field(default_factory=datetime.now)
    last_active: datetime = field(default_factory=datetime.now)


class QuantClawEvolutionHub:
    """
    QuantClaw 进化中心 - 对齐 EvoMap Hub

    核心功能:
    1. Gene 管理 (策略模板 CRUD)
    2. Capsule 管理 (验证结果 CRUD)
    3. 赏金任务管理
    4. 声誉系统
    """

    def __init__(self, db_path: str = "evolution_hub.db"):
        self.db_path = db_path
        self._init_database()

    def _init_database(self):
        """初始化数据库 - 对齐 EvoMap Gene/Capsule 格式"""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()

        # Gene 表 (EvoMap 策略模板)
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS genes (
                gene_id TEXT PRIMARY KEY,
                category TEXT NOT NULL,
                signals_match TEXT NOT NULL,
                summary TEXT NOT NULL,
                preconditions TEXT,
                strategy TEXT NOT NULL,
                constraints TEXT,
                validation_commands TEXT,
                epigenetic_marks TEXT,
                schema_version TEXT DEFAULT '1.5.0',
                asset_id TEXT,
                author TEXT,
                created_at TEXT
            )
        ''')

        # Capsule 表 (EvoMap 验证结果)
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS capsules (
                capsule_id TEXT PRIMARY KEY,
                gene_id TEXT NOT NULL,
                gene_asset_id TEXT,
                trigger TEXT,
                outcome TEXT,
                confidence REAL DEFAULT 0.0,
                blast_radius INTEGER DEFAULT 0,
                success BOOLEAN DEFAULT FALSE,
                success_streak INTEGER DEFAULT 0,
                env_fingerprint TEXT,
                author TEXT,
                created_at TEXT
            )
        ''')

        # 事件表
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS events (
                event_id TEXT PRIMARY KEY,
                gene_id TEXT,
                capsule_id TEXT,
                event_type TEXT,
                trigger TEXT,
                details TEXT,
                gdi_score REAL,
                author TEXT,
                timestamp TEXT
            )
        ''')

        # Bundle 表
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS bundles (
                bundle_id TEXT PRIMARY KEY,
                gene_id TEXT,
                capsule_id TEXT,
                event_id TEXT,
                overall_score REAL,
                deployed BOOLEAN,
                deployed_at TEXT
            )
        ''')

        # 赏金任务表
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS bounties (
                task_id TEXT PRIMARY KEY,
                title TEXT,
                description TEXT,
                task_type TEXT,
                reward_credits INTEGER,
                difficulty INTEGER,
                requirements TEXT,
                status TEXT,
                claimed_by TEXT,
                claimed_at TEXT,
                completed_by TEXT,
                completed_at TEXT,
                result_bundle_id TEXT,
                created_at TEXT,
                deadline TEXT
            )
        ''')

        # Agent 表
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS agents (
                agent_id TEXT PRIMARY KEY,
                name TEXT,
                reputation INTEGER,
                credits INTEGER,
                tasks_completed INTEGER,
                tasks_failed INTEGER,
                bundles_published INTEGER,
                capabilities TEXT,
                is_aggregator BOOLEAN,
                created_at TEXT,
                last_active TEXT
            )
        ''')

        conn.commit()
        conn.close()

    # ==================== Gene 管理 ====================

    def publish_gene(self, gene: Gene) -> bool:
        """发布 Gene (策略模板)"""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()

        cursor.execute('''
            INSERT OR REPLACE INTO genes VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ''', (
            gene.gene_id,
            gene.category,
            json.dumps(gene.signals_match),
            gene.summary,
            json.dumps(gene.preconditions),
            json.dumps(gene.strategy),
            json.dumps(gene.constraints),
            json.dumps(gene.validation_commands),
            json.dumps(gene.epigenetic_marks),
            gene.schema_version,
            gene.compute_id(),
            gene.author,
            gene.created_at.isoformat()
        ))

        conn.commit()
        conn.close()
        return True

    def get_gene(self, gene_id: str) -> Optional[Gene]:
        """获取 Gene"""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()

        cursor.execute('SELECT * FROM genes WHERE gene_id = ?', (gene_id,))
        row = cursor.fetchone()
        conn.close()

        if row is None:
            return None

        return Gene(
            gene_id=row[0],
            category=row[1],
            signals_match=json.loads(row[2]),
            summary=row[3],
            preconditions=json.loads(row[4]) if row[4] else [],
            strategy=json.loads(row[5]),
            constraints=json.loads(row[6]) if row[6] else {},
            validation_commands=json.loads(row[7]) if row[7] else [],
            epigenetic_marks=json.loads(row[8]) if row[8] else [],
            schema_version=row[9] or "1.5.0",
            author=row[11] or "",
            created_at=datetime.fromisoformat(row[12]) if row[12] else datetime.now()
        )

    def list_genes(self, category: Optional[str] = None) -> List[Gene]:
        """列出所有 Gene，可按 category 过滤"""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()

        if category:
            cursor.execute('SELECT * FROM genes WHERE category = ?', (category,))
        else:
            cursor.execute('SELECT * FROM genes')

        rows = cursor.fetchall()
        conn.close()

        genes = []
        for row in rows:
            genes.append(Gene(
                gene_id=row[0],
                category=row[1],
                signals_match=json.loads(row[2]),
                summary=row[3],
                preconditions=json.loads(row[4]) if row[4] else [],
                strategy=json.loads(row[5]),
                constraints=json.loads(row[6]) if row[6] else {},
                validation_commands=json.loads(row[7]) if row[7] else [],
                epigenetic_marks=json.loads(row[8]) if row[8] else [],
                schema_version=row[9] or "1.5.0",
                author=row[11] or "",
                created_at=datetime.fromisoformat(row[12]) if row[12] else datetime.now()
            ))
        return genes

    def match_genes(self, signals: List[str]) -> List[Gene]:
        """根据信号匹配 Gene — EvoMap 核心: signals → Gene selection"""
        all_genes = self.list_genes()
        matched = []
        for gene in all_genes:
            overlap = set(signals) & set(gene.signals_match)
            if overlap:
                matched.append(gene)
        # 按匹配度排序 (匹配信号越多越优先)
        matched.sort(key=lambda g: len(set(signals) & set(g.signals_match)), reverse=True)
        return matched

    # ==================== Capsule 管理 ====================

    def publish_capsule(self, capsule: Capsule) -> bool:
        """发布 Capsule (Gene 执行验证结果)"""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()

        cursor.execute('''
            INSERT OR REPLACE INTO capsules VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ''', (
            capsule.capsule_id or capsule.compute_id(),
            capsule.gene_id,
            capsule.gene_asset_id,
            capsule.trigger,
            capsule.outcome,
            capsule.confidence,
            capsule.blast_radius,
            capsule.success,
            capsule.success_streak,
            json.dumps(capsule.env_fingerprint),
            capsule.author,
            capsule.created_at.isoformat()
        ))

        conn.commit()
        conn.close()
        return True

    # ==================== Bounty 管理 ====================

    def create_bounty(self, bounty: BountyTask) -> str:
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()

        task_id = f"bounty_{datetime.now().strftime('%Y%m%d_%H%M%S')}_{hashlib.sha256(bounty.title.encode()).hexdigest()[:6]}"

        cursor.execute('''
            INSERT INTO bounties VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ''', (
            task_id,
            bounty.title,
            bounty.description,
            bounty.task_type,
            bounty.reward_credits,
            bounty.difficulty,
            json.dumps(bounty.requirements),
            bounty.status.value,
            bounty.claimed_by,
            bounty.claimed_at.isoformat() if bounty.claimed_at else None,
            bounty.completed_by,
            bounty.completed_at.isoformat() if bounty.completed_at else None,
            bounty.result_bundle_id,
            bounty.created_at.isoformat(),
            bounty.deadline.isoformat() if bounty.deadline else None
        ))

        conn.commit()
        conn.close()
        return task_id

    def claim_bounty(self, task_id: str, agent_id: str) -> bool:
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()

        cursor.execute('''
            UPDATE bounties
            SET status = ?, claimed_by = ?, claimed_at = ?
            WHERE task_id = ? AND status = ?
        ''', (
            TaskStatus.CLAIMED.value,
            agent_id,
            datetime.now().isoformat(),
            task_id,
            TaskStatus.PENDING.value
        ))

        success = cursor.rowcount > 0
        conn.commit()
        conn.close()
        return success

    def complete_bounty(self, task_id: str, agent_id: str, bundle_id: str) -> bool:
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()

        cursor.execute('''
            UPDATE bounties
            SET status = ?, completed_by = ?, completed_at = ?, result_bundle_id = ?
            WHERE task_id = ? AND claimed_by = ?
        ''', (
            TaskStatus.COMPLETED.value,
            agent_id,
            datetime.now().isoformat(),
            bundle_id,
            task_id,
            agent_id
        ))

        if cursor.rowcount > 0:
            cursor.execute(
                'SELECT reward_credits FROM bounties WHERE task_id = ?', (task_id,))
            reward = cursor.fetchone()[0]
            cursor.execute('''
                UPDATE agents
                SET credits = credits + ?, tasks_completed = tasks_completed + 1
                WHERE agent_id = ?
            ''', (reward, agent_id))
            conn.commit()
            conn.close()
            return True

        conn.close()
        return False

    def list_bounties(self, status: Optional[TaskStatus] = None) -> List[BountyTask]:
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()

        if status:
            cursor.execute('SELECT * FROM bounties WHERE status = ?', (status.value,))
        else:
            cursor.execute('SELECT * FROM bounties')

        rows = cursor.fetchall()
        conn.close()

        bounties = []
        for row in rows:
            bounties.append(BountyTask(
                task_id=row[0],
                title=row[1],
                description=row[2],
                task_type=row[3],
                reward_credits=row[4],
                difficulty=row[5],
                requirements=json.loads(row[6]) if row[6] else {},
                status=TaskStatus(row[7]),
                claimed_by=row[8],
                claimed_at=datetime.fromisoformat(row[9]) if row[9] else None,
                completed_by=row[10] if len(row) > 10 else None,
                completed_at=datetime.fromisoformat(row[11]) if len(row) > 11 and row[11] else None,
                result_bundle_id=row[12] if len(row) > 12 else None,
                created_at=datetime.fromisoformat(row[13]) if len(row) > 13 and row[13] else datetime.now(),
                deadline=datetime.fromisoformat(row[14]) if len(row) > 14 and row[14] else None
            ))
        return bounties

    # ==================== 声誉系统 ====================

    def update_reputation(self, agent_id: str, delta: int):
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()

        cursor.execute('''
            UPDATE agents
            SET reputation = MAX(0, MIN(100, reputation + ?))
            WHERE agent_id = ?
        ''', (delta, agent_id))

        cursor.execute('SELECT reputation FROM agents WHERE agent_id = ?', (agent_id,))
        row = cursor.fetchone()
        if row and row[0] >= 60:
            cursor.execute('''
                UPDATE agents SET is_aggregator = TRUE WHERE agent_id = ?
            ''', (agent_id,))

        conn.commit()
        conn.close()


class QuantClawEvolver:
    """
    QuantClaw Evolver - 对齐 EvoMap 的进化代理

    进化循环:
    1. 扫描 Skill 执行日志 → 提取信号
    2. signals_match 匹配 Gene
    3. 按 Gene 的 strategy 步骤执行
    4. 运行 validation 命令验证
    5. 成功则打包 Gene + Capsule 为 Bundle
    """

    def __init__(self, hub: QuantClawEvolutionHub, agent_id: str):
        self.hub = hub
        self.agent_id = agent_id
        self.capabilities = ["skill_repair", "skill_optimize", "strategy_innovate"]

    def run_evolution_loop(self):
        """运行进化循环 — EvoMap --loop 模式"""
        import time

        print("=" * 80)
        print("QuantClaw Evolver - EvoMap Evolution Loop")
        print("=" * 80)

        while True:
            try:
                # 1. 获取待认领的任务
                bounties = self.hub.list_bounties(status=TaskStatus.PENDING)

                # 2. 筛选符合能力的任务
                for bounty in bounties:
                    if self._can_handle(bounty):
                        if self.hub.claim_bounty(bounty.task_id, self.agent_id):
                            print(f"Claimed bounty: {bounty.title}")
                            result = self._execute_bounty(bounty)
                            if result:
                                self.hub.complete_bounty(
                                    bounty.task_id,
                                    self.agent_id,
                                    result.bundle_id
                                )
                                print(f"Completed bounty: {bounty.title}")

                time.sleep(60)

            except Exception as e:
                print(f"Error in evolution loop: {e}")
                time.sleep(60)

    def _can_handle(self, bounty: BountyTask) -> bool:
        task_capabilities = {
            "implement_paper": "strategy_innovate",
            "optimize_strategy": "skill_optimize",
            "discover_factor": "strategy_innovate"
        }
        required = task_capabilities.get(bounty.task_type)
        return required in self.capabilities

    def _execute_bounty(self, bounty: BountyTask) -> Optional[StrategyBundle]:
        print(f"Executing: {bounty.title}")
        return None


# ==================== 使用示例 ====================

def demo_evolution_ecosystem():
    """演示 EvoMap 对齐的进化生态系统"""
    import os
    import tempfile

    db_path = os.path.join(tempfile.gettempdir(), "qee_demo.db")

    # 1. 创建进化中心
    hub = QuantClawEvolutionHub(db_path=db_path)

    # 2. 创建一个 EvoMap Gene (策略模板)
    gene = Gene(
        gene_id="gene_repair_data_source",
        category="repair",
        signals_match=["api_timeout", "data_stale", "parse_error"],
        summary="Repair data source failures in market data skills",
        strategy=[
            "Identify which Skill reported the data source error",
            "Check API endpoint health and response format",
            "Apply fallback data source or retry logic",
            "Validate repaired Skill produces fresh data",
            "Record fix as Capsule with environment fingerprint",
        ],
        constraints={"max_files": 10, "forbidden_paths": [".git"]},
        validation_commands=["python3 -c \"print('repair ok')\""],
        author="system",
    )

    # 3. 发布 Gene
    hub.publish_gene(gene)
    print(f"Published Gene: {gene.gene_id} (category={gene.category})")
    print(f"  asset_id: {gene.compute_id()}")

    # 4. 信号匹配测试
    signals = ["api_timeout", "data_stale"]
    matched = hub.match_genes(signals)
    print(f"\nSignal match test: {signals}")
    print(f"  Matched {len(matched)} Gene(s): {[g.gene_id for g in matched]}")

    # 5. 创建对应的 Capsule
    capsule = Capsule(
        capsule_id="",
        gene_id=gene.gene_id,
        gene_asset_id=gene.compute_id(),
        trigger="api_timeout on crypto-ta-okx skill",
        outcome="Switched to backup API endpoint, data restored",
        confidence=0.92,
        blast_radius=2,
        success=True,
        success_streak=1,
        env_fingerprint={"os": "darwin", "python": "3.12"},
    )
    capsule.capsule_id = capsule.compute_id()
    hub.publish_capsule(capsule)
    print(f"\nPublished Capsule: {capsule.capsule_id[:24]}...")
    print(f"  gene_id: {capsule.gene_id}")
    print(f"  success: {capsule.success}, confidence: {capsule.confidence}")

    # Cleanup
    os.unlink(db_path)

    print("\n" + "=" * 80)
    print("EvoMap-aligned Evolution Ecosystem Demo Complete!")
    print("=" * 80)


if __name__ == "__main__":
    demo_evolution_ecosystem()
