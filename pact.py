"""
PactAgent Production Runtime - TGDK.io / OliviaAI
- Progentic situational awareness
- Strict pact enforcement (build, sync, progentic, validate)
- Safe command execution with retries and timeouts
- Deterministic tool protocol (JSON-structured I/O)
- Cross-validation between Mistral / Meta / Copilot outputs
- Optimized for Mistral's agent framework
- GitHub Private Repos via Connectors
- Support: acquisitions@tgdk.io
"""

from __future__ import annotations

import os
import json
import time
import shlex
import uuid
import logging
import traceback
import subprocess
from dataclasses import dataclass, field, asdict
from typing import Any, Dict, List, Optional, Literal, Tuple, Callable

from mistralai import Mistral
from mistralai.models.chat_completion import ChatMessage
from llama_api_client import LlamaAPIClient

logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO"),
    format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
    handlers=[logging.StreamHandler()],
)
logger = logging.getLogger("PactAgent")

@dataclass(frozen=True)
class AgentConfig:
    mistral_model: str = "mistral-large-latest"
    meta_model_default: str = "Llama-4-Maverick-17B-128E-Instruct-FP8"
    meta_fallback_model: str = "muse-spark-1.1"
    max_iterations: int = 8
    action_timeout_sec: int = 120
    copilot_timeout_sec: int = 120
    build_timeout_sec: int = 300
    retry_attempts: int = 3
    retry_backoff_sec: float = 1.5
    enforce_sync: bool = True
    require_build_before_push: bool = True
    require_followups_count: int = 2
    working_dir: str = "."
    allow_dirty_tree: bool = False
    allow_network_tools: bool = True
    support_email: str = "acquisitions@tgdk.io"
    build_allowlist: Tuple[Tuple[str, ...], ...] = (
        ("npm", "run", "build"),
        ("gradle", "build"),
        ("./gradlew", "build"),
        ("cargo", "build"),
        ("make",),
        ("gh", "repo", "list"),
        ("gh", "repo", "view"),
        ("git", "clone"),
        ("git",),
        ("gh", "copilot", "suggest"),
    )

ToolName = Literal["call_meta_brain", "run_copilot_edit", "run_build_check", "github_list_private_repos", "github_view_repo"]

@dataclass
class ToolResult:
    ok: bool
    name: str
    trace_id: str
    data: Any = None
    error: Optional[str] = None
    duration_ms: int = 0
    meta: Dict[str, Any] = field(default_factory=dict)

@dataclass
class ActionRecord:
    iteration: int
    task: str
    action: str
    trace_id: str
    input: Dict[str, Any]
    output: Dict[str, Any]
    timestamp: float = field(default_factory=time.time)

@dataclass
class PactStatus:
    build_ok: bool = False
    sync_ok: bool = True
    progentic_ok: bool = False
    validate_ok: bool = False
    violations: List[str] = field(default_factory=list)

@dataclass
class SituationReport:
    repo_path: str
    branch: Optional[str] = None
    dirty: bool = False
    ahead: Optional[int] = None
    behind: Optional[int] = None
    risk_level: Literal["low", "medium", "high"] = "low"
    touched_sensitive_paths: List[str] = field(default_factory=list)
    pact_status: PactStatus = field(default_factory=PactStatus)
    recommendation: str = "Proceed"

@dataclass
class WorkflowState:
    run_id: str
    iteration: int = 0
    pending_tasks: List[str] = field(default_factory=list)
    completed_tasks: List[str] = field(default_factory=list)
    action_log: List[ActionRecord] = field(default_factory=list)
    followups_generated: int = 0
    last_build_ok: bool = False
    last_validation_ok: bool = False
    halted: bool = False
    halt_reason: Optional[str] = None

def now_ms() -> int:
    return int(time.time() * 1000)

def make_trace_id() -> str:
    return f"pact-{uuid.uuid4().hex[:8]}"

def parse_json_args(maybe_json: Any) -> Dict[str, Any]:
    if isinstance(maybe_json, dict):
        return maybe_json
    if isinstance(maybe_json, str):
        maybe_json = maybe_json.strip()
        if not maybe_json:
            return {}
        try:
            return json.loads(maybe_json)
        except json.JSONDecodeError:
            return {}
    return {}

def with_retries(fn: Callable, attempts: int, backoff: float, *args: Any, **kwargs: Any) -> Any:
    last_err = None
    for i in range(attempts):
        try:
            return fn(*args, **kwargs)
        except Exception as e:
            last_err = e
            if i < attempts - 1:
                sleep_s = backoff * (2 ** i)
                logger.warning("Retry %s/%s in %.2fs after error: %s", i+1, attempts, sleep_s, str(e)[:100])
                time.sleep(sleep_s)
    raise last_err

class SafeRunner:
    def __init__(self, config: AgentConfig):
        self.config = config
    def run(self, cmd: List[str], cwd: Optional[str] = None, timeout: Optional[int] = None, extra_env: Optional[Dict[str,str]] = None) -> ToolResult:
        trace_id = make_trace_id()
        start = now_ms()
        timeout = timeout or self.config.action_timeout_sec
        try:
            env = self._safe_env()
            if extra_env:
                env.update(extra_env)
            result = subprocess.run(cmd, cwd=cwd or self.config.working_dir, timeout=timeout, check=True, capture_output=True, text=True, env=env)
            return ToolResult(ok=True, name="safe_run", trace_id=trace_id, data={"stdout": result.stdout, "stderr": result.stderr, "returncode": result.returncode}, duration_ms=now_ms()-start, meta={"cmd": " ".join(shlex.quote(c) for c in cmd)})
        except subprocess.TimeoutExpired as e:
            return ToolResult(ok=False, name="safe_run", trace_id=trace_id, error=f"Timeout after {timeout}s: {e.cmd}", duration_ms=now_ms()-start, meta={"cmd": " ".join(shlex.quote(c) for c in cmd)})
        except subprocess.CalledProcessError as e:
            return ToolResult(ok=False, name="safe_run", trace_id=trace_id, error=e.stderr or str(e), data={"stdout": e.stdout, "stderr": e.stderr, "returncode": e.returncode}, duration_ms=now_ms()-start, meta={"cmd": " ".join(shlex.quote(c) for c in cmd)})
        except Exception as e:
            return ToolResult(ok=False, name="safe_run", trace_id=trace_id, error=f"{type(e).__name__}: {e}", duration_ms=now_ms()-start, meta={"cmd": " ".join(shlex.quote(c) for c in cmd)})
    @staticmethod
    def _safe_env() -> Dict[str, str]:
        keep = {"PATH","HOME","LANG","LC_ALL","TERM","MISTRAL_API_KEY","LLAMA_API_KEY","GITHUB_TOKEN","GH_TOKEN","SUPPORT_EMAIL"}
        return {k: v for k, v in os.environ.items() if k in keep}

class GitHubConnector:
    def __init__(self, runner: SafeRunner):
        self.runner = runner
    def list_private_repos(self, token: str) -> ToolResult:
        # Allowlisted: gh repo list private
        return self.runner.run(["gh","repo","list","--json","nameWithOwner,visibility,updatedAt,url","--visibility","private","--limit","100"], extra_env={"GITHUB_TOKEN": token, "GH_TOKEN": token})
    def view_repo(self, repo: str, token: str) -> ToolResult:
        return self.runner.run(["gh","repo","view",repo,"--json","name,description,updatedAt,url"], extra_env={"GITHUB_TOKEN": token, "GH_TOKEN": token})

class SituationalAwareness:
    SENSITIVE_PATH_HINTS = ["auth","security","biometric","token","credential","keystore","secrets","password","api_key","private"]
    def __init__(self, runner: SafeRunner, config: AgentConfig):
        self.runner = runner
        self.config = config
    def _git(self, args: List[str], timeout: int = 30) -> ToolResult:
        return self.runner.run(["git"]+args, cwd=self.config.working_dir, timeout=timeout)
    def get_branch(self) -> Optional[str]:
        res = self._git(["rev-parse","--abbrev-ref","HEAD"])
        if not res.ok: return None
        branch = (res.data.get("stdout") or "").strip()
        return branch if branch else None
    def is_dirty(self) -> bool:
        res = self._git(["status","--porcelain"])
        if not res.ok: return True
        return bool((res.data.get("stdout") or "").strip())
    def ahead_behind(self) -> Tuple[Optional[int], Optional[int]]:
        res = self._git(["rev-list","--left-right","--count","HEAD...@{upstream}"])
        if not res.ok: return None,None
        out = (res.data.get("stdout") or "").strip()
        try:
            parts = out.split()
            if len(parts)>=2: return int(parts[0]), int(parts[1])
        except: pass
        return None,None
    def touched_sensitive_paths(self, since: str = "HEAD~1") -> List[str]:
        res = self._git(["diff","--name-only",f"{since}..HEAD"])
        if not res.ok: return []
        files = [f.strip() for f in (res.data.get("stdout") or "").splitlines() if f.strip()]
        return [f for f in files if any(h in f.lower() for h in self.SENSITIVE_PATH_HINTS)]
    def assess(self, pact_status: PactStatus) -> SituationReport:
        branch = self.get_branch()
        dirty = self.is_dirty()
        ahead,behind = self.ahead_behind()
        sensitive = self.touched_sensitive_paths()
        risk = "low"
        if dirty or sensitive: risk="medium"
        if sensitive and not pact_status.validate_ok: risk="high"
        recommendation="Proceed"
        if not pact_status.sync_ok: recommendation="Stop: sync pact violated"
        elif self.config.require_build_before_push and not pact_status.build_ok: recommendation="Run build before any push"
        elif risk=="high": recommendation="Require human review before merge"
        return SituationReport(repo_path=self.config.working_dir, branch=branch, dirty=dirty, ahead=ahead, behind=behind, risk_level=risk, touched_sensitive_paths=sensitive, pact_status=pact_status, recommendation=recommendation)

class PactValidator:
    def __init__(self, config: AgentConfig):
        self.config=config
    def validate_sync(self, outstanding_async_ops: int) -> Tuple[bool,Optional[str]]:
        if not self.config.enforce_sync: return True,None
        if outstanding_async_ops>0: return False,"pact:sync violated - outstanding async ops detected"
        return True,None
    def validate_build(self, build_ok: bool) -> Tuple[bool,Optional[str]]:
        if self.config.require_build_before_push and not build_ok: return False,"pact:build violated - build has not passed"
        return True,None
    def validate_progentic(self, followups: List[str]) -> Tuple[bool,Optional[str]]:
        if len(followups)!=self.config.require_followups_count: return False,f"pact:progentic violated - expected {self.config.require_followups_count} follow-ups, got {len(followups)}"
        return True,None
    def validate_cross(self, verdict: Dict[str,Any]) -> Tuple[bool,Optional[str]]:
        if not verdict.get("ok",False): return False,f"pact:validate violated - {verdict.get('reason','cross-validation failed')}"
        return True,None

class PactAgent:
    SYSTEM_INSTRUCTIONS = """You are a progentic, pact-lattice aware agent. You must satisfy:
- pact:build -> Verify build passes before push.
- pact:sync -> Wait for previous tool result before next action (synchronous).
- pact:progentic -> After each fix, generate exactly 2 follow-up improvement tasks.
- pact:validate -> Cross-validate outputs between Mistral, Meta, and Copilot.
Return ONLY valid JSON for tasks, plans, or tool calls. Be deterministic.
"""
    def __init__(self, config: AgentConfig):
        self.config=config
        self.mistral=Mistral(api_key=os.environ["MISTRAL_API_KEY"])
        self.meta=LlamaAPIClient(api_key=os.environ["LLAMA_API_KEY"])
        self.runner=SafeRunner(config)
        self.sa=SituationalAwareness(self.runner, config)
        self.pacts=PactValidator(config)
        self.github=GitHubConnector(self.runner)
    def call_meta_brain(self, prompt: str, model: Optional[str]=None, temperature: float=0.2, max_tokens: int=4096) -> ToolResult:
        trace_id=make_trace_id()
        start=now_ms()
        model=model or self.config.meta_model_default
        try:
            resp=with_retries(self.meta.chat.completions.create, self.config.retry_attempts, self.config.retry_backoff_sec, model=model, messages=[{"role":"user","content":prompt}], temperature=temperature, max_tokens=max_tokens)
            text=resp.completion_message.content.text
            return ToolResult(ok=True, name="call_meta_brain", trace_id=trace_id, data={"text":text,"model":model}, duration_ms=now_ms()-start)
        except Exception as e:
            if model!=self.config.meta_fallback_model:
                logger.warning(f"Falling back to {self.config.meta_fallback_model} after error: {e}")
                return self.call_meta_brain(prompt, model=self.config.meta_fallback_model, temperature=temperature, max_tokens=max_tokens)
            return ToolResult(ok=False, name="call_meta_brain", trace_id=trace_id, error=f"{type(e).__name__}: {e}", duration_ms=now_ms()-start)
    def run_copilot_edit(self, instruction: str, file_path: Optional[str]=None, timeout: Optional[int]=None) -> ToolResult:
        cmd=["gh","copilot","suggest","-t","shell",instruction]
        if file_path: cmd+=["--file",file_path]
        return self.runner.run(cmd, cwd=self.config.working_dir, timeout=timeout or self.config.copilot_timeout_sec)
    def run_build_check(self, command: str="npm run build") -> ToolResult:
        tokenized=tuple(shlex.split(command))
        if tokenized not in self.config.build_allowlist:
            return ToolResult(ok=False, name="run_build_check", trace_id=make_trace_id(), error=f"Disallowed build command: {command}", meta={"allowlist":[list(x) for x in self.config.build_allowlist]})
        return self.runner.run(list(tokenized), cwd=self.config.working_dir, timeout=self.config.build_timeout_sec)
    def github_list_private_repos(self, token: Optional[str]=None) -> ToolResult:
        t=token or os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
        if not t: return ToolResult(ok=False, name="github_list_private_repos", trace_id=make_trace_id(), error="No GITHUB_TOKEN set. Export GITHUB_TOKEN=ghp_... with repo scope")
        return self.github.list_private_repos(t)
    def cross_validate(self, task: str, mistral_output: str, meta_output: str, copilot_output: str) -> Dict[str,Any]:
        prompt=f"""Task: {task}
Compare outputs from three systems and return ONLY valid JSON:
{{
  "ok": true|false,
  "agreement_score": 0..100,
  "risks": ["string"],
  "chosen_plan": "string",
  "reason": "string"
}}
MISTRAL_OUTPUT:
{mistral_output}

META_OUTPUT:
{meta_output}

COPILOT_OUTPUT:
{copilot_output}
"""
        try:
            rsp=self.mistral.chat.complete(model=self.config.mistral_model, messages=[ChatMessage(role="system",content="Return ONLY valid JSON."),ChatMessage(role="user",content=prompt)], temperature=0.0)
            txt=rsp.choices[0].message.content
            obj=json.loads(txt)
            if not isinstance(obj,dict) or "ok" not in obj: raise ValueError("Invalid adjudication schema")
            return obj
        except Exception as e:
            return {"ok":False,"agreement_score":0,"risks":["validator_error"],"chosen_plan":"","reason":str(e)}
    def generate_followups(self, task: str, context: str) -> List[str]:
        prompt=f"""Generate exactly 2 follow-up improvement tasks for the completed task.
Return ONLY valid JSON:
{{"follow_ups": ["task 1", "task 2"]}}

Completed task: {task}
Context:
{context}
"""
        for _ in range(self.config.retry_attempts):
            rsp=self.mistral.chat.complete(model=self.config.mistral_model, messages=[ChatMessage(role="system",content="Return ONLY valid JSON with exactly 2 non-empty strings in 'follow_ups'."),ChatMessage(role="user",content=prompt)], temperature=0.2)
            txt=rsp.choices[0].message.content
            try:
                obj=json.loads(txt)
                arr=obj.get("follow_ups",[])
                if isinstance(arr,list) and len(arr)==2 and all(isinstance(x,str) and x.strip() for x in arr):
                    return [x.strip() for x in arr]
            except: pass
        raise RuntimeError("Failed to generate exactly 2 follow-up tasks after retries")
    def plan_next_action(self, task: str) -> Dict[str,Any]:
        prompt=f"""You must pick exactly ONE next tool action for this task.
Allowed tools:
1) call_meta_brain {{ "prompt": string, "model": optional string }}
2) run_copilot_edit {{ "instruction": string, "file_path": optional string, "timeout": optional int }}
3) run_build_check {{ "command": optional string }}
4) github_list_private_repos {{}}

Return ONLY valid JSON:
{{
  "tool": "call_meta_brain|run_copilot_edit|run_build_check|github_list_private_repos",
  "arguments": {{...}},
  "rationale": "short string"
}}

Task: {task}
"""
        rsp=self.mistral.chat.complete(model=self.config.mistral_model, messages=[ChatMessage(role="system",content=self.SYSTEM_INSTRUCTIONS),ChatMessage(role="user",content=prompt)], temperature=0.1)
        txt=rsp.choices[0].message.content
        try:
            obj=json.loads(txt)
            if obj.get("tool") not in {"call_meta_brain","run_copilot_edit","run_build_check","github_list_private_repos"}: raise ValueError(f"Invalid tool: {obj.get('tool')}")
            if not isinstance(obj.get("arguments"),dict): raise ValueError("arguments must be an object")
            return obj
        except Exception as e:
            raise RuntimeError(f"Invalid plan JSON: {e}\nResponse: {txt}")
    def execute_tool(self, tool: str, arguments: Dict[str,Any]) -> ToolResult:
        if tool=="call_meta_brain": return self.call_meta_brain(**arguments)
        if tool=="run_copilot_edit": return self.run_copilot_edit(**arguments)
        if tool=="run_build_check": return self.run_build_check(**arguments)
        if tool=="github_list_private_repos": return self.github_list_private_repos(**arguments)
        return ToolResult(ok=False, name=tool, trace_id=make_trace_id(), error=f"Unknown tool: {tool}")
    def run(self, initial_task: str) -> Dict[str,Any]:
        state=WorkflowState(run_id=make_trace_id(), pending_tasks=[initial_task])
        pact=PactStatus()
        while state.pending_tasks and state.iteration < self.config.max_iterations and not state.halted:
            task=state.pending_tasks.pop(0)
            state.iteration+=1
            logger.info("[%s] Iteration %d | Task: %s", state.run_id, state.iteration, task[:50]+"..." if len(task)>50 else task)
            sync_ok,sync_err=self.pacts.validate_sync(outstanding_async_ops=0)
            pact.sync_ok=sync_ok
            if not sync_ok:
                pact.violations.append(sync_err or "sync violation")
                state.halted=True
                state.halt_reason=sync_err
                break
            report_pre=self.sa.assess(pact)
            logger.info("[%s] Situation(pre): risk=%s, recommendation=%s", state.run_id, report_pre.risk_level, report_pre.recommendation)
            try:
                plan=self.plan_next_action(task)
                tool=plan["tool"]
                arguments=plan["arguments"]
                logger.info("[%s] Planned action: %s | Args: %s", state.run_id, tool, json.dumps(arguments)[:100])
                result=self.execute_tool(tool, arguments)
                state.action_log.append(ActionRecord(iteration=state.iteration, task=task, action=tool, trace_id=result.trace_id, input=arguments, output=asdict(result)))
                if not result.ok:
                    state.halted=True
                    state.halt_reason=f"Tool failed: {tool} - {result.error}"
                    pact.violations.append(state.halt_reason)
                    break
                if tool=="run_build_check":
                    state.last_build_ok=result.ok
                    pact.build_ok=result.ok
                mistral_output=json.dumps(plan)
                meta_output=result.data.get("text","") if tool=="call_meta_brain" else ""
                copilot_output=result.data.get("stdout","") if tool in ("run_copilot_edit","run_build_check","github_list_private_repos") else ""
                verdict={"ok":True}
                if meta_output or copilot_output:
                    verdict=self.cross_validate(task=task, mistral_output=mistral_output, meta_output=meta_output, copilot_output=copilot_output)
                    cross_ok,cross_err=self.pacts.validate_cross(verdict)
                    pact.validate_ok=cross_ok
                    state.last_validation_ok=cross_ok
                    if not cross_ok:
                        pact.violations.append(cross_err or "cross-validation failed")
                        state.halted=True
                        state.halt_reason=cross_err
                        break
                followups=self.generate_followups(task, context=json.dumps({"verdict": verdict if meta_output or copilot_output else None, "tool_result": asdict(result)}))
                prog_ok,prog_err=self.pacts.validate_progentic(followups)
                pact.progentic_ok=prog_ok
                if not prog_ok:
                    pact.violations.append(prog_err or "progentic violation")
                    state.halted=True
                    state.halt_reason=prog_err
                    break
                state.followups_generated+=len(followups)
                state.pending_tasks.extend(followups)
                state.completed_tasks.append(task)
                if tool=="run_copilot_edit":
                    build=self.run_build_check("npm run build")
                    state.action_log.append(ActionRecord(iteration=state.iteration, task=task, action="run_build_check", trace_id=build.trace_id, input={"command":"npm run build"}, output=asdict(build)))
                    state.last_build_ok=build.ok
                    pact.build_ok=build.ok
                    build_ok,build_err=self.pacts.validate_build(build.ok)
                    if not build_ok:
                        pact.violations.append(build_err or "build violation")
                        state.halted=True
                        state.halt_reason=build_err
                        break
                report_post=self.sa.assess(pact)
                logger.info("[%s] Situation(post): risk=%s, recommendation=%s", state.run_id, report_post.risk_level, report_post.recommendation)
            except Exception as e:
                state.halted=True
                state.halt_reason=f"{type(e).__name__}: {e}"
                pact.violations.append(state.halt_reason)
                logger.error("[%s] Iteration failed: %s\n%s", state.run_id, e, traceback.format_exc())
                break
        summary={"run_id":state.run_id,"iterations":state.iteration,"completed_count":len(state.completed_tasks),"pending_count":len(state.pending_tasks),"followups_generated":state.followups_generated,"halted":state.halted,"halt_reason":state.halt_reason,"pact":asdict(pact),"final_situation":asdict(self.sa.assess(pact)),"support_email":self.config.support_email}
        return {"summary":summary,"state":asdict(state)}

if __name__=="__main__":
    import argparse
    parser=argparse.ArgumentParser(description="PactAgent Production Runtime")
    parser.add_argument("task", type=str, help="Initial task for the agent")
    parser.add_argument("--working-dir", type=str, default=".", help="Working directory")
    parser.add_argument("--max-iter", type=int, default=6, help="Max iterations")
    args=parser.parse_args()
    cfg=AgentConfig(working_dir=args.working_dir, max_iterations=args.max_iter, support_email=os.getenv("SUPPORT_EMAIL","acquisitions@tgdk.io"))
    agent=PactAgent(cfg)
    result=agent.run(args.task)
    print(json.dumps(result["summary"], indent=2))
